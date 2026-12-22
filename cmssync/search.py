# SPDX-License-Identifier: GPL-3.0-or-later
"""Search inside all your files.

From the student's point of view: the Search page finds words inside the PDFs of a semester, and inside
PowerPoint and Word files you previewed as PDF. The text is read once per file, in the background, by a
second copy of the app with low priority. It's kept in %APPDATA%\\CMSSync\\search-<semester>.db: never in your
semester folder, not in backups, and it can always be made again. Your files are only read.
"""
from __future__ import annotations

import ctypes
import io
import json
import logging
import os
import re
import sqlite3
import subprocess
import threading
import time
import unicodedata
from contextlib import closing
from pathlib import Path

from . import office, rules as R, shortcuts
from .store import app_dir

VERSION = 1                 # raise it when the text is read differently: every index is made again
FILE_LIMIT = 120            # seconds for one file, then it's skipped
TIMED_OUT = 3               # exit code: one file took too long, go on with the others
PAGE = 100_000              # a page is stored as row <file> * PAGE + <page number>
OPEN, CLOSE = "\x02", "\x03"        # around a match in a snippet; never in the text itself
MAX_FILES, MAX_PAGES = 50, 4        # shown per search and per file; "more" shows the rest of a file
_lock = threading.Lock()            # starting the reader, stopping it, deleting an index
_now: dict = {"proc": None, "sem": ""}


def index_file(sem_id: str) -> Path:
    return app_dir() / f"search-{sem_id}.db"


def _id(s) -> str:
    return s.sem_id or s.data["active"]


def _delete(p: Path):
    for f in [p, Path(f"{p}-wal"), Path(f"{p}-shm")]:
        for wait in (0.2, 0.5, 1, 0):           # a search may be reading it right now
            try:
                f.unlink(missing_ok=True)
                break
            except OSError:
                time.sleep(wait)


def _connect(p: Path) -> sqlite3.Connection:
    c = sqlite3.connect(str(p), timeout=10)
    try:
        c.execute("PRAGMA journal_mode=WAL")
    except sqlite3.Error:
        c.close()
        raise
    return c


# ---------------------------------------------------------------- which files

def listed(s, db) -> list[dict]:
    """Course files on the laptop that can be searched: id, place, size, time, and the PDF to read
    (None: a PowerPoint or Word file you didn't preview as PDF yet)."""
    out = []
    for r in db.q("SELECT content_id, local_path FROM items WHERE local_path IS NOT NULL AND status<>'missing'"):
        p = Path(r["local_path"])
        try:
            if p.suffix.lower() != ".pdf" and not office.is_office(p):
                continue
            st = p.stat()
            pdf = p if p.suffix.lower() == ".pdf" else office.cached_pdf(p)
            out.append({"cid": r["content_id"], "path": str(p), "size": st.st_size, "mtime": st.st_mtime_ns,
                        "pdf": str(pdf) if pdf == p or pdf.is_file() else None})
        except OSError:
            continue                # deleted or moved since the last check
    return out


def _known(c: sqlite3.Connection) -> dict:
    return {r[0]: r[1:] for r in c.execute("SELECT cid, size, mtime, state, id FROM files")}


# ---------------------------------------------------------------- reading the files (the second copy)

def _open_index(p: Path) -> sqlite3.Connection:
    """The index, new if there is none, it's damaged, or an older version of the app made it."""
    c = None
    try:
        c = _connect(p)
        tables = c.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0]
        if tables and (c.execute("PRAGMA user_version").fetchone()[0] != VERSION
                       or c.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok"):
            raise sqlite3.DatabaseError("old or damaged")
    except sqlite3.OperationalError:
        if c is not None:           # busy, or the disk is full: that's not damage
            c.close()
        raise
    except sqlite3.DatabaseError:
        if c is not None:
            c.close()
        _delete(p)
        c = _connect(p)
    c.executescript(f"""
        CREATE TABLE IF NOT EXISTS files (id INTEGER PRIMARY KEY, cid TEXT UNIQUE, size INTEGER, mtime INTEGER,
                                          state TEXT, pages INTEGER);
        CREATE VIRTUAL TABLE IF NOT EXISTS pages USING fts5(text, tokenize='unicode61 remove_diacritics 2');
        PRAGMA user_version={VERSION};""")
    return c


def tidy(text: str) -> str:
    """The text of a page as you'd type it: "ﬁle" is "file", "conges-\\ntion" is "congestion"."""
    t = unicodedata.normalize("NFKC", text).replace("\xad", "")
    t = re.sub(r"([a-z])-[ \t]*\n\s*([a-z])", r"\1\2", t)
    t = "".join(" " if unicodedata.category(ch) in ("Cc", "Cs") else ch for ch in t)
    return re.sub(r"\s+", " ", t).strip()


def read_pdf(path: str) -> tuple[str, list[str]]:
    """(state, text per page). State: ok, notext (a scan), locked (password) or failed."""
    import pypdf
    try:
        data = Path(path).read_bytes()          # then it's closed: it can be moved or replaced meanwhile
    except OSError:
        return "busy", []                       # open in another program: next time
    try:
        pdf = pypdf.PdfReader(io.BytesIO(data))
        if pdf.is_encrypted and not pdf.decrypt(""):
            return "locked", []
        pages = []
        for page in pdf.pages[:PAGE - 1]:
            try:
                pages.append(tidy(page.extract_text() or ""))
            except Exception:                   # one damaged page: the others still count
                pages.append("")
    except pypdf.errors.DependencyError:
        return "locked", []
    except Exception:
        return "failed", []
    return ("ok" if any(pages) else "notext"), pages


def _save(c: sqlite3.Connection, f: dict, state: str, pages: list[str]):
    """One file is one transaction: stopping halfway leaves nothing half done."""
    with c:
        old = c.execute("SELECT id FROM files WHERE cid=?", (f["cid"],)).fetchone()
        if old:
            _forget(c, old[0])
        n = c.execute("INSERT INTO files (cid,size,mtime,state,pages) VALUES (?,?,?,?,?)",
                      (f["cid"], f["size"], f["mtime"], state, len(pages))).lastrowid
        c.executemany("INSERT INTO pages (rowid,text) VALUES (?,?)",
                      [(n * PAGE + i, t) for i, t in enumerate(pages, 1) if t])


def _forget(c: sqlite3.Connection, n: int):
    c.execute("DELETE FROM pages WHERE rowid BETWEEN ? AND ?", (n * PAGE, n * PAGE + PAGE - 1))
    c.execute("DELETE FROM files WHERE id=?", (n,))


def _waiting(files: list[dict], known: dict) -> list[dict]:
    """Files whose text isn't in the index yet, or that changed. Moving or renaming one changes nothing."""
    return [f for f in files if f["pdf"] and known.get(f["cid"], ())[:2] != (f["size"], f["mtime"])]


def update(index: Path, files: list[dict], began=None):
    """Bring the index up to date. began(file or None) hears which file is being read."""
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)
    with closing(_open_index(index)) as c:
        known, here = _known(c), {f["cid"]: f for f in files}
        for cid, (size, mtime, _, n) in known.items():
            f = here.get(cid)
            if not f or (not f["pdf"] and (size, mtime) != (f["size"], f["mtime"])):
                with c:                         # gone, or changed and not previewed again yet
                    _forget(c, n)
        for f in _waiting(files, known):
            if began:
                began(f)
            state, pages = read_pdf(f["pdf"])
            if began:
                began(None)
            if state != "busy":
                _save(c, f, state, pages)
        with c:
            c.execute("INSERT INTO pages(pages) VALUES('optimize')")


def reader_main(todo: str) -> int:
    """What `main.py --index <file>` runs: reads the files on the list, and stops when the app does."""
    p = Path(todo)
    job = json.loads(p.read_text(encoding="utf-8"))
    p.unlink(missing_ok=True)
    now: dict = {"file": None, "since": 0.0}
    index = Path(job["index"])

    def app_gone():
        if os.name != "nt":
            return
        k = ctypes.windll.kernel32                          # type: ignore[attr-defined]
        k.OpenProcess.restype = ctypes.c_void_p
        k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        h = k.OpenProcess(0x00100000, False, job["parent"])     # SYNCHRONIZE
        if h:
            k.WaitForSingleObject(h, 0xFFFFFFFF)
        os._exit(0)

    def too_long():
        while True:
            time.sleep(0.5)
            f = now["file"]
            if f and time.monotonic() - now["since"] > job["limit"]:
                with closing(_connect(index)) as c:
                    _save(c, f, "failed", [])
                os._exit(TIMED_OUT)

    def began(f):
        now.update(since=time.monotonic(), file=f)

    threading.Thread(target=app_gone, daemon=True).start()
    threading.Thread(target=too_long, daemon=True).start()
    update(index, job["files"], began)
    return 0


# ---------------------------------------------------------------- the app's side: when to read

def start_reader(sem_id: str, files: list[dict], limit: int = FILE_LIMIT) -> subprocess.Popen:
    index = index_file(sem_id)
    todo = index.with_suffix(".todo.json")
    todo.write_text(json.dumps({"index": str(index), "parent": os.getpid(), "limit": limit, "files": files}), encoding="utf-8")
    exe, args, cwd, _ = shortcuts.target()
    # no window, and below everything else you're doing
    return subprocess.Popen([exe, *([args.strip('"')] if args else []), "--index", str(todo)], cwd=cwd, close_fds=True,
                            creationflags=0x08000000 | 0x00004000 if os.name == "nt" else 0)


def _stop_reader(only: str = ""):
    p = _now["proc"]
    if p and p.poll() is None and (not only or _now["sem"] == only):
        p.terminate()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            pass


def remove(sem_id: str):
    """The semester was deleted from the app: its index goes too."""
    with _lock:
        _stop_reader(sem_id)
        _delete(index_file(sem_id))
        index_file(sem_id).with_suffix(".todo.json").unlink(missing_ok=True)


class Watcher:
    """Keeps every semester's index up to date while the app runs: the active one first."""

    LOOK = 3                # seconds between looks at the list of files (cheap)
    LOOK_WELL = 300         # and at the files themselves: you may have changed one yourself

    def __init__(self, semesters):
        self.semesters = semesters
        self._stop = threading.Event()
        self._list: dict = {}           # semester -> what the list looked like, and when we looked well
        self._done: dict = {}           # semester -> the files of the last run

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._stop.set()
        with _lock:
            _stop_reader()

    def _run(self):
        while not self._stop.wait(self.LOOK):
            try:
                self.look()
            except Exception as e:          # never stops for good; tries again at the next look
                print(f"[search] {e!r}")

    def look(self):
        active = self.semesters.active
        for sem_id in sorted(self.semesters.settings.data["semesters"], key=lambda x: (x != active, -int(x))):
            if self._stop.is_set():
                return
            s, db, sy = self.semesters.get(sem_id)
            if sy.progress["running"] or not s["root_folder"] or sy.folder_gone():
                continue                    # after the check or download; and a folder that's away keeps its index
            try:
                previews = office.cache_dir().stat().st_mtime_ns
            except OSError:
                previews = 0
            sign = (db.q("SELECT content_id, local_path, status, sha256, size FROM items ORDER BY content_id"), previews)
            was = self._list.get(sem_id)
            if was and was[0] == sign and time.monotonic() - was[1] < self.LOOK_WELL:
                continue
            files = listed(s, db)
            if self._done.get(sem_id) != files or not index_file(sem_id).exists():
                code = self._read(sem_id, files)
                if code == TIMED_OUT:
                    return                  # that file is marked; the rest at the next look
                if not status(s, db)["waiting"]:
                    self._done[sem_id] = files
            self._list[sem_id] = (sign, time.monotonic())       # a file that was open elsewhere: again at the next good look

    def _read(self, sem_id: str, files: list[dict]) -> int:
        with _lock:
            if self._stop.is_set() or sem_id not in self.semesters.settings.data["semesters"]:
                return 0
            p = start_reader(sem_id, files)
            _now.update(proc=p, sem=sem_id)
        code = p.wait()
        if code not in (0, TIMED_OUT) and not self._stop.is_set():
            print(f"[search] the reader stopped with code {code}")
        return code


# ---------------------------------------------------------------- searching

def words(q: str) -> list[str]:
    """What to look for: single words, and "words in quotes" together."""
    out = []
    for m in re.finditer(r'"([^"]*)"?|([^\s"]+)', unicodedata.normalize("NFKC", q)[:300]):
        w = " ".join((m[1] if m[1] is not None else m[2]).split())
        if any(ch.isalnum() for ch in w) and w not in out:
            out.append(w)
    return out[:12]


def _match(ws: list[str]) -> str:
    """For SQLite: a page needs all of them. A single word also finds longer ones (flow -> flows)."""
    return " AND ".join(f'"{w}"' + ("*" if " " not in w and len(w) > 1 and w[-1].isalnum() else "") for w in ws)


def lengths(s) -> dict[str, int]:
    """{file: characters in it}, for the files that have been read."""
    p = index_file(_id(s))
    if not p.exists():
        return {}
    try:
        with closing(_connect(p)) as c:
            n = dict(c.execute(f"SELECT rowid / {PAGE}, SUM(LENGTH(text)) FROM pages GROUP BY 1"))
            return {cid: n.get(i, 0) for i, cid in c.execute("SELECT id, cid FROM files WHERE state IN ('ok','notext')")}
    except sqlite3.Error:
        return {}                               # being made right now


def status(s, db) -> dict:
    """How far the reading is, and what can't be searched."""
    files = listed(s, db) if s["root_folder"] else []
    known: dict = {}
    p = index_file(_id(s))
    if p.exists():
        try:
            with closing(_connect(p)) as c:
                known = _known(c)
        except sqlite3.Error:
            pass                                # not made yet, or being made again
    states = [known[f["cid"]][2] for f in files if known.get(f["cid"], ())[:2] == (f["size"], f["mtime"])]
    todo = len(_waiting(files, known))
    return {"done": states.count("ok"), "waiting": todo, "notext": states.count("notext"), "locked": states.count("locked"),
            "failed": states.count("failed"), "office": len(files) - len(states) - todo}


def find(s, db, sy, q: str, course: str = "", kind: str = "", one: str = "") -> dict:
    """Files with the words, best first: {files, more}. one: all pages of only this file."""
    ws, p = words(q), index_file(_id(s))
    if not ws or not p.exists():
        return {"files": [], "more": 0}
    items = {}
    for r in db.q("SELECT * FROM items WHERE local_path IS NOT NULL AND status<>'missing'"):
        if (not course or r["course_key"] == course) and (not one or r["content_id"] == one):
            r["kind"] = R.kind_of(r)
            if not kind or r["kind"] == kind:
                items[r["content_id"]] = r
    try:
        with closing(_connect(p)) as c:
            cids = {n: cid for n, cid in c.execute("SELECT id, cid FROM files") if cid in items}
            hits: dict = {}
            for row, rank in c.execute("SELECT rowid, rank FROM pages WHERE pages MATCH ?", (_match(ws),)):
                if row // PAGE in cids:
                    hits.setdefault(row // PAGE, []).append((rank, row))
            found, places = [], set()
            for n, pages in sorted(hits.items(), key=lambda h: min(h[1])[0]):
                place = os.path.normcase(items[cids[n]]["local_path"])
                if place not in places:         # two CMS entries for one file on your laptop
                    places.add(place)
                    found.append((n, pages))
            out = []
            for n, pages in found[:MAX_FILES]:
                best = sorted(row for _, row in sorted(pages)[:200 if one else MAX_PAGES])
                text = dict(c.execute(f"SELECT rowid, snippet(pages,0,?,?,'…',24) FROM pages WHERE pages MATCH ? AND rowid IN ({','.join('?' * len(best))})",
                                      (OPEN, CLOSE, _match(ws), *best)))
                i = items[cids[n]]
                out.append({"cid": i["content_id"], "title": i["title"], "name": Path(i["local_path"]).name, "ext": Path(i["local_path"]).suffix.lower(),
                            "course_key": i["course_key"], "course": sy.course_label(i["course_key"]), "kind": i["kind"], "week": i["week"],
                            "hits": len(pages), "pages": [{"page": row % PAGE, "text": text.get(row, "")} for row in best]})
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return {"files": [], "more": 0}     # being made right now
        raise
    except sqlite3.DatabaseError:               # damaged: the next look makes a new one
        with _lock:
            if not (_now["proc"] and _now["proc"].poll() is None):
                _delete(p)
        return {"files": [], "more": 0}
    return {"files": out, "more": max(0, len(found) - MAX_FILES)}
