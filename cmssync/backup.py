# SPDX-License-Identifier: GPL-3.0-or-later
"""Backups of everything that isn't on the CMS, and restoring one.

From the student's point of view: each semester has one backup zip, in "_CMS Sync backups" in that semester's
folder, with your notes, studied ticks, deadlines, exam dates, activity, settings and rules. It's made again at
most once a day, and only when something changed; the one before is kept as "(previous)". An archived
semester's zip is renamed to "final backup" and never written again. The password is never in a backup, and
neither are the course files (archive.py makes a zip with those, if you ask).

Restoring happens in two halves, because the running app has the database open: stage() checks the zip and
puts it ready, the app restarts, and apply_pending() swaps it in before anything reads the old one.
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import time
import zipfile
from pathlib import Path

from .errors import Said, plain
from .rules import safe_name
from .store import SEMESTER_KEYS, app_dir, upgrade

DIR = "_CMS Sync backups"       # in the semester's folder, unless you choose another place
SAFETY = "Safety backup before restore.zip"
FORMAT = 2                      # 1: from before semesters. A newer app may raise it
FILES = ("cmssync.db", "settings.json")     # only these: never the log, the window's data or running.json
TABLES = ("items", "activity", "annotations", "exports", "deadlines", "study_days", "pairs", "gaps_hidden")       # yours; the others are caches
CHANGES_ANYWAY = {"last_sync", "last_here", "folder_seen", "found_semester", "seasons", "tray_hint_shown", "setup", "seen_version", "recap_shown", "cms_name", "archived", "semesters", "active"}
MAX_SIZE = 1 << 30
FRESH = 600                     # a staged restore older than this (seconds) was never started: forget it
LOOK_EVERY = 600                # how often (seconds) to look whether something changed today

_lock = threading.Lock()
errors: dict[str, str] = {}     # semester -> why its last backup failed
_told: dict[str, str] = {}      # semester -> the day you were told about that
_looked: dict[str, float] = {}


class BackupError(Said):
    pass


class Foreign(BackupError):
    """The zip that's there belongs to an older history than this database (a new laptop, not restored yet)."""


# ---------------------------------------------------------------- where

def folder(s) -> Path | None:
    """The backup folder: the chosen one, or the one in this semester's folder."""
    if s["backup_folder"]:
        return Path(s["backup_folder"])
    return Path(s["root_folder"]) / DIR if s["root_folder"] else None


def _names(s, name: str = "") -> tuple[str, str, str]:
    n = safe_name(name or s.sem_name())
    return f"{n} backup.zip", f"{n} backup (previous).zip", f"{n} final backup.zip"


def _ready_folder(s) -> Path:
    f = folder(s)
    if f is None:
        raise BackupError("Choose your main folder first (Settings).")
    if s["backup_folder"]:
        if not f.is_dir():          # renamed, or a drive that isn't there: never made again by itself
            raise BackupError(f"The backup folder {f} wasn't found. Did you rename or move it?")
    elif not f.parent.is_dir():
        raise BackupError(f"The folder {f.parent} isn't there right now.")
    else:
        f.mkdir(exist_ok=True)
    return f


def newest(s) -> Path | None:
    """This semester's latest backup."""
    f = folder(s)
    found = []
    for n in (_names(s)[0], _names(s)[2]) if f else ():
        try:
            found.append(((f / n).stat().st_mtime, f / n))
        except OSError:
            pass
    return max(found)[1] if found else None


def last(s) -> float | None:
    p = newest(s)
    return p.stat().st_mtime if p else None


# ---------------------------------------------------------------- making one

def _check_db(path: Path):
    conn = sqlite3.connect(path)
    try:
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or \
                not conn.execute("SELECT 1 FROM sqlite_master WHERE name='items'").fetchone():
            raise BackupError("The database in it is damaged.")
    except sqlite3.DatabaseError:
        raise BackupError("The database in it is damaged.") from None
    finally:
        conn.close()


def contents(db_path: Path) -> dict:
    """What a database holds, for the restore dialog. Older ones may lack a table or column."""
    if not db_path.exists():
        return dict.fromkeys(("files", "studied", "notes", "deadlines", "exams", "activity"), 0)
    conn = sqlite3.connect(db_path)

    def n(sql):
        try:
            return conn.execute(sql).fetchone()[0] or 0
        except sqlite3.DatabaseError:
            return 0
    try:
        return {"files": n("SELECT COUNT(*) FROM items"),
                "studied": n("SELECT COUNT(*) FROM items WHERE studied IS NOT NULL"),
                "notes": n("SELECT SUM(m) FROM (SELECT MAX(count) m FROM annotations GROUP BY content_id)"),
                "deadlines": n("SELECT COUNT(*) FROM deadlines WHERE kind='deadline' AND hidden=0"),
                "exams": n("SELECT COUNT(*) FROM deadlines WHERE kind='exam' AND hidden=0"),
                "activity": n("SELECT COUNT(*) FROM activity")}
    finally:
        conn.close()


def _born(db_path: Path) -> float | None:
    """When this database saw its first file or did its first thing: tells a fresh install from yours."""
    conn = sqlite3.connect(db_path)
    try:
        found = [conn.execute(q).fetchone()[0] for q in ("SELECT MIN(first_seen) FROM items", "SELECT MIN(ts) FROM activity")]
        return min((t for t in found if t), default=None)
    finally:
        conn.close()


def _digest(db_path: Path, data: dict) -> dict:
    """A fingerprint of what's worth a backup: a check that found nothing doesn't change it."""
    h = hashlib.sha256()
    conn = sqlite3.connect(db_path)
    try:
        for t in TABLES:
            cols = [r[1] for r in conn.execute(f"PRAGMA table_info({t})") if r[1] != "last_seen"]
            if not cols:                # a database from before this table: opening it in the app adds it
                continue
            for row in conn.execute(f"SELECT {','.join(cols)} FROM {t} ORDER BY rowid"):
                h.update(repr(row).encode())
    finally:
        conn.close()

    def rest(d):
        return json.dumps({k: v for k, v in d.items() if k not in CHANGES_ANYWAY}, sort_keys=True).encode()
    h.update(rest(data["semesters"][data["active"]]))
    return {"semester": h.hexdigest(), "shared": hashlib.sha256(rest(data)).hexdigest()}


def _about(path: Path) -> dict | None:
    try:
        with zipfile.ZipFile(path) as z:
            about = json.loads(z.read("backup.json"))
        return about if isinstance(about, dict) else None
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        return None


def _zip(dest: Path, db_copy: Path, data: dict, reason: str, extra: dict):
    """Write next to it, check it, then replace: a crash never leaves a broken backup."""
    tmp = dest.with_name(dest.name + ".tmp")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(db_copy, FILES[0])
            z.writestr(FILES[1], json.dumps(data, indent=2, ensure_ascii=False))
            z.writestr("backup.json", json.dumps({"app": "CMS Sync", "format": FORMAT, "made": time.time(),
                                                  "reason": reason, **extra}, indent=2))
        with zipfile.ZipFile(tmp) as z:
            if z.testzip():
                raise BackupError("The backup couldn't be written correctly.")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


def _snapshot(s, to: Path) -> dict:
    """Copy the semester's database as it is now, and return the settings with only this semester in them."""
    src, out = sqlite3.connect(app_dir() / s.sem()["db"], timeout=20), sqlite3.connect(to)
    try:
        src.backup(out)                 # safe while the app is using it
    finally:
        src.close()
        out.close()
    _check_db(to)
    with s._lock:
        data = copy.deepcopy(s.data)
    me = s.sem_id or data["active"]
    data["semesters"], data["active"] = {me: data["semesters"][me]}, me
    return data


def _copy(src: Path, dest: Path):
    tmp = dest.with_name(dest.name + ".tmp")
    try:
        shutil.copyfile(src, tmp)
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


def _make(s, force: bool) -> dict:
    f = _ready_folder(s)
    current, previous, final = (f / n for n in _names(s))
    with tempfile.TemporaryDirectory(prefix="cmssync-") as t:
        new = Path(t) / FILES[0]
        data = _snapshot(s, new)
        digest = _digest(new, data)
        there = current if current.exists() else final if final.exists() and s.sem()["archived"] else None
        about = _about(there) if there else None
        if about:
            same = about.get("digest") or {}
            if same.get("semester") == digest["semester"] and (s.sem()["archived"] or same.get("shared") == digest["shared"]):
                return {"name": there.name, "made": False}
            if not force and there == current:
                try:
                    with zipfile.ZipFile(there) as z:
                        (Path(t) / "old.db").write_bytes(z.read(FILES[0]))
                    was, now = _born(Path(t) / "old.db"), _born(new)
                except (OSError, KeyError, sqlite3.Error, zipfile.BadZipFile):
                    was = now = None
                if was and (not now or now > was + 1):
                    raise Foreign(f"{there.name} there is from an earlier installation and knows more than this one. "
                                  "Restore it, or press Back up now to replace it.")
            if there == current:
                _copy(current, previous)        # a copy: there's a good current one at every moment
        _zip(current, new, data, "backup", {"semester": s.sem_name(), "digest": digest})
    return {"name": current.name, "made": True}


def _guarded(s, fn):
    me = s.sem_id or s.data["active"]
    with _lock:
        try:
            out = fn()
        except (OSError, sqlite3.Error) as e:
            errors[me] = f"Couldn't write the backup: {plain(e)}"
            raise BackupError(errors[me]) from e
        except BackupError as e:
            errors[me] = e.text
            raise
        errors.pop(me, None)
        return out


def make(s, force: bool = False) -> dict:
    """Bring this semester's backup up to date: {name, made: False if nothing changed since the last one}.
    force: also replace a zip from an earlier installation (it becomes "(previous)")."""
    return _guarded(s, lambda: _make(s, force))


def freeze(s) -> Path:
    """The semester is over: its zip, up to date, becomes the final one. Nothing writes to that name again.
    (Notes you add to an archived semester later go to the normal "<name> backup.zip" beside it.)"""
    def work():
        _make(s, False)
        f = folder(s)
        current, _, final = _names(s)
        dest, n = f / final, 2
        while dest.exists():                    # it was active again for a while
            dest, n = f / f"{Path(final).stem} ({n}).zip", n + 1
        os.replace(f / current, dest)
        return dest
    return _guarded(s, work)


def renamed(s, old: str):
    """The semester has a new name: so do its backups."""
    f = folder(s)
    if f and f.is_dir():
        for a, b in zip(_names(s, old), _names(s)):
            if (f / a).exists() and not (f / b).exists():
                try:
                    os.replace(f / a, f / b)
                except OSError:
                    pass


def daily(s) -> str:
    """Bring this semester's backup up to date, once a day at most. Returns a message when you should hear
    about a problem (once a day); never raises, so a full disk can't stop the automatic checks."""
    me, today = s.sem_id or s.data["active"], dt.date.today()
    if not s["backup_auto"] or s.setting_up() or time.time() - _looked.get(me, 0) < LOOK_EVERY:
        return ""
    _looked[me] = time.time()
    f = folder(s)
    if f is None or (not s["backup_folder"] and not f.parent.is_dir()):
        return ""           # no folder chosen, not made yet, or gone (the dashboard asks about that itself)
    try:
        t = last(s)
        if not t or dt.date.fromtimestamp(t) != today:
            make(s)
    except Exception as e:
        errors[me] = plain(e)
        if _told.get(me) != today.isoformat():
            _told[me] = today.isoformat()
            return errors[me]
    return ""


def daily_all(settings) -> str:
    """Every semester (an archived one only changes when you add notes or ticks to it)."""
    return next((m for m in [daily(settings.view(i)) for i in list(settings.data["semesters"])] if m), "")


def moved_folder(s) -> str:
    """Your chosen backup folder isn't there: a folder next to it that holds this semester's backup, or ""."""
    f = folder(s)
    if not s["backup_folder"] or f.is_dir() or not f.parent.is_dir():
        return ""
    return next((d.path for d in os.scandir(f.parent) if d.is_dir() and any(
        (Path(d.path) / n).is_file() for n in _names(s))), "")


def before_semesters():
    """The app's own files as they were before the first start with semesters. Works on the raw files."""
    home = app_dir()
    try:
        data = json.loads((home / FILES[1]).read_text(encoding="utf-8"))
        if data.get("semesters") or not (home / FILES[0]).exists():
            return
        dest = home / "safety backups"
        dest.mkdir(exist_ok=True)
        with zipfile.ZipFile(dest / "Before semesters.zip", "w", zipfile.ZIP_DEFLATED) as z:
            z.write(home / FILES[0], FILES[0])
            z.write(home / FILES[1], FILES[1])
            z.writestr("backup.json", json.dumps({"app": "CMS Sync", "format": 1, "made": time.time(), "reason": "before semesters"}))
    except (OSError, ValueError) as e:
        print(f"[backup] before semesters: {e}")


# ---------------------------------------------------------------- restoring one

def _unpack(path: str, to: Path) -> dict:
    """Check that it's one of our backups and unpack its two files. Returns what the zip says about itself."""
    try:
        with zipfile.ZipFile(path) as z:
            names = {i.filename: i for i in z.infolist()}
            if "backup.json" not in names or any(n not in names for n in FILES):
                raise BackupError("That zip isn't a CMS Sync backup.")
            if any(i.file_size > MAX_SIZE for i in names.values()):
                raise BackupError("That backup is too big to be real.")
            about = json.loads(z.read("backup.json"))
            if about.get("app") != "CMS Sync":
                raise BackupError("That zip isn't a CMS Sync backup.")
            if about.get("format", 0) > FORMAT:
                raise BackupError("That backup was made by a newer version of CMS Sync.")
            data = json.loads(z.read(FILES[1]))
            if not isinstance(data, dict) or not isinstance(data.get("courses", {}), dict):
                raise BackupError("The settings in it are damaged.")
            data = upgrade(data)               # one from before semesters becomes a semester
            data["semesters"][data["active"]]["cms"]
            for n in FILES:                     # by name, never extractall
                (to / n).write_bytes(z.read(n))
    except (OSError, ValueError, AttributeError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError) as e:
        raise BackupError("That backup can't be read. It's damaged, or not a CMS Sync backup.") from e
    _check_db(to / FILES[0])
    return {**about, "settings": data}


def _target(s, theirs: dict) -> tuple[str, bool]:
    """Which semester here a backup belongs to ("" for one the app doesn't have), and whether the shared
    settings and rules come back too: only for the active semester, or on a fresh install."""
    data = s.data
    rec = data["semesters"][data["active"]]
    if len(data["semesters"]) == 1 and not rec.get("courses"):
        return data["active"], True
    for i, r in data["semesters"].items():
        if (r["cms"] and r["cms"] == theirs["cms"]) or (not theirs["cms"] and r["name"] and r["name"] == theirs.get("name")):
            return i, i == data["active"]
    return "", False


def inspect(path: str, s) -> dict:
    """What's inside a backup, next to what you have now. Changes nothing."""
    with tempfile.TemporaryDirectory(prefix="cmssync-") as t:
        about = _unpack(path, Path(t))
        d = about["settings"]
        rec = d["semesters"][d["active"]]
        mine, shared = _target(s, rec)
        return {"path": path, "made": about.get("made"), "reason": about.get("reason", ""),
                "semester": rec["name"] or about.get("semester") or "Semester", "known": bool(mine), "shared": shared,
                "courses": [c.get("name") or c.get("code") or "" for c in (rec.get("courses") or {}).values()],
                "root_folder": rec.get("root_folder", ""), "backup": contents(Path(t) / FILES[0]),
                "now": contents(app_dir() / s.data["semesters"][mine]["db"] if mine else Path(t) / "none")}


def _safety(s) -> Path:
    """What you have now, in one file that is overwritten each time. With no backup folder in reach (a new
    laptop, an unplugged drive) it goes next to the app's settings."""
    with tempfile.TemporaryDirectory(prefix="cmssync-") as t:
        try:
            data = _snapshot(s, Path(t) / FILES[0])
            try:
                f = _ready_folder(s)
            except (BackupError, OSError):
                f = app_dir() / "safety backups"
                f.mkdir(exist_ok=True)
            _zip(f / SAFETY, Path(t) / FILES[0], data, "before a restore", {"semester": s.sem_name()})
            return f / SAFETY
        except (OSError, sqlite3.Error) as e:
            raise BackupError(f"Couldn't write the safety backup: {plain(e)}") from e


def set_aside(s) -> Path:
    """A backup next to the app's settings, for a semester whose own folder isn't there any more."""
    with tempfile.TemporaryDirectory(prefix="cmssync-") as t:
        try:
            data = _snapshot(s, Path(t) / FILES[0])
            f = app_dir() / "safety backups"
            f.mkdir(exist_ok=True)
            dest = f / _names(s)[0]
            _zip(dest, Path(t) / FILES[0], data, "backup", {"semester": s.sem_name()})
            return dest
        except (OSError, sqlite3.Error) as e:
            raise BackupError(f"Couldn't write the backup: {plain(e)}") from e


def _pending() -> Path:
    return app_dir() / "restore"


def stage(path: str, s) -> Path:
    """Check the zip, back up what you have now, and put the zip's contents ready for the restart.
    Only the semester in the zip is replaced; the others stay as they are."""
    p = _pending()
    shutil.rmtree(p, ignore_errors=True)
    p.mkdir()
    try:
        about = _unpack(path, p)
        theirs = about["settings"]
        rec = theirs["semesters"][theirs["active"]]
        with s._lock:
            data = copy.deepcopy(s.data)
        mine, shared = _target(s, rec)
        safety = _safety(s.view(mine or data["active"]))
        if shared:                                              # keep backing up where you do now
            keep = {k: data[k] for k in ("semesters", "active", "backup_folder", "found_semester", "seasons") if k in data}
            data = {**data, **{k: v for k, v in theirs.items() if k not in SEMESTER_KEYS}, **keep}
        if mine:
            old = data["semesters"][mine]
            fresh = not old.get("courses")
            rec = {**rec, "db": old["db"], "archived": rec["archived"] if fresh else old["archived"]}
        else:
            mine = str(max(map(int, data["semesters"])) + 1)
            n = int(mine)
            while (app_dir() / f"cmssync-{n}.db").exists():
                n += 1
            rec = {**rec, "db": f"cmssync-{n}.db", "archived": True}
        rec.pop("folder_seen", None)
        data["semesters"][mine] = rec
        data["setup"] = "done"                                  # a new laptop: the backup is the setup
        (p / FILES[1]).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        made = dt.datetime.fromtimestamp(about.get("made") or 0)
        conn = sqlite3.connect(p / FILES[0])
        try:
            conn.execute("INSERT INTO activity (ts,action,content_id,path,old_path,detail,run_id) VALUES (?,?,'','','',?,'')",
                         (time.time(), "restored", f"Everything is as it was on {made:%d %b %Y, %H:%M}. "
                                                   f"What you had before is in {safety}"))
            conn.commit()
        finally:
            conn.close()
        (p / "ready").write_text(json.dumps({"at": time.time(), "db": rec["db"]}))      # last: now it may be used
    except BaseException:
        shutil.rmtree(p, ignore_errors=True)
        raise
    return safety


def cancel():
    shutil.rmtree(_pending(), ignore_errors=True)


def apply_pending(wait: float = 10) -> bool:
    """Swap in a staged restore. Only while no copy of the app runs, before the database is opened."""
    p, home = _pending(), app_dir()
    if not p.exists():
        return False
    started = p / "started"             # an earlier try was cut off half way: finish it, however old
    try:
        ready = json.loads((p / "ready").read_text())
        fresh, db = time.time() - ready["at"] < FRESH, Path(ready["db"]).name
    except (OSError, ValueError, KeyError, TypeError):
        cancel()                        # never got as far as being ready
        return False
    if not started.exists() and not fresh:
        cancel()
        return False
    until = time.time() + wait
    while True:
        try:
            for n, dest in zip(FILES, (db, FILES[1])):
                tmp = home / (dest + ".restoring")
                shutil.copyfile(p / n, tmp)
                if n == FILES[0]:       # leftovers of the old database must not be read into this one
                    for end in ("-journal", "-wal", "-shm"):
                        (home / (dest + end)).unlink(missing_ok=True)
                os.replace(tmp, home / dest)
                started.touch()
            break
        except OSError as e:
            if time.time() > until:
                print(f"[backup] couldn't restore: {e}")
                if not started.exists():        # nothing was changed: go on with what you have
                    cancel()
                return False
            time.sleep(0.5)
    cancel()
    return True
