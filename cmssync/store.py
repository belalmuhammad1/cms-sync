# SPDX-License-Identifier: GPL-3.0-or-later
"""Where the app keeps its memory: settings, the saved password, and the file database.

From the student's point of view: this is why the app remembers which files you
already have, your rules and your courses between runs. Everything stays on your
own laptop (in %APPDATA%\\CMSSync); the password goes into Windows Credential Manager.
"""
from __future__ import annotations

import copy
import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

APP_NAME = "CMSSync"


def app_dir() -> Path:
    if os.environ.get("CMSSYNC_HOME"):
        p = Path(os.environ["CMSSYNC_HOME"])
    elif os.name == "nt" and os.environ.get("APPDATA"):
        p = Path(os.environ["APPDATA"]) / APP_NAME
    else:
        p = Path.home() / ".cmssync"
    p.mkdir(parents=True, exist_ok=True)
    return p


# ---------------------------------------------------------------- settings

DEFAULT_SETTINGS = {
    "username": "",
    "root_folder": "",
    "base_url": "https://cms.guc.edu.eg",
    "courses": {},          # course_key -> {code, name, folder, enabled, auto}
    "rules": {},            # student's changes on top of rules.DEFAULT_RULES
    "daily_time": "20:00",
    "daily_enabled": False,
    "check_on_open": True,  # check the CMS when the dashboard opens
    "auto_check": True,     # check by itself while the app runs
    "check_every_hours": 6, # ...this often (one of CHECK_HOURS)
    "auto_checks_paused": False,
    "notify_new": True,     # a Windows pop-up when an automatic check finds something
    "tray_hint_shown": False,
    "setup": "",            # where the first-run setup is: a step (firstrun.STEPS) or "done"; empty: settings from before it existed
    "seen_version": "",             # the last version whose "What's new" was closed
    "display_name": "",     # what the greeting calls you; empty: greeting.auto_name
    "cms_name": "",
    "greet_days": True,     # the greeting on Home: special days, streak, last week's recap, study tips
    "hijri_adjust": 0,      # -1, 0 or 1 day, when your country's Ramadan and Eid differ from the calendar
    "greet_streak": True,
    "greet_recap": True,
    "greet_tips": False,
    "recap_shown": "",      # the day this week's recap was first shown
    "badge_days": 7,        # how long "New"/"Updated" badges stay on
    "browser": "app",       # app (own window) | chrome | edge | firefox | default
    "theme": "system",      # system (like Windows, the default) | light | dark
    "text_size": "normal",  # small | normal | large
    "density": "comfortable",   # the lists: compact | comfortable
    "menu_small": False,    # is the menu on the left folded to its icons?
    "backup_folder": "",    # empty: "_CMS Sync backups" in the main folder (backup.py)
    "backup_auto": True,    # make the daily backup by itself
    "exports_folder": "",   # empty: "CMS Sync exports" in Documents (toolbox.py)
    "export_to": {},        # chosen on the Export page itself: {last, courses: {course: folder}}
    "toolbox": {},          # the AI toolbox's last choices per course
    "ai": "gemini_free",    # the AI you chose last on the Export page; a course can have its own (in "toolbox")
    "ai_chosen": False,     # did you choose it? (never an empty "ai": version 1.0 can't open its toolbox then)
    "ai_custom": {},        # "My own limits", as you set them last
    "ai_limits": {},        # your own numbers for what an AI takes; the rest is in toolbox.AIS
    "ai_prompts": None,     # your own list; None: the ones that come with the app
    "help_closed": [],      # pages whose explanation you closed
    "found_semester": None, # a newer one seen on the CMS: {cms, courses, snoozed} (semesters.py)
    "seasons": [],          # the semesters the CMS listed at the last check
    "layout": {},           # how files are arranged in the main folder (layout.py); empty: one folder per course
    "last_sync": None,
    "last_here": None,      # when you last used the window (Home: "Since you were last here")
}


CHECK_HOURS = (1, 2, 3, 6, 12, 24)


# Each semester has its own folder, courses and database; all other settings (and the rules) are shared.
# Reading or writing one of these goes to the semester's record, see Settings.sem().
SEMESTER_KEYS = ("root_folder", "courses", "last_sync", "last_here", "layout")


def season_of(key: str, cfg: dict) -> str:
    """The CMS's number for the semester a course is in: "202-70" -> "70" (the sid in its address)."""
    return str(cfg.get("season_id") or key.rpartition("-")[2])


def _first_semester(data: dict) -> dict:
    """Settings from before semesters: everything there becomes the first one. Nothing on disk moves."""
    old = {k: data.pop(k) for k in SEMESTER_KEYS if k in data}
    seasons = [s for s in (season_of(k, c) for k, c in (old.get("courses") or {}).items()) if s.isdigit()]
    folder = re.search(r"semester\s*(\d{1,2})$", str(old.get("root_folder") or ""), re.I)     # "D:\\Uni\\Semester 5"
    number = int(folder.group(1)) if folder else None           # not known: the app asks
    data["semesters"] = {"1": {"cms": max(seasons, key=int, default=""), "number": number,
                               "name": f"Semester {number}" if number else "", "db": "cmssync.db",
                               "archived": False, **old}}
    data["active"] = "1"
    return data


def _migrate(data: dict) -> dict:
    """Older settings had only the hours, with 0 meaning never: now a switch plus the interval."""
    hours = data.get("check_every_hours")
    if "auto_check" not in data and hours is not None:
        data["auto_check"] = hours > 0
    if hours not in CHECK_HOURS:
        data["check_every_hours"] = 6
    if data.get("theme") == "dark" and "text_size" not in data:     # before 1.1.0: dark was the default, so it wasn't always a choice
        data["theme"] = "system"
    if "ai" in data and "ai_chosen" not in data:
        data["ai_chosen"], data["ai"] = bool(data["ai"]), data["ai"] or "gemini_free"
    return data


def upgrade(data: dict) -> dict:
    """Settings written by any older version, as this version keeps them."""
    data = _migrate(data)
    return data if data.get("semesters") else _first_semester(data)


class Settings:
    def __init__(self):
        self.path = app_dir() / "settings.json"
        self._lock = threading.Lock()
        self.sem_id = ""            # "": the active semester, whichever that is at the moment
        stored = {}
        new = not self.path.exists() and not any(app_dir().glob("cmssync*.db"))
        if self.path.exists():
            try:
                stored = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        self.data = {k: copy.deepcopy(v) for k, v in DEFAULT_SETTINGS.items() if k not in SEMESTER_KEYS}
        self.data.update(upgrade(stored))
        if new:                     # nobody used the app here before: the first-run setup shows
            self.data["setup"] = "welcome"
            self.save()

    def view(self, sem_id: str) -> "Settings":
        """The same settings, seen from one semester."""
        v = copy.copy(self)
        v.sem_id = sem_id
        return v

    def sem(self) -> dict:
        """This semester's record: cms (season id), number, name, db (file), archived, and SEMESTER_KEYS."""
        return self.data["semesters"][self.sem_id or self.data["active"]]

    def setting_up(self) -> bool:
        """The first-run setup isn't finished: nothing runs by itself yet. (No step: settings from before it existed.)"""
        return (self["setup"] or "done") != "done"

    def sem_name(self) -> str:
        s = self.sem()
        return s["name"] or (f"Semester (CMS code {s['cms']})" if s["cms"] else "My semester")

    def save(self):
        with self._lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)

    def __getitem__(self, k):
        return (self.sem() if k in SEMESTER_KEYS else self.data).get(k, DEFAULT_SETTINGS.get(k))

    def __setitem__(self, k, v):
        (self.sem() if k in SEMESTER_KEYS else self.data)[k] = v
        if k == "root_folder":
            self.sem().pop("folder_seen", None)
        self.save()


# ---------------------------------------------------------------- password

_mem_passwords: dict[str, str] = {}


def save_password(username: str, password: str, remember: bool = True) -> bool:
    _mem_passwords[username] = password
    if not remember:
        return True
    try:
        import keyring
        keyring.set_password(APP_NAME, username, password)
        return True
    except Exception:
        return False


def load_password(username: str) -> str | None:
    if username in _mem_passwords:
        return _mem_passwords[username]
    try:
        import keyring
        return keyring.get_password(APP_NAME, username)
    except Exception:
        return None


def forget_password(username: str):
    _mem_passwords.pop(username, None)
    try:
        import keyring
        keyring.delete_password(APP_NAME, username)
    except Exception:
        pass


# ---------------------------------------------------------------- database

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    content_id TEXT PRIMARY KEY,
    course_key TEXT, title TEXT, category TEXT, description TEXT, week TEXT,
    url TEXT, ext TEXT, upload_ts TEXT, seen INTEGER, cms_filename TEXT,
    status TEXT,            -- have | pending_new | pending_update | review | ignored | missing | error
    local_path TEXT, sha256 TEXT, size INTEGER,
    plan_name TEXT, plan_folder TEXT, plan_reason TEXT, plan_type TEXT,
    override_name TEXT, override_folder TEXT,
    skip_upload_ts TEXT,    -- a version the student undid; never re-apply it
    change TEXT, changed_at REAL,   -- 'new' / 'updated' badge
    first_seen REAL, last_seen REAL, error TEXT,
    update_seen REAL,       -- when a check first saw the update that is waiting
    last_page INTEGER,      -- where you stopped reading it in the app
    seen_app REAL,          -- when you last opened it in the app (the CMS's own flag is "seen")
    studied REAL,           -- when you ticked it as studied
    recheck REAL            -- when its content changed after that; cleared when you open it or tick it again
);
CREATE TABLE IF NOT EXISTS local_files (
    path TEXT PRIMARY KEY, size INTEGER, mtime REAL, sha256 TEXT
);
CREATE TABLE IF NOT EXISTS remote_sizes (   -- CMS file sizes we already asked for (url has the upload time)
    url TEXT PRIMARY KEY, size INTEGER
);
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL, action TEXT, content_id TEXT, path TEXT, old_path TEXT,
    detail TEXT, undone INTEGER DEFAULT 0, run_id TEXT
);
CREATE TABLE IF NOT EXISTS annotations (    -- your notes on a PDF, for one version of the file (notes.py)
    content_id TEXT, sha256 TEXT, data TEXT, count INTEGER, updated REAL,
    carried INTEGER DEFAULT 0,              -- 1: you decided what to do with them on a newer version
    PRIMARY KEY (content_id, sha256)
);
CREATE TABLE IF NOT EXISTS exports (        -- annotated copies the app made: not course files
    path TEXT PRIMARY KEY, sha256 TEXT, made REAL
);
CREATE TABLE IF NOT EXISTS deadlines (
    id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE,      -- key: which text on the CMS it came from
    course_key TEXT, title TEXT, due TEXT,                      -- 2026-11-28 or 2026-11-28T23:59, or none
    text TEXT, kind TEXT,                                       -- deadline | exam
    source TEXT,                                                -- item | page (from the CMS) | you
    edited INTEGER DEFAULT 0, hidden INTEGER DEFAULT 0, created REAL
);
CREATE TABLE IF NOT EXISTS pairs (          -- sheet and solution: what you decided yourself (pairs.py finds the others)
    a TEXT, b TEXT, paired INTEGER,         -- 1: you paired them; 0: you undid it
    PRIMARY KEY (a, b)
);
CREATE TABLE IF NOT EXISTS gaps_hidden (    -- possible gaps you said aren't one (gaps.py)
    key TEXT PRIMARY KEY, created REAL
);
CREATE TABLE IF NOT EXISTS study_days (     -- for "4 days in a row" (greeting.py)
    day TEXT PRIMARY KEY, read REAL DEFAULT 0,      -- seconds in the viewer
    ticked INTEGER DEFAULT 0                -- 1: you ticked a file as studied
);
"""


NEW_COLUMNS = {"update_seen": "REAL", "last_page": "INTEGER", "seen_app": "REAL", "studied": "REAL", "recheck": "REAL"}
VIEW_COLUMNS = ("last_page", "seen_app", "studied", "recheck")     # written by you only: a check must not put old values back


class DB:
    def __init__(self, path: Path | None = None):
        self.path = path or (app_dir() / "cmssync.db")
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        have = {r["name"] for r in self.conn.execute("PRAGMA table_info(items)")}
        for col, kind in NEW_COLUMNS.items():       # databases made by older versions
            if col not in have:
                self.conn.execute(f"ALTER TABLE items ADD COLUMN {col} {kind}")
        self.conn.commit()

    def q(self, sql: str, args=()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def one(self, sql: str, args=()) -> dict | None:
        r = self.q(sql, args)
        return r[0] if r else None

    def x(self, sql: str, args=()):
        with self._lock:
            cur = self.conn.execute(sql, args)
            self.conn.commit()
            return cur.lastrowid

    def upsert_item(self, d: dict):
        cols = [c for c in d if c not in VIEW_COLUMNS]
        sql = (f"INSERT INTO items ({','.join(cols)}) VALUES ({','.join('?' * len(cols))}) "
               f"ON CONFLICT(content_id) DO UPDATE SET " +
               ",".join(f"{c}=excluded.{c}" for c in cols if c != "content_id"))
        self.x(sql, [d[c] for c in cols])

    def update_item(self, content_id: str, **kw):
        if not kw:
            return
        sets = ",".join(f"{k}=?" for k in kw)
        self.x(f"UPDATE items SET {sets} WHERE content_id=?", [*kw.values(), content_id])

    def log(self, action: str, content_id: str = "", path: str = "", old_path: str = "",
            detail: str = "", run_id: str = "") -> int:
        return self.x("INSERT INTO activity (ts,action,content_id,path,old_path,detail,run_id) VALUES (?,?,?,?,?,?,?)",
                      (time.time(), action, content_id, path, old_path, detail, run_id))
