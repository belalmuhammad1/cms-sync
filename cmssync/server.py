# SPDX-License-Identifier: GPL-3.0-or-later
"""The local dashboard: a small website that only your own computer can open.

From the student's point of view: this is the page that opens in your browser,
with Home, Files, Deadlines, Activity, Rules, Courses and Settings. It runs at
http://127.0.0.1 (your laptop only) and every request needs a secret token that
changes each launch, so other websites can't control it.
"""
from __future__ import annotations

import asyncio
import contextvars
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from . import folders as F
from . import rules as R
from . import archive, backup, browsers, bundle, deadlines, firstrun, gaps, greeting, layout, matcher, notes, office, pairs, paths, search, shortcuts, theme, toolbox, uninstall, winsched
from .cms import CMSClient, LoginError
from .errors import plain
from .semesters import SemesterError, Semesters, count_files, relink, suggest, undo_relink, use_new_folder
from .store import CHECK_HOURS, Settings, app_dir, save_password, load_password, forget_password
from .sync import OLD_DIR, INBOX_DIR, SKIP_DIRS, FolderGone, sha256_file
from .version import VERSION, changes, unseen

STATIC = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "cmssync" / "static"
if not STATIC.exists():
    STATIC = Path(__file__).resolve().parent / "static"

TOKEN = secrets.token_urlsafe(24)
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}

semesters = Semesters(Settings())
_viewed = contextvars.ContextVar("viewed", default="")      # the semester the page is showing; "": the active one


class _Viewed:
    """`settings`, `db` and `syncer` below belong to the semester this request is about. Outside a request
    (tray, timers) that's always the active one."""

    def __init__(self, part: int):
        object.__setattr__(self, "_part", part)

    def _now(self):
        return semesters.get(_viewed.get())[self._part]

    def __getattr__(self, name):
        return getattr(self._now(), name)

    def __setattr__(self, name, value):
        setattr(self._now(), name, value)

    def __getitem__(self, k):
        return self._now()[k]

    def __setitem__(self, k, v):
        self._now()[k] = v


settings, db, syncer = _Viewed(0), _Viewed(1), _Viewed(2)
# set by the desktop app (desktop.py): quit / show the window / run a check with a notification
hooks: dict = {"quit": None, "show": None, "check": None}
# Home's "Since you were last here". A visit is you using the window: on screen and in front for 5 seconds.
# Starting in the tray, a check by timer or daily task, or a restart behind other windows is not a visit.
MIN_VISIT = 5
AWAY = 30 * 60          # seconds not in front: coming back after that is a new visit
visit: dict = {"began": None, "since": None, "front": None, "last": 0.0, "saved": 0.0,
               "window": False}         # window: the app's own window reports it (else the browser page does)
no_window = {"on": False}           # the app window couldn't open (desktop.py): the page says what it needs
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(Exception)
def unexpected(_: Request, e: Exception):
    """Whatever nobody expected: plain words for the page, all of it in the log."""
    return JSONResponse({"error": plain(e)}, status_code=500)


@app.exception_handler(RequestValidationError)
def not_understood(_: Request, e: RequestValidationError):
    return JSONResponse({"error": "The app didn't understand that request."}, status_code=422)


def in_front(now: float | None = None):
    """Called every second (browser: every few) while the window is in front of you."""
    v, now = visit, now or time.time()
    if v["began"] and now - v["last"] > AWAY:
        end_visit()
    if v["front"] is None:
        v["front"] = now
    if not v["began"] and now - v["front"] >= MIN_VISIT:
        v.update(began=now, since=semesters.get()[0]["last_here"], saved=0.0)
    if v["began"]:
        v["last"] = now
        if now - v["saved"] >= 60:              # so a crash or shutdown doesn't lose the visit
            v["saved"] = semesters.get()[0]["last_here"] = now


def not_in_front():
    visit["front"] = None


def end_visit():
    """The window was closed to the tray, or the app quits."""
    if visit["began"]:
        semesters.get()[0]["last_here"] = visit["last"]
    visit.update(began=None, front=None)


@app.middleware("http")
async def guard(request: Request, call_next):
    host = (request.headers.get("host") or "").split(":")[0]
    if host not in ALLOWED_HOSTS:
        return JSONResponse({"error": "forbidden"}, status_code=403)
    if request.url.path.startswith("/api/") and request.headers.get("x-token") != TOKEN:
        return JSONResponse({"error": "bad token"}, status_code=403)
    path = request.url.path
    if not path.startswith("/api/"):
        return await call_next(request)
    token = _viewed.set("" if SHARED.match(path) else request.headers.get("x-semester") or "")
    try:
        if request.method == "POST" and not ALWAYS.match(path):
            if settings.sem()["archived"] and not LATE.match(path):
                return JSONResponse({"error": f"{settings.sem_name()} is archived: only notes and studied ticks can change."}, status_code=409)
            if not NOTES.match(path) and await asyncio.to_thread(syncer.folder_gone):
                return JSONResponse({"error": f"{settings['root_folder']} wasn't found. Did you rename or move it?"}, status_code=409)
        return await call_next(request)
    finally:
        _viewed.reset(token)


# requests that are never about the semester you're looking at, but about the active one or the app itself
SHARED = re.compile(r"/api/(login|logout|uninstall|settings|rules|here|show|quit|shortcut|browse|changelog|reading)")
# what still works in an archived semester, or while the folder isn't found
HELP_PAGES = ("home", "files", "search", "deadlines", "activity", "rules", "courses", "settings")
NOTES = re.compile(r"/api/(items/[^/]+/(view|studied|notes|convert)|deadlines|pairs)")
ALWAYS = re.compile(r"/api/(login|logout|uninstall|settings|rules|here|show|quit|shortcut|browse|changelog|reading|open|backup|semesters|layout|pairs|gaps|bundle|toolbox|setup|bulk/cancel|undo"
                    r"|items/[^/]+/(view|studied|notes|export|convert))")
LATE = re.compile(r"/api/(bulk|items/[^/]+/download)$")     # only files that "Check once more" found: see _late


@app.get("/", response_class=HTMLResponse)
def index():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    # in the page itself: loaded as a separate file, some stayed empty when the app started hidden in the tray
    icons = (STATIC / "icons.svg").read_text(encoding="utf-8").replace('id="', 'id="i-').replace("<svg ", '<svg style="display:none" ', 1)
    return (html.replace("__ICONS__", icons).replace("__TOKEN__", TOKEN).replace("__THEME_CSS__", theme.css())
            .replace("__THEME__", settings["theme"]).replace("__SIZE__", settings["text_size"]).replace("__DENSITY__", settings["density"])
            .replace("__MENU__", "small" if settings["menu_small"] else "wide"))


@app.get("/fonts/{name}")
def font(name: str):
    path = {p.name: p for p in (STATIC / "fonts").iterdir() if p.suffix in (".woff2", ".ttf")}.get(name)
    if path is None:
        raise HTTPException(404)
    return FileResponse(path, media_type=f"font/{path.suffix[1:]}")


NO_CACHE = {"Cache-Control": "no-cache"}        # a newer app must not get the old script from the cache


@app.get("/{name}.js")
def script(name: str):
    if name not in ("viewer", "notes", "deadlines", "backup", "semesters", "layout", "search", "pairs", "quick", "picker", "toolbox", "gaps", "setup", "help"):
        raise HTTPException(404)
    return FileResponse(STATIC / f"{name}.js", media_type="text/javascript", headers=NO_CACHE)


PDFJS_TYPES = {".css": "text/css", ".svg": "image/svg+xml", ".gif": "image/gif", ".mjs": "text/javascript", ".js": "text/javascript", ".wasm": "application/wasm"}


@app.get("/pdfjs/{name:path}")
def pdfjs(name: str):
    """pdf.js, bundled with the app: the PDF viewer in the preview panel."""
    path = paths.inside(os.path.join(STATIC, "pdfjs", name), STATIC / "pdfjs")
    if path is None or not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type=PDFJS_TYPES.get(path.suffix, "application/octet-stream"),
                        headers=NO_CACHE)


@app.get("/brand/{name}.svg")
def brand_svg(name: str):
    """The logo, made by tools/make_icon.py."""
    if name not in ("mark", "mark-dark", "logo-full", "logo-full-dark", "icon-tile"):
        raise HTTPException(404)
    return FileResponse(STATIC / "brand" / f"{name}.svg", media_type="image/svg+xml", headers=NO_CACHE)


@app.get("/favicon.ico")
def favicon():
    return FileResponse(STATIC / "icon.ico", media_type="image/x-icon", headers=NO_CACHE)


# ---------------------------------------------------------------- state

def _logged_in() -> bool:
    u = settings["username"]
    return bool(u and load_password(u))


def _courses_shown() -> dict:
    """The courses, each with its colour (the one you chose, or the next of the standard ones)."""
    n = len(theme.COURSE_COLOURS)
    return {k: {**c, "color": c.get("color") or theme.COURSE_COLOURS[i % n]}
            for i, (k, c) in enumerate(settings["courses"].items())}


GREET = ("greet_days", "greet_streak", "greet_recap", "greet_tips")


def _since() -> float | None:
    """When your last visit was, for the semester you're looking at."""
    return visit["since"] if visit["began"] and settings.sem_id == semesters.active else settings["last_here"]


def _greeting() -> dict | None:
    try:
        dbs = [semesters.get(i)[1] for i in list(semesters.settings.data["semesters"])]
        return greeting.lines(settings, db, deadlines.shown(db), _since(), bool(visit["began"]), dbs)
    except Exception as e:                      # a nice extra: never a reason for the page not to load
        print(f"[greeting] {type(e).__name__}: {e}")
        return None


@app.get("/api/state")
def state():
    return {
        "username": settings["username"],
        "logged_in": _logged_in(),
        "semester": {"id": settings.sem_id, "name": settings.sem_name(), "cms": settings.sem()["cms"], "number": settings.sem()["number"],
                     "archived": settings.sem()["archived"], "active": settings.sem_id == semesters.active,
                     "late": settings.sem().get("late_check")},
        "semesters": semesters.listed(),
        "new_semester": semesters.found(),
        "folder_gone": syncer.folder_gone(),
        "archive_job": archive.job,
        "version": VERSION,
        "setup": settings["setup"] or "done",
        "greeting": _greeting(),
        "profile": {"name": settings["display_name"], "auto": greeting.auto_name(settings), "hijri_adjust": settings["hijri_adjust"], **{k: settings[k] for k in GREET}},
        "whats_new": bool((settings["username"] or settings["last_sync"]) and unseen(settings["seen_version"])),
        "root_folder": settings["root_folder"],
        "courses": _courses_shown(),
        "last_sync": settings["last_sync"],
        "since": _since(),
        "note_colours": theme.NOTE_COLOURS, "pen_colours": theme.PEN_COLOURS,
        "daily_enabled": settings["daily_enabled"],
        "check_on_open": settings["check_on_open"],
        "auto_check": settings["auto_check"],
        "check_every_hours": settings["check_every_hours"],
        "check_hours": CHECK_HOURS,
        "auto_checks_paused": settings["auto_checks_paused"],
        "notify_new": settings["notify_new"],
        "help_closed": settings["help_closed"],
        "can_shortcut": shortcuts.available(),
        "shortcuts": {w: shortcuts.exists(w) for w in ("desktop", "startmenu", "startup")},
        "desktop_app": hooks["quit"] is not None,
        "backup": {"folder": str(backup.folder(settings) or ""), "chosen": settings["backup_folder"], "auto": settings["backup_auto"],
                   "last": backup.last(settings), "error": backup.errors.get(settings.sem_id, ""),
                   "gone": bool(settings["backup_folder"]) and not os.path.isdir(settings["backup_folder"])},
        "daily_time": settings["daily_time"],
        "badge_days": settings["badge_days"],
        "theme": settings["theme"], "text_size": settings["text_size"], "density": settings["density"],
        "browser": settings["browser"],
        "no_window": no_window["on"] and settings["browser"] == "app",
        "office": office.installed(),
        "browsers": browsers.installed(),
        "progress": syncer.progress,
        "rules": R.merged_rules(settings["rules"]),
        "exports": {"folder": str(toolbox.folder(settings)), "to": settings["export_to"] or {}, "chosen": settings["exports_folder"], "prompts": toolbox.prompts(settings), "own_prompts": settings["ai_prompts"] is not None,
                    "ai": settings["ai"] if settings["ai_chosen"] or settings["ai"] != "gemini_free" else "", "ais": toolbox.ais(settings), "custom": toolbox.custom(settings), "own_limits": bool(settings["ai_limits"])},
        "layout": {**layout.current(settings), "classic": layout.classic(layout.current(settings))},
        "default_rules": R.DEFAULT_RULES,
        "placeholders": R.PLACEHOLDERS,
        "types": [t for t in R.TYPES if t != "other"],
        "categories": sorted({r["category"] for r in db.q("SELECT DISTINCT category FROM items") if r["category"]}),
        "can_schedule": winsched.available(),
    }


@app.get("/api/items")
def items():
    rows = db.q("SELECT content_id, course_key, title, category, description, week, ext, seen, status, "
                "local_path, plan_name, plan_folder, plan_reason, change, changed_at, error, first_seen, update_seen, last_page, seen_app, studied, recheck, "
                "COALESCE((SELECT MAX(count) FROM annotations a WHERE a.content_id = items.content_id), 0) AS notes, "
                "override_name, override_folder, s.size AS remote_size "     # asked during a check
                "FROM items LEFT JOIN remote_sizes s ON s.url = items.url "
                "ORDER BY course_key, first_seen DESC, content_id DESC")
    with_ = pairs.partners(db)
    for r in rows:
        r["pairs"] = with_.get(r["content_id"], [])
        r["kind"] = "solution" if R.is_solution(r["title"] or "") else R.kind_of(r)      # for "By type"
    for r in rows:                              # where a file that isn't here yet will go
        if not r["local_path"] and r["plan_name"]:
            review = "needs" in (r["plan_reason"] or "")
            r["place"] = syncer.rel_target(r, R.Plan("review" if review else "ok", "", r["plan_name"], r["plan_folder"] or "", ""))
    return rows


@app.get("/api/changelog")
def changelog():
    return {"version": VERSION, "changes": changes(), "unseen": unseen(settings["seen_version"])}


@app.post("/api/changelog/seen")
def changelog_seen():
    settings["seen_version"] = VERSION
    return {"ok": True}


@app.get("/api/activity")
def activity(run: str = ""):
    if run:                                     # the files of one reorganization
        return db.q("SELECT * FROM activity WHERE run_id=? AND action='reorganized' ORDER BY id", (run,))
    rows = db.q("SELECT * FROM activity WHERE action<>'reorganized' ORDER BY id DESC LIMIT 300")
    open_batches = {r["run_id"] for r in db.q("SELECT DISTINCT run_id FROM activity "
                                              "WHERE undone=0 AND action IN ('downloaded','replaced')")}
    for r in rows:
        if r["action"] == "reorg":
            r["old_path"], r["can_undo"] = "", not r["undone"]
            continue
        r["can_undo"] = (not r["undone"]) and r["action"] == "relinked" or not settings.sem()["archived"] and (not r["undone"]) and (r["action"] in ("downloaded", "replaced", "moved", "found_moved", "accepted",
                                                            "ignored", "unignored")
                                               or r["action"] == "batch" and r["run_id"] in open_batches)
    return rows


# ---------------------------------------------------------------- login & settings

@app.post("/api/login")
async def login(req: Request):
    b = await req.json()
    user, pw = (b.get("username") or "").strip(), b.get("password") or ""
    if not user or not pw:
        raise HTTPException(400, "Enter your username and password.")
    client = CMSClient(user, pw, base=settings["base_url"])
    try:
        courses = await asyncio.to_thread(client.courses)
    except LoginError as e:
        return JSONResponse({"error": e.text}, status_code=401)
    except Exception as e:
        return JSONResponse({"error": plain(e)}, status_code=502)
    if b.get("test"):                                   # "Run setup again": nothing is saved before Finish
        return {"ok": True, "courses": len(courses)}
    if settings["username"] and settings["username"] != user:
        forget_password(settings["username"])
    settings["username"] = user
    saved = save_password(user, pw, bool(b.get("remember", True)))
    try:   # read course names and pick folders (opens each course page once)
        await asyncio.to_thread(syncer.refresh_courses, client)
    except Exception as e:
        return {"ok": True, "courses": len(courses), "saved": saved,
                "warning": f"Logged in, but reading the courses failed: {plain(e)}"}
    return {"ok": True, "courses": len(courses), "saved": saved}


@app.get("/api/setup/folders")
def setup_folders(number: int):
    """Where this semester's folder could go, and folders that look like it's there already."""
    return firstrun.suggest(settings, number)


@app.post("/api/setup/folder")
async def setup_folder(req: Request):
    """May this be the main folder, and what's in it? Nothing is made or changed."""
    path = (await req.json()).get("path")
    try:
        return await asyncio.to_thread(lambda: firstrun.look(firstrun.check_folder(settings, path)))
    except firstrun.FolderError as e:
        raise HTTPException(400, e.text)


@app.post("/api/logout")
def logout():
    forget_password(settings["username"])
    settings["username"] = ""
    return {"ok": True}


def _backup_folder(text) -> str:
    """A typed or picked backup folder, checked. Empty means: back to the main folder."""
    f = (text or "").strip().strip('"')
    if not f:
        return ""
    if os.path.normcase(os.path.normpath(f)) == os.path.normcase(settings["backup_folder"]):
        f = settings["backup_folder"]
        return f                    # unchanged: if it isn't there any more, it's not made again
    try:
        f = firstrun.check_backups(f)
    except firstrun.FolderError as e:
        raise HTTPException(400, e.text)
    root = settings["root_folder"]
    taken = [os.path.join(root, c["folder"]) for c in settings["courses"].values() if root and c.get("folder")]
    if os.path.normcase(f) in map(os.path.normcase, taken):
        raise HTTPException(400, "That's a course folder. Choose another one for the backups.")
    try:
        os.makedirs(f, exist_ok=True)
    except OSError as e:
        raise HTTPException(400, f"That folder can't be used: {plain(e)}")
    return f


@app.post("/api/settings")
async def save_settings(req: Request):
    b = await req.json()
    if "root_folder" in b:
        root = (b["root_folder"] or "").strip().strip('"')
        changed = root != settings["root_folder"]
        if root and changed:        # never made again by itself: see Syncer.folder_gone
            try:
                root = firstrun.check_folder(settings, root)
                Path(root).mkdir(parents=True, exist_ok=True)
            except firstrun.FolderError as e:
                raise HTTPException(400, e.text)
            except OSError as e:
                raise HTTPException(400, f"That folder can't be used: {plain(e)}")
        settings["root_folder"] = root
        if changed:     # different main folder: re-pick folders for courses on automatic
            await asyncio.to_thread(syncer.assign_folders, _client_or_none())
    if "backup_folder" in b:
        settings["backup_folder"] = _backup_folder(b["backup_folder"])
    try:
        if "exports_folder" in b:
            settings["exports_folder"] = toolbox.check_folder(settings, b["exports_folder"])
        if "ai_prompts" in b:
            settings["ai_prompts"] = toolbox.clean_prompts(b["ai_prompts"])
        if "ai_limits" in b:
            settings["ai_limits"] = toolbox.clean_limits(b["ai_limits"])
        if b.get("ai") in (*toolbox.AIS, "custom"):
            settings["ai"], settings["ai_chosen"] = b["ai"], True
    except bundle.BundleError as e:
        raise HTTPException(400, e.text)
    if b.get("setup") in firstrun.STEPS:
        settings["setup"] = b["setup"]
    for k in ("notify_new", "backup_auto", "menu_small"):
        if k in b:
            settings[k] = bool(b[k])
    if isinstance(b.get("help_closed"), list):
        settings["help_closed"] = sorted({x for x in b["help_closed"] if x in HELP_PAGES})
    for k in ("badge_days",):
        if k in b:
            settings[k] = int(b[k])
    if "display_name" in b:
        settings["display_name"] = " ".join(str(b["display_name"] or "").split())[:40]
    if "hijri_adjust" in b:
        if b["hijri_adjust"] not in (-1, 0, 1):
            raise HTTPException(400, "The Hijri date can be adjusted by one day at most.")
        settings["hijri_adjust"] = int(b["hijri_adjust"])
    for k in GREET:
        if k in b:
            settings[k] = bool(b[k])
    if "theme" in b:
        settings["theme"] = b["theme"] if b["theme"] in theme.THEMES else "system"
    if b.get("text_size") in theme.TEXT_SIZES:
        settings["text_size"] = b["text_size"]
    if b.get("density") in theme.DENSITIES:
        settings["density"] = b["density"]
    if "browser" in b:
        choice = str(b["browser"] or "default")
        if choice not in {x["id"] for x in browsers.installed()}:
            raise HTTPException(400, "That browser isn't installed.")
        settings["browser"] = choice
    if "check_on_open" in b:
        settings["check_on_open"] = bool(b["check_on_open"])
    if "auto_check" in b:
        settings["auto_check"] = bool(b["auto_check"])
    if "check_every_hours" in b:
        if b["check_every_hours"] not in CHECK_HOURS:
            raise HTTPException(400, "Choose one of the listed intervals.")
        settings["check_every_hours"] = b["check_every_hours"]
    if "auto_checks_paused" in b:
        settings["auto_checks_paused"] = bool(b["auto_checks_paused"])
    if "start_with_windows" in b:
        try:
            if b["start_with_windows"]:
                shortcuts.create("startup", "--tray")    # starts quietly in the tray
            else:
                shortcuts.remove("startup")
        except Exception as e:
            raise HTTPException(500, plain(e))
    if "daily_enabled" in b or "daily_time" in b:
        en = bool(b.get("daily_enabled", settings["daily_enabled"]))
        t = b.get("daily_time", settings["daily_time"]) or "20:00"
        msg = winsched.set_daily(en, t)
        settings["daily_enabled"], settings["daily_time"] = en, t
        if msg:
            return {"ok": True, "warning": msg}
    return {"ok": True}


@app.post("/api/shortcut")
async def make_shortcut(req: Request):
    where = (await req.json()).get("where")
    if where not in ("desktop", "startmenu"):
        raise HTTPException(400, "Unknown place for a shortcut.")
    try:
        return {"ok": True, "path": shortcuts.create(where)}
    except Exception as e:
        raise HTTPException(500, plain(e))


@app.post("/api/here")
def here():
    """The dashboard is open in a browser and in front of you (the app window is watched by desktop.py)."""
    if not visit["window"]:
        in_front()
    return {"ok": True}


@app.post("/api/show")
def show_window():
    """Bring the window to the front (used when the app is started a second time)."""
    if hooks["show"]:
        hooks["show"]()
    return {"ok": True}


@app.post("/api/browse-folder")
async def browse_folder(req: Request):
    b = await req.json()
    return await asyncio.to_thread(_pick_folder, "Choose where the backups go" if b.get("what") == "backup"
                                   else "Choose where the export is saved" if b.get("what") == "export" else "Choose the folder" if b.get("what") == "any" else "Choose your main folder (e.g. D:\\Uni\\Semester 5)")


def _pick_folder(title: str):
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk(); root.withdraw(); root.attributes("-topmost", True)
        path = filedialog.askdirectory(title=title)
        root.destroy()
        return {"path": os.path.normpath(path) if path else ""}
    except Exception as e:
        return {"path": "", "error": f"Folder picker unavailable: {plain(e)}"}


# ---------------------------------------------------------------- semesters

def _semester(fn, *a):
    try:
        out = fn(*a)
        return out if isinstance(out, dict) else {"ok": True, "id": out}
    except (SemesterError, backup.BackupError) as e:
        raise HTTPException(400, e.text)
    except LoginError as e:
        return JSONResponse({"error": e.text}, status_code=401)


@app.post("/api/semesters/start")
async def semester_start(req: Request):
    b = await req.json()

    def work():
        old = semesters.active
        end_visit()
        new = semesters.start(b.get("number"), b.get("name"), b.get("folder"))
        out = {"ok": True, "id": new, "old": old}
        try:        # names of the new courses, and their folders (opens each course page once, like logging in)
            semesters.get(new)[2].refresh_courses()
        except Exception as e:
            out["warning"] = f"Started, but reading the courses failed: {plain(e)}"
        return out
    return await asyncio.to_thread(_semester, work)


@app.post("/api/semesters/later")
def semester_later():
    return _semester(semesters.later)


@app.post("/api/semesters/look")
def semester_look():
    return _semester(semesters.look)


@app.post("/api/semesters/archive-zip/cancel")
def archive_cancel():
    archive.cancel()
    return {"ok": True}


def _one(sid: str):
    if sid not in semesters.settings.data["semesters"]:
        raise HTTPException(404, "Unknown semester.")
    return semesters.get(sid)


@app.post("/api/semesters/{sid}")
async def semester_change(sid: str, req: Request):
    b = await req.json()
    return _semester(semesters.change, sid, b.get("number"), b.get("name"))


@app.post("/api/semesters/{sid}/archive")
async def semester_archive(sid: str, req: Request):
    b = await req.json()
    end_visit()
    return await asyncio.to_thread(_semester, semesters.archive, sid, bool(b.get("on")))


@app.post("/api/semesters/{sid}/delete")
async def semester_delete(sid: str):
    return await asyncio.to_thread(_semester, semesters.delete, sid)


@app.post("/api/semesters/{sid}/late")
def semester_late(sid: str):
    """"Check once more for late uploads" in an archived semester. Downloads nothing by itself."""
    s, _, sy = _one(sid)
    if not s.sem()["archived"] or sy.progress["running"]:
        raise HTTPException(409, "A check or download is already running." if sy.progress["running"] else "That semester isn't archived.")
    if sy.folder_gone():
        raise HTTPException(409, f"{s['root_folder']} wasn't found.")
    s.sem()["late_check"] = time.time()
    s.save()
    _bg(sy.run, False)
    time.sleep(0.2)
    return {"ok": True}


@app.get("/api/semesters/{sid}/archive-zip")
def archive_plan(sid: str):
    return _semester(archive.plan, _one(sid)[0])


@app.post("/api/semesters/{sid}/archive-zip")
def archive_start(sid: str):
    return _semester(archive.start, _one(sid)[0])


@app.get("/api/semesters/{sid}/moved")
def folder_suggest(sid: str):
    """The folder isn't there: did it get another name next to the old place?"""
    s, _, sy = _one(sid)
    return {"path": suggest(sy), "backups": backup.moved_folder(s)}


@app.post("/api/semesters/{sid}/folder")
async def folder_change(sid: str, req: Request):
    """{path, what: "count" | "relink" | "new"}: a renamed or moved folder, or a different one."""
    b = await req.json()
    s, _, sy = _one(sid)

    def work():
        path, what = semesters._folder(b.get("path"), sid), b.get("what")
        if what == "new":
            if s.sem()["archived"]:
                raise SemesterError("An archived semester keeps its files. Use this only if you renamed or moved the folder.")
            use_new_folder(sy, path)
            return {"ok": True}
        if not os.path.isdir(path):
            raise SemesterError(f"There's no folder {path}.")
        if what == "relink":
            return relink(sy, path)
        found, total, better = count_files(sy, path)
        return {"path": path, "found": found, "total": total, "better": better}
    return await asyncio.to_thread(_semester, work)


# ---------------------------------------------------------------- backups

@app.post("/api/browse-backup")
def browse_backup():
    try:
        import tkinter as tk
        from tkinter import filedialog
        f = backup.folder(settings)
        root = tk.Tk(); root.withdraw(); root.attributes("-topmost", True)
        path = filedialog.askopenfilename(title="Choose a backup", filetypes=[("CMS Sync backups", "*.zip")],
                                          initialdir=str(f) if f and f.is_dir() else None)
        root.destroy()
        return {"path": os.path.normpath(path) if path else ""}
    except Exception as e:
        return {"path": "", "error": f"File picker unavailable: {plain(e)}"}


@app.post("/api/backup")
async def backup_now(req: Request):
    b = await req.json()
    try:
        return await asyncio.to_thread(backup.make, settings, bool(b.get("replace")))
    except backup.Foreign as e:         # from before this installation: only replaced if you say so
        return JSONResponse({"error": e.text, "foreign": True}, status_code=409)
    except backup.BackupError as e:
        raise HTTPException(400, e.text)


@app.post("/api/backup/inspect")
async def backup_inspect(req: Request):
    b = await req.json()
    try:
        return await asyncio.to_thread(backup.inspect, str(b.get("path") or ""), settings)
    except backup.BackupError as e:
        raise HTTPException(400, e.text)


@app.post("/api/backup/restore")
async def backup_restore(req: Request):
    """Put the backup ready, start a new copy that waits for this one to stop, and stop."""
    b = await req.json()
    if archive.job["running"]:
        raise HTTPException(409, "An archive zip is being made. Try again when it's done.")
    if bundle.job["running"]:
        raise HTTPException(409, "An export is being made. Try again when it's done.")
    if syncer.progress["running"]:
        raise HTTPException(409, "A check or download is running. Try again when it's done.")
    try:
        safety = await asyncio.to_thread(backup.stage, str(b.get("path") or ""), settings)
        _start_again(req.url.port or 8765)
    except (backup.BackupError, OSError) as e:
        backup.cancel()
        raise HTTPException(400, plain(e))
    quit_app()
    return {"ok": True, "safety": safety.name}


@app.post("/api/uninstall")
async def uninstall_app(req: Request):
    """Take away what the app added to Windows. The app data only if ticked: a second copy does it when this one has stopped."""
    b = await req.json()
    if b.get("sure") is not True:
        raise HTTPException(400, "Confirm it first.")
    if archive.job["running"] or bundle.job["running"] or syncer.progress["running"]:
        raise HTTPException(409, "A check, download or export is running. Try again when it's done.")
    data = b.get("data") is True
    if data and (problem := uninstall.data_problem(settings)):
        raise HTTPException(400, problem)
    gone, problems = await asyncio.to_thread(uninstall.remove, settings)
    if data:
        try:
            _start_copy("--delete-data", "--after-pid", str(os.getpid()))
        except OSError as e:
            data = False
            problems.append(f"the app data: {plain(e)}")
    return {"gone": gone, "problems": problems, "data": data, "program": uninstall.program(), "exe": bool(getattr(sys, "frozen", False)),
            "data_folder": str(app_dir())}


def _start_again(port: int):
    _start_copy("--no-check", "--port", str(port), "--after-pid", str(os.getpid()))


def _start_copy(*options: str):
    exe, args, cwd, _ = shortcuts.target()
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"      # the new exe unpacks itself, not into our folder
    subprocess.Popen([exe, *([args.strip('"')] if args else []), *options], cwd=cwd, env=env, close_fds=True,
                     creationflags=0x00000008 | 0x00000200 if os.name == "nt" else 0)  # detached, own group


def _client_or_none():
    try:
        return syncer.client_factory()
    except LoginError:
        return None


@app.post("/api/courses")
async def save_courses(req: Request):
    """{key: {enabled?, auto?, folder? (typed by the student), folder_mode?: "auto" (back to automatic)}}"""
    b = await req.json()
    cur = {k: dict(v) for k, v in settings["courses"].items()}
    rematch = set()
    for key, v in b.items():
        if key not in cur:
            continue
        c = cur[key]
        c.update({k: bool(v[k]) for k in ("enabled", "auto") if k in v})
        if re.fullmatch(r"#[0-9a-fA-F]{6}", str(v.get("color") or "")):
            c["color"] = v["color"]
        if v.get("folder_mode") == "auto":
            c["folder_mode"] = "auto"
            rematch.add(key)
        elif (v.get("folder") or "").strip():
            c.update(folder=R.safe_name(v["folder"]), folder_mode="manual", folder_reason="You chose this folder")
    manual = {}
    for k, c in cur.items():
        if F.folder_mode(c) == "manual":
            f = c["folder"].lower()
            if f in manual:
                raise HTTPException(400, f"{cur[manual[f]]['code']} and {c['code']} can't share the folder '{c['folder']}'.")
            manual[f] = k
    # a course on automatic whose folder the student just gave to another course picks again
    rematch |= {k for k, c in cur.items() if F.folder_mode(c) == "auto" and (c.get("folder") or "").lower() in manual}
    back_to_auto = any(v.get("folder_mode") == "auto" for v in b.values())
    settings["courses"] = cur
    if rematch:     # after "Back to automatic" everyone on automatic picks again (a freed folder goes home)
        await asyncio.to_thread(syncer.assign_folders, _client_or_none(), None if back_to_auto else rematch)
    syncer.replan_all()
    return {"ok": True}


@app.post("/api/courses/refresh")
def refresh_courses():
    try:
        return {"courses": syncer.refresh_courses()}
    except LoginError as e:
        return JSONResponse({"error": e.text}, status_code=401)


# ---------------------------------------------------------------- rules

def _diff_rules(full: dict) -> dict:
    """Store only what differs from the defaults, so future default improvements still apply."""
    d = R.DEFAULT_RULES
    out = {k: full[k] for k in ("course_overrides", "custom", "ignore_categories", "unknown") if k in full}
    types = {}
    for t, spec in (full.get("types") or {}).items():
        base = d["types"].get(t, {})
        ch = {k: v for k, v in spec.items() if base.get(k) != v}
        if ch:
            types[t] = ch
    out["types"] = types
    return out


def _try_rules(new_rules: dict, titles: list[str] | None = None):
    """A regex rule that would take too long is refused here, before it can hold anything up."""
    try:
        R.check_custom(new_rules, [r["title"] or "" for r in db.q("SELECT title FROM items")] if titles is None else titles)
    except matcher.RuleError as e:
        raise HTTPException(400, e.text)


@app.post("/api/rules/preview")
async def rules_preview(req: Request):
    b = await req.json()
    return await asyncio.to_thread(_preview, _diff_rules(b.get("rules") or {}))


def _preview(new_rules: dict) -> list[dict]:
    _try_rules(new_rules)
    out = []
    before, after = syncer.plans_all(), syncer.plans_all(new_rules)
    for row in db.q("SELECT * FROM items"):
        code = settings["courses"].get(row["course_key"], {}).get("code", "")
        cur, new = before[row["content_id"]], after[row["content_id"]]
        out.append({"content_id": row["content_id"], "course": code, "title": row["title"],
                    "category": row["category"], "ext": row["ext"],
                    "before": cur.to_dict(), "after": new.to_dict(),
                    "changed": cur.to_dict() != new.to_dict()})
    return out


@app.post("/api/rules/test")
async def rules_test(req: Request):
    """Try the rules on any title you type, before it ever appears on the CMS."""
    b = await req.json()
    row = {"title": str(b.get("title") or "")[:500], "category": b.get("category", ""), "week": ""}

    def work():
        new_rules = _diff_rules(b.get("rules") or {})
        _try_rules(new_rules, [row["title"]])
        pl = R.plan(row, b.get("course", ""), new_rules)
        syncer.layout_folder(row, pl)
        return pl.to_dict()
    return await asyncio.to_thread(work)


@app.post("/api/rules")
async def save_rules(req: Request):
    b = await req.json()

    def work():
        new_rules = {} if b.get("reset") else _diff_rules(b.get("rules") or {})
        _try_rules(new_rules)
        settings["rules"] = new_rules
        syncer.replan_all()
        return {"ok": True}
    return await asyncio.to_thread(work)


# ---------------------------------------------------------------- actions

# ---------------------------------------------------------------- folder layout

async def _layout(req: Request, work):
    b = await req.json()
    try:
        chosen = settings["backup_folder"]
        lay = layout.clean(b.get("layout") or {}, SKIP_DIRS | ({Path(chosen).name} if chosen else set()))
        return await asyncio.to_thread(work, b, lay)
    except (layout.LayoutError, FolderGone) as e:
        raise HTTPException(409, e.text)


@app.post("/api/layout/preview")
async def layout_preview(req: Request):
    """Every move "Reorganize my existing files too" would make. Nothing is touched."""
    def work(b, lay):
        syncer.rescan()                         # follow files you moved yourself; your folder is only read
        return layout.plan_moves(syncer, lay)
    return await _layout(req, work)


@app.post("/api/layout")
async def layout_save(req: Request):
    def work(b, lay):
        if not b.get("reorganize"):
            if syncer.progress["running"]:
                raise layout.LayoutError("A check or download is running. Try again when it's done.")
            layout.save(syncer, lay)
            return {"moved": 0, "failed": []}
        if settings.sem()["archived"] and not b.get("archived_ok"):
            raise layout.LayoutError(f"{settings.sem_name()} is archived. Confirm that its files may be moved.")
        return layout.reorganize(syncer, lay, str(b.get("sig") or ""))
    return await _layout(req, work)


def _bg(fn, *a):
    threading.Thread(target=fn, args=a, daemon=True).start()


@app.post("/api/check")
async def check(req: Request):
    if syncer.progress["running"]:
        return {"ok": True, "already": True}
    try:
        b = await req.json()
    except Exception:
        b = {}
    if b.get("notify") and hooks["check"]:     # from the daily task: the tray app does it and notifies
        _bg(hooks["check"])
    else:
        _bg(syncer.run, not b.get("dry_run", False))
    time.sleep(0.2)
    return {"ok": True}


def _late(ids: list[str]):
    """In an archived semester only what "Check once more" found can still be downloaded."""
    if not settings.sem()["archived"]:
        return
    since = settings.sem().get("late_check") or float("inf")
    for cid in ids:
        if not db.one("SELECT 1 FROM items WHERE content_id=? AND (first_seen>=? OR update_seen>=?)", (cid, since, since)):
            raise HTTPException(409, f"{settings.sem_name()} is archived: only files found by Check once more can be downloaded.")


@app.post("/api/bulk")
async def bulk(req: Request):
    b = await req.json()
    picked = bool(b.get("picked"))              # may include files that need review, and missing ones
    _late([str(i) for i in b.get("ids") or []])
    res = syncer.start_bulk([str(i) for i in b.get("ids") or []], picked)
    if res.get("error"):
        raise HTTPException(409, res["error"])
    _bg(syncer.run_bulk, res["ids"], picked)
    return {"ok": True, "files": len(res["ids"])}


@app.post("/api/bulk/cancel")
def bulk_cancel():
    syncer.cancel.set()
    return {"ok": True}


@app.post("/api/rescan")
def rescan():
    res = syncer.rescan()
    if res.get("error"):
        raise HTTPException(409, res["error"])
    return res


def _wrap(fn, *a):
    try:
        return fn(*a)
    except LoginError as e:
        return JSONResponse({"error": e.text}, status_code=401)
    except Exception as e:
        return JSONResponse({"error": plain(e)}, status_code=500)


@app.post("/api/items/{cid}/download")
def item_download(cid: str):
    _late([cid])
    return _wrap(syncer.action_download, cid)


@app.post("/api/items/{cid}/accept")
def item_accept(cid: str):
    return _wrap(syncer.action_accept, cid)


@app.post("/api/items/{cid}/ignore")
def item_ignore(cid: str):
    return _wrap(syncer.action_ignore, cid, True)


@app.post("/api/items/{cid}/unignore")
def item_unignore(cid: str):
    return _wrap(syncer.action_ignore, cid, False)


@app.post("/api/items/{cid}/rename")
async def item_rename(cid: str, req: Request):
    b = await req.json()

    def work():
        if b.get("remember") and b.get("rule_match") == "regex":
            _try_rules({"custom": [{"match": "regex", "pattern": b.get("rule_pattern")}]})
        return _wrap(syncer.action_rename, cid, b.get("name", ""), b.get("folder", ""),
                     bool(b.get("remember")), b.get("rule_match", "exact"), b.get("rule_pattern", ""))
    return await asyncio.to_thread(work)


@app.post("/api/undo/{aid}")
def undo(aid: int):
    a = db.one("SELECT * FROM activity WHERE id=?", (aid,))
    if a and a["action"] == "relinked":
        return _wrap(undo_relink, syncer, a)
    if a and a["action"] == "reorg" and not syncer.folder_gone():      # you confirmed moving them, archived or not
        return _wrap(syncer.action_undo, aid)
    if settings.sem()["archived"] or syncer.folder_gone():
        raise HTTPException(409, "That can't be undone while the semester is archived or its folder isn't found.")
    return _wrap(syncer.action_undo, aid)


def _in_root(path: str) -> Path | None:
    """The real path, if it is inside your main folder (the app never shows or opens anything else)."""
    return paths.inside(path, settings["root_folder"])


def _sha(p: Path) -> str:
    """The file's fingerprint; from the last scan if it hasn't changed since."""
    st = p.stat()
    r = db.one("SELECT * FROM local_files WHERE path=?", (str(p),))
    if r and r["size"] == st.st_size and abs(r["mtime"] - st.st_mtime) < 0.001:
        return r["sha256"]
    return sha256_file(p)


def _old_version(cid: str, sha: str) -> Path | None:
    """The copy in _Old versions that has this fingerprint."""
    for r in db.q("SELECT old_path FROM activity WHERE action='replaced' AND content_id=? ORDER BY id DESC", (cid,)):
        p = _in_root(r["old_path"])
        if p and p.is_file() and sha256_file(p) == sha:
            return p
    return None


def _item_file(cid: str, version: str = "") -> Path:
    if version:
        p = _old_version(cid, version)
        if p is None:
            raise HTTPException(404, "The old version isn't in _Old versions any more.")
        return p
    row = db.one("SELECT local_path FROM items WHERE content_id=?", (cid,))
    if not row or not row["local_path"]:
        raise HTTPException(404, "That file isn't on your PC yet.")
    p = _in_root(row["local_path"])
    if p is None:
        raise HTTPException(403, "Only files inside your main folder can be shown.")
    if not p.is_file():
        raise HTTPException(404, "That file isn't there any more.")
    return p


PICTURES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")


@app.post("/api/pairs")
async def pair_files(req: Request):
    """{a, b, on}: open these two side by side from now on, or don't."""
    b = await req.json()
    ids = [str(b.get("a") or ""), str(b.get("b") or "")]
    if ids[0] == ids[1] or not all(db.one("SELECT 1 FROM items WHERE content_id=?", (x,)) for x in ids):
        raise HTTPException(400, "Choose two different files.")
    pairs.pair(db, *ids, bool(b.get("on", True)))
    return {"ok": True}


@app.get("/api/gaps")
def possible_gaps():
    return gaps.found(settings, db)


@app.post("/api/gaps")
async def hide_gap(req: Request):
    """{key, hidden}: this one isn't a gap, or bring it back."""
    b = await req.json()
    if b.get("key") not in {g["key"] for c in gaps.found(settings, db).values() for g in c["gaps"] + c["hidden"]}:
        raise HTTPException(400, "That's not in the list any more.")
    gaps.hide(db, [b["key"]], bool(b.get("hidden", True)))
    return {"ok": True}


def _searched(everywhere: bool) -> list[str]:
    """The semester you're looking at, and with "All semesters" the others after it, newest first."""
    now = settings.sem_id or semesters.active
    return [now] + ([x["id"] for x in semesters.listed() if x["id"] != now] if everywhere else [])


@app.get("/api/search")
def search_files(q: str = "", course: str = "", kind: str = "", everywhere: bool = False, one: str = "", sem: str = ""):
    """Files with these words, per semester. one + sem: every page of one file."""
    out = []
    for x in [sem] if one and sem in settings.data["semesters"] else _searched(everywhere):
        s, d, sy = semesters.get(x)
        found = search.find(s, d, sy, q, course, kind, one)
        if found["files"]:
            out.append({"id": x, "name": s.sem_name(), **found})
    return {"words": search.words(q), "semesters": out}


@app.get("/api/search/status")
def search_status(everywhere: bool = False):
    out = []
    for x in _searched(everywhere):
        s, d, sy = semesters.get(x)
        out.append({"id": x, "name": s.sem_name(), **search.status(s, d), "gone": bool(s["root_folder"]) and sy.folder_gone(),
                    "courses": [{"key": k, "label": sy.course_label(k)} for k in s["courses"]]})
    return out


@app.get("/api/items/{cid}/info")
def item_info(cid: str, pages: bool = False):
    p = _item_file(cid)
    st = p.stat()
    ext = p.suffix.lower()
    view = "pdf" if ext == ".pdf" else "image" if ext in PICTURES else "office" if office.is_office(p) else ""
    out = {"size": st.st_size, "modified": st.st_mtime, "count": None, "unit": "", "view": view}
    if view == "office":
        out.update(can_convert=office.can_convert(p), converted=office.cached_pdf(p).is_file())
    out["count"], out["unit"] = office.count(p)
    if pages and view == "pdf":                 # only when asked: the viewer counts them itself
        try:
            from pypdf import PdfReader
            out["count"], out["unit"] = len(PdfReader(p).pages), "pages"
        except Exception:                       # damaged or with a password: no count
            pass
    return out


@app.get("/api/items/{cid}/file")
def item_file(cid: str, version: str = ""):
    return FileResponse(_item_file(cid, version), headers={"Cache-Control": "no-store"})


@app.get("/api/items/{cid}/thumb")
def item_thumb(cid: str):
    png = office.thumbnail(_item_file(cid))
    if not png:
        raise HTTPException(404, "Windows has no picture for this file.")
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/api/items/{cid}/convert")
def item_convert(cid: str, version: str = ""):
    """Preview as PDF: returns when Office is done (the dashboard doesn't wait for it)."""
    p = _item_file(cid, version)
    try:
        office.convert(p)
    except (RuntimeError, OSError) as e:
        return JSONResponse({"error": plain(e)}, status_code=500)
    return {"ok": True}


@app.get("/api/items/{cid}/pdf")
def item_pdf(cid: str, version: str = ""):
    pdf = office.cached_pdf(_item_file(cid, version))
    if not pdf.is_file():
        raise HTTPException(404, "This file hasn't been converted yet.")
    return FileResponse(pdf, media_type="application/pdf", headers={"Cache-Control": "no-store"})


@app.post("/api/items/{cid}/view")
async def item_view(cid: str, req: Request):
    """You opened the file in the viewer (seen in the app), and maybe which page you're on."""
    b = await req.json()
    page = b.get("page")
    changes = {"seen_app": time.time()}
    if b.get("opened"):         # the version you have now is in front of you
        changes["recheck"] = None
    if page is not None:
        if type(page) is not int or not 1 <= page <= 100_000:
            raise HTTPException(400, "Not a page number.")
        changes["last_page"] = page
    db.update_item(cid, **changes)
    return {"ok": True}


@app.post("/api/reading")
async def reading(req: Request):
    """The viewer is in front of you: sent every few seconds, for the streak."""
    s = (await req.json()).get("seconds")
    if not isinstance(s, (int, float)) or not 0 < s <= 60:
        raise HTTPException(400, "Not a number of seconds.")
    greeting.add_reading(db, s)
    return {"ok": True}


@app.post("/api/items/{cid}/studied")
async def item_studied(cid: str, req: Request):
    on = bool((await req.json()).get("on"))
    if not db.one("SELECT 1 FROM items WHERE content_id=?", (cid,)):
        raise HTTPException(404, "Unknown file")
    db.update_item(cid, studied=time.time() if on else None, recheck=None)
    greeting.ticked(db, on)
    return {"ok": True}


# ---------------------------------------------------------------- your notes on a PDF

SHA = re.compile(r"[0-9a-f]{64}")


@app.get("/api/items/{cid}/notes")
def notes_get(cid: str, version: str = ""):
    p = _item_file(cid, version)
    sha = version or _sha(p)
    out = {"sha": sha, "pages": notes.load(db, cid, sha), "old": None}
    old = None if version else notes.older(db, cid, sha)
    if old:
        out["old"] = {"sha": old["sha256"], "count": old["count"], "file": _old_version(cid, old["sha256"]) is not None}
    return out


@app.post("/api/items/{cid}/notes")
async def notes_save(cid: str, req: Request):
    """{sha: which version of the file, pages: {"0": [notes], ...}}: only the pages that changed."""
    b = await req.json()
    sha, pages = str(b.get("sha") or ""), b.get("pages")
    if not SHA.fullmatch(sha) or not isinstance(pages, dict) or not all(
            re.fullmatch(r"\d{1,6}", k) and isinstance(v, list) and all(isinstance(n, dict) for n in v)
            for k, v in pages.items()):
        raise HTTPException(400, "Those notes can't be read.")
    if not db.one("SELECT 1 FROM items WHERE content_id=?", (cid,)):
        raise HTTPException(404, "Unknown file")
    notes.save(db, cid, sha, pages)
    db.update_item(cid, seen_app=time.time())
    return {"ok": True}


@app.post("/api/items/{cid}/notes/carry")
async def notes_carry(cid: str, req: Request):
    """The file was updated: copy your notes to the new version, or just stop asking."""
    b = await req.json()
    old = str(b.get("from") or "")
    if b.get("dismiss"):
        notes.settle(db, cid, old)
        return {"ok": True}
    if type(b.get("n_pages")) is not int or b["n_pages"] < 1:
        raise HTTPException(400, "How many pages does the new version have?")
    return notes.carry(db, cid, old, _sha(_item_file(cid)), b["n_pages"])


@app.post("/api/items/{cid}/export")
async def notes_export(cid: str, req: Request, sha: str = "", overwrite: bool = False):
    """The PDF with your notes, made by the viewer; written next to the original, which is only read."""
    p = _item_file(cid)
    body = await req.body()

    def work():
        if sha != _sha(p):
            raise HTTPException(409, "This file was updated. Open it again, then export.")
        target, exists = notes.export_path(db, p)
        if exists and not overwrite:
            return {"ok": False, "exists": target.name}
        if not body.startswith(b"%PDF"):
            raise HTTPException(400, "That isn't a PDF.")
        source = p if p.suffix.lower() == ".pdf" else office.cached_pdf(p)
        flat = notes.export(db, p, target, source.read_bytes(), body, sha256_file)
        return {"ok": True, "name": target.name, "path": str(target), "flat": flat}
    try:
        return await asyncio.to_thread(work)
    except PermissionError:
        raise HTTPException(409, "The older copy is open in another program. Close it and export again.")
    except OSError as e:
        raise HTTPException(500, f"Couldn't write the copy: {plain(e)}")


# ---------------------------------------------------------------- the exam bundle

@app.get("/api/bundle")
def bundle_job():
    return bundle.job


@app.get("/api/bundle/{key}")
def bundle_files(key: str):
    """What can go in, for the dialog. Reads your folder, asks the CMS nothing."""
    s, d, sy = _bundle_course(key)
    listed = bundle.files(s, d, key)
    out = [{**{k: f[k] for k in ("id", "title", "kind", "solution", "formula", "n", "why", "size", "pages", "update")}, "marked": len(f["marked"]), "copy": bool(f["path"]) and not f["old"], "text": bool(f["path"]) and not f["old"] and toolbox.FINE["text"](f)} for f in listed]
    for f, o in zip(listed, out):
        o["office"] = not f["why"] and office.is_office(Path(f["path"]))
        o["convert"] = o["office"] and not office.cached_pdf(Path(f["path"])).is_file()
    return {"files": out, "weeks": bundle.weeks(listed), "folder": str(bundle.folder(s, sy, key)), "last": toolbox.choices(s, key),
            "exams": [{"id": e["id"], "title": e["title"], "due": e["due"], "upto": bundle.upto(listed, e["due"])}
                      for e in deadlines.shown(d) if e["kind"] == "exam" and e["course_key"] == key and e["due"]]}


def _bundle_course(key: str) -> tuple:
    """The real settings, database and syncer: the work goes on in a thread, where the ones above mean the active semester."""
    s, d, sy = semesters.get(_viewed.get())
    if key not in s["courses"]:
        raise HTTPException(404, "Unknown course.")
    if not s["root_folder"] or sy.folder_gone():
        raise HTTPException(409, f"{s['root_folder'] or 'Your main folder'} wasn't found.")
    return s, d, sy


@app.post("/api/bundle")
async def bundle_start(req: Request):
    """{course, ids, per: slides on a page, marked: only pages you wrote on, name, notes: files to put in with your notes, overwrite}.
    ask: "size" = how big it would get, "name" = whether that name is taken."""
    b = await req.json()

    def work():
        s, d, sy = _bundle_course(str(b.get("course") or ""))
        key, name, over = str(b["course"]), str(b.get("name") or ""), bool(b.get("overwrite"))
        ids, per, marked = [str(i) for i in b.get("ids") or []], b.get("per", 1), bool(b.get("marked"))
        if per not in bundle.PER_PAGE:
            raise bundle.BundleError("Choose 1, 2, 4 or 6 slides per page.")
        if b.get("ask") == "size":
            return bundle.estimate(bundle.files(s, d, key), ids, per, marked)
        if b.get("ask"):
            if bundle.job["running"]:
                raise bundle.BundleError("A bundle is already being made. Try again when it's done.")
            bundle.clear_notes()
            p, exists = bundle.target(s, d, sy, key, name)
            return {"ok": True} if over or not exists else {"ok": False, "exists": p.name}
        return bundle.start(s, d, sy, key, ids, name, [str(i) for i in b.get("notes") or []], over, per, marked)
    try:
        return await asyncio.to_thread(work)
    except bundle.BundleError as e:
        raise HTTPException(400, e.text)


@app.post("/api/bundle/cancel")
def bundle_cancel():
    bundle.cancel()
    return {"ok": True}


@app.post("/api/toolbox")
async def toolbox_start(req: Request):
    """See toolbox.start; ask: "size" = the estimate, "name" = whether an export with that name is there."""
    b = await req.json()

    def work():
        key = str(b.get("course") or "")
        s, d, sy = _bundle_course(key)
        if b.get("ask") == "size":
            return toolbox.estimate(bundle.files(s, d, key), b.get("ids") or [], b.get("tools") or [], toolbox.limits(s, b), b.get("per", 1), search.lengths(s), bool(b.get("marked")))
        if b.get("ask"):
            bundle.clear_notes()
        return toolbox.start(s, d, sy, key, b)
    try:
        return await asyncio.to_thread(work)
    except bundle.BundleError as e:
        raise HTTPException(400, e.text)


@app.post("/api/toolbox/choices")
async def toolbox_choices(req: Request):
    """{course, choices} remembers them, {course, reset} forgets them."""
    b = await req.json()
    if b.get("course") not in settings["courses"]:
        raise HTTPException(404, "Unknown course.")
    try:
        return {"ok": True, "last": toolbox.choices(settings, b["course"], b.get("choices"), bool(b.get("reset")))}
    except bundle.BundleError as e:
        raise HTTPException(400, e.text)


@app.post("/api/toolbox/folder")
async def toolbox_folder(req: Request):
    """{course, path}: save this course's exports there from now on. Without a path: back to the folder from Settings."""
    b = await req.json()
    if b.get("course") not in settings["courses"]:
        raise HTTPException(404, "Unknown course.")
    try:
        return {"ok": True, "folder": str(await asyncio.to_thread(toolbox.save_to, settings, b["course"], b.get("path"))), "to": settings["export_to"]}
    except bundle.BundleError as e:
        raise HTTPException(400, e.text)


@app.get("/api/toolbox/old")
def toolbox_old():
    return toolbox.old()


@app.post("/api/toolbox/clear")
def toolbox_clear():
    """The exports the app made, to the Recycle Bin."""
    try:
        return toolbox.clear()
    except bundle.BundleError as e:
        raise HTTPException(400, e.text)


@app.post("/api/bundle/notes/{cid}")
async def bundle_notes(cid: str, req: Request, sha: str = ""):
    """One file with your notes in it, drawn by the viewer, for the bundle that's started next."""
    body = await req.body()
    p = await asyncio.to_thread(_item_file, cid)
    if sha != await asyncio.to_thread(_sha, p):
        raise HTTPException(409, "This file was updated.")
    if not body.startswith(b"%PDF"):
        raise HTTPException(400, "That isn't a PDF.")
    await asyncio.to_thread(bundle.keep_notes, cid, sha, body)
    return {"ok": True}


# ---------------------------------------------------------------- deadlines and exams

@app.get("/api/deadlines")
def deadlines_get():
    return [*deadlines.shown(db), *deadlines.maybe(db)]


def _due(text) -> str | None:
    text = str(text or "").strip()
    if not text:
        return None
    if not re.fullmatch(r"\d{4}-\d\d-\d\d(T\d\d:\d\d)?", text):
        raise HTTPException(400, "That date can't be read.")
    try:
        time.strptime(text, "%Y-%m-%dT%H:%M" if "T" in text else "%Y-%m-%d")
    except ValueError:
        raise HTTPException(400, "That date doesn't exist.")
    return text


@app.post("/api/deadlines")
async def deadlines_save(req: Request):
    """Add one of yours, or change any ({id}): a check won't undo it."""
    b = await req.json()
    title, due = str(b.get("title") or "").strip()[:120], _due(b.get("due"))
    course, kind = str(b.get("course_key") or ""), "exam" if b.get("kind") == "exam" else "deadline"
    if not title:
        raise HTTPException(400, "Give it a name.")
    if course not in settings["courses"]:
        raise HTTPException(400, "Choose a course.")
    if kind == "exam" and not due:
        raise HTTPException(400, "Choose the exam's date.")
    if b.get("id"):
        db.x("UPDATE deadlines SET title=?, due=?, course_key=?, edited=1, hidden=CASE WHEN kind='maybe' THEN 0 ELSE hidden END, kind=CASE WHEN kind='maybe' THEN ? ELSE kind END WHERE id=?", (title, due, course, kind, int(b["id"])))
        return {"ok": True, "id": int(b["id"])}
    new = db.x("INSERT INTO deadlines (course_key,title,due,text,kind,source,edited,created) VALUES (?,?,?,'',?,'you',1,?)",
               (course, title, due, kind, time.time()))
    return {"ok": True, "id": new}


@app.post("/api/deadlines/{did}/delete")
def deadlines_delete(did: int):
    """Hidden, not removed, so the next check doesn't bring it back and Undo can."""
    db.x("UPDATE deadlines SET hidden=CASE WHEN kind='maybe' THEN 2 ELSE 1 END WHERE id=?", (did,))
    return {"ok": True}


@app.post("/api/deadlines/{did}/restore")
def deadlines_restore(did: int):
    db.x("UPDATE deadlines SET hidden=CASE WHEN kind='maybe' THEN 1 ELSE 0 END WHERE id=?", (did,))
    return {"ok": True}


def _export(path: str) -> Path | None:
    """The folder of an export the app made, or a file it made in there."""
    want = os.path.normcase(path)
    return next((p for x in toolbox._made() for p in (Path(x["path"]), *(Path(x["path"]) / f for f in x["files"])) if os.path.normcase(str(p)) == want), None)


def _special(what: str) -> Path | None:
    """The app's own folders, by name: their paths come from the settings. Made if they aren't there yet."""
    root = settings["root_folder"]
    if what == "backups":
        return backup.folder(settings)
    if what == "exports":
        p = toolbox.folder(settings)
        p.mkdir(parents=True, exist_ok=True)
        return p
    if what == "root" and root:
        return Path(root)
    if what in ("old", "inbox") and root:
        p = Path(root) / (OLD_DIR if what == "old" else INBOX_DIR)
        if p.parent.is_dir():
            p.mkdir(exist_ok=True)
        return p
    return None


@app.post("/api/open")
async def open_path(req: Request):
    """{path, reveal: show it in its folder} for a file in your folder or an export, or {special: one of the app's folders}."""
    b = await req.json()

    def work():
        special, path = str(b.get("special") or ""), str(b.get("path") or "")
        p = _special(special) if special else _in_root(path) or _export(path)
        if p is None:
            raise HTTPException(403, "Only files inside your main folder can be opened.")
        if not p.exists():
            raise HTTPException(404, "That file isn't there any more.")
        if os.name != "nt":
            subprocess.Popen(["xdg-open", str(p)])
        elif b.get("reveal") and p.is_file():
            paths.reveal(p)
        else:
            os.startfile(str(p))  # type: ignore[attr-defined]
        return {"ok": True}
    return await asyncio.to_thread(work)


@app.post("/api/quit")
def quit_app():
    if hooks["quit"]:          # the desktop app: stop the window, tray icon and server
        threading.Thread(target=lambda: (time.sleep(0.3), hooks["quit"]()), daemon=True).start()
        return {"ok": True}

    def bye():
        time.sleep(0.5)
        try:
            from .store import app_dir
            (app_dir() / "running.json").unlink(missing_ok=True)
        finally:
            os._exit(0)
    threading.Thread(target=bye, daemon=True).start()
    return {"ok": True}
