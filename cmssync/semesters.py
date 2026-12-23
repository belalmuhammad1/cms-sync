# SPDX-License-Identifier: GPL-3.0-or-later
"""Semesters: one is active, the older ones are an archive you can still open.

From the student's point of view: every semester has its own folder, courses, files, deadlines, notes and
activity. When the CMS starts listing courses of a new semester, the app asks which number it is and starts
it empty; the one before becomes an archive. Rules and settings are shared by all.

Also here: a main folder you renamed or moved. The app never makes it again; it finds the new place by the
files' fingerprints and updates every path it remembers. Nothing on disk is changed by that.
"""
from __future__ import annotations

import copy
import os
import threading
import time
from pathlib import Path

from . import backup, office, search
from .errors import Said
from .store import DB, Settings, app_dir
from .sync import BUNDLE_DIR, INBOX_DIR, OLD_DIR, Syncer, sha256_file
from .rules import safe_name

SNOOZE = 7 * 86400          # "Not now": the banner comes back after a week (Settings always offers it)
SAMPLE = 40                 # files compared when looking for a renamed folder by itself


class SemesterError(Said):
    pass


class Semesters:
    """Every semester's settings view, database and Syncer, opened when first needed."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._open: dict[str, tuple[Settings, DB, Syncer]] = {}
        self._lock = threading.Lock()

    @property
    def active(self) -> str:
        return self.settings.data["active"]

    def get(self, sem_id: str = "") -> tuple[Settings, DB, Syncer]:
        sem_id = sem_id if sem_id in self.settings.data["semesters"] else self.active
        with self._lock:
            if sem_id not in self._open:
                s = self.settings.view(sem_id)
                db = DB(app_dir() / s.sem()["db"])
                share = next(iter(self._open.values()))[2] if self._open else None
                self._open[sem_id] = (s, db, Syncer(s, db, share=share))
            return self._open[sem_id]

    # ------------------------------------------------------------ for the dashboard

    def listed(self) -> list[dict]:
        """All of them, newest first."""
        out = []
        for i, r in self.settings.data["semesters"].items():
            _, db, _ = self.get(i)
            out.append({"id": i, "number": r["number"], "name": self.settings.view(i).sem_name(), "cms": r["cms"],
                        "folder": r.get("root_folder", ""), "archived": r["archived"], "active": i == self.active,
                        "on_cms": bool(r["cms"]) and r["cms"] in self.settings["seasons"],
                        "files": db.one("SELECT COUNT(*) n FROM items WHERE local_path IS NOT NULL")["n"]})
        return sorted(out, key=lambda x: (x["active"], x["number"] or 0, int(x["id"])), reverse=True)

    def found(self) -> dict | None:
        """The new semester on the CMS, with what the dialog is filled in with."""
        f = self.settings["found_semester"]
        if not f:
            return None
        last = max((r["number"] or 0 for r in self.settings.data["semesters"].values()), default=0)
        root = self.settings["root_folder"]
        n = last + 1 if last else None
        return {**f, "hidden": time.time() - f.get("snoozed", 0) < SNOOZE, "number": n,
                "name": f"Semester {n}" if n else "",
                "folder": str(Path(root).parent / f"Semester {n}") if root and n else ""}

    # ------------------------------------------------------------ checks shared by the actions

    def _idle(self):
        if self.get()[2].progress["running"]:
            raise SemesterError("A check or download is running. Try again when it's done.")

    def _number(self, n) -> int:
        if type(n) is not int or not 1 <= n <= 20:
            raise SemesterError("Which semester number is it? Type 1, 2, 3…")
        return n

    def _name(self, text, but: str = "") -> str:
        name = safe_name(str(text or "").strip())[:60].strip()
        if not name:
            raise SemesterError("Give the semester a name.")
        if any(self.settings.view(i).sem_name().lower() == name.lower() for i in self.settings.data["semesters"] if i != but):
            raise SemesterError(f"There is already a semester called {name}.")
        return name

    def _folder(self, text, but: str = "") -> str:
        f = str(text or "").strip().strip('"')
        if not os.path.isabs(f):
            raise SemesterError("Type the whole path, like D:\\Uni\\Semester 6, or use Browse.")
        f = os.path.normpath(f)
        n = os.path.normcase(f)
        for i, r in self.settings.data["semesters"].items():
            other = os.path.normcase(r.get("root_folder") or "")
            if i != but and other and (n == other or n.startswith(other + os.sep) or other.startswith(n.rstrip(os.sep) + os.sep)):
                raise SemesterError(f"{self.settings.view(i).sem_name()} already uses that folder (or one inside it).")
        return f

    # ------------------------------------------------------------ start, archive, change

    def start(self, number, name, folder) -> str:
        """The new semester on the CMS becomes the active one; the one before is archived."""
        self._idle()
        f = self.settings["found_semester"]
        if not f:
            raise SemesterError("There's no new semester on the CMS.")
        number, name, folder = self._number(number), self._name(name), self._folder(folder)
        old = self.active
        self._freeze(old)
        data = self.settings.data
        new = str(max(map(int, data["semesters"])) + 1)
        file = f"cmssync-{new}.db"
        while (app_dir() / file).exists():              # left by a semester you deleted: never reuse it
            file = f"cmssync-{int(file[8:-3]) + 1}.db"
        data["semesters"][old]["archived"] = True
        data["semesters"][new] = {"cms": f["cms"], "number": number, "name": name, "db": file, "archived": False,
                                  "root_folder": folder, "courses": {}, "started": time.time(),
                                  "layout": copy.deepcopy(data["semesters"][old].get("layout") or {})}
        data["active"], data["found_semester"] = new, None
        self.settings.save()                            # one write: it's either all done or not at all
        return new

    def later(self):
        f = self.settings["found_semester"]
        if f:
            self.settings["found_semester"] = {**f, "snoozed": time.time()}

    def look(self):
        """Ask the CMS for the course list only (Settings button)."""
        self._idle()
        _, _, syncer = self.get()
        syncer.notice_semesters(syncer.client_factory().courses())

    def _freeze(self, sem_id: str):
        s, _, syncer = self.get(sem_id)
        if s.sem()["archived"] or not s["root_folder"]:
            return
        if not os.path.isdir(s["root_folder"]) and not syncer.folder_gone() and not s["backup_folder"]:
            return                                      # nothing was ever downloaded: no folder to put it in
        try:
            backup.freeze(s)
        except backup.BackupError as e:
            raise SemesterError(f"{s.sem_name()} needs its final backup first, and that failed. {e.text}") from e

    def archive(self, sem_id: str, on: bool):
        """Archive one, or make an archived one the active semester again."""
        self._idle()
        data = self.settings.data
        if sem_id not in data["semesters"]:
            raise SemesterError("Unknown semester.")
        if on:
            self._freeze(sem_id)
            data["semesters"][sem_id]["archived"] = True
        else:
            if sem_id != self.active:
                self._freeze(self.active)
                data["semesters"][self.active]["archived"] = True
            data["semesters"][sem_id]["archived"] = False
            data["active"] = sem_id
        self.settings.save()

    def change(self, sem_id: str, number, name):
        data = self.settings.data["semesters"]
        if sem_id not in data:
            raise SemesterError("Unknown semester.")
        number, name = self._number(number), self._name(name, sem_id)
        s = self.settings.view(sem_id)
        old = s.sem_name()
        data[sem_id].update(number=number, name=name)
        self.settings.save()
        backup.renamed(s, old)

    def delete(self, sem_id: str):
        """Forget a semester. Its files stay where they are, and so does its backup."""
        self._idle()
        if sem_id not in self.settings.data["semesters"]:
            raise SemesterError("Unknown semester.")
        if sem_id == self.active:
            raise SemesterError("That's the active semester. Start or activate another one first.")
        s, db, _ = self.get(sem_id)
        try:
            backup.make(s, force=True)
        except backup.BackupError:
            try:
                backup.set_aside(s)
            except backup.BackupError as e:
                raise SemesterError(f"It needs a backup first, and that failed. {e.text}") from e
        del self.settings.data["semesters"][sem_id]
        self.settings.save()
        self._open.pop(sem_id, None)
        search.remove(sem_id)


# ---------------------------------------------------------------- a folder you renamed or moved

def _known(db: DB, old: str, new: str) -> list[tuple[str, int | None, str | None]]:
    """(place inside the main folder, size, fingerprint) of every CMS file that was in it."""
    out = {}
    for r in db.q("""SELECT i.local_path p, COALESCE(l.size, i.size) size, COALESCE(l.sha256, i.sha256) sha
                     FROM items i LEFT JOIN local_files l ON l.path=i.local_path WHERE i.local_path IS NOT NULL AND i.status<>'missing'"""):
        for root in (old, new):
            if os.path.normcase(r["p"]).startswith(os.path.normcase(root).rstrip(os.sep) + os.sep):
                out[os.path.relpath(r["p"], root)] = (r["size"], r["sha"])
                break
    return [(rel, size, sha) for rel, (size, sha) in out.items()]


def _same(path: str, size, sha) -> bool:
    try:
        if not os.path.isfile(path) or (size and os.path.getsize(path) != size):
            return False
        return sha256_file(path) == sha if sha else True
    except OSError:
        return False


def _subfolders(folder: str) -> list[str]:
    try:
        return [d.path for d in os.scandir(folder) if d.is_dir() and not d.name.startswith((".", "$"))]
    except OSError:
        return []


def _fits(known: list, folder: str) -> int:
    """How many of these files are in exactly the same place inside `folder`."""
    if not any(os.path.exists(os.path.join(folder, k[0])) for k in known):
        return 0
    return sum(_same(os.path.join(folder, k[0]), k[1], k[2]) for k in known)


def _sample(known: list) -> list:
    return known[::max(1, len(known) // SAMPLE)][:SAMPLE]


def count_files(syncer: Syncer, new: str) -> tuple[int, int, str]:
    """How many of the files the app knows are in `new` (also when you moved some around inside it), how many
    it knows, and the folder you probably mean if this is only one around it (D:\\ instead of D:\\Sem 5)."""
    known = _known(syncer.db, syncer.settings["root_folder"], new)
    lost = [k for k in known if not _same(os.path.join(new, k[0]), k[1], k[2])]
    if len(lost) * 2 >= len(known) > 0:
        some = _sample(known)
        for p in _subfolders(new):
            if _fits(some, p) * 2 > len(some):
                return len(known) - len(lost), len(known), p
        if os.path.dirname(new) == new:             # a whole drive: don't go through all of it
            return len(known) - len(lost), len(known), ""
    if lost:
        by_size: dict[int, list[str]] = {}
        for d, dirs, files in os.walk(new):
            dirs[:] = [x for x in dirs if x not in (OLD_DIR, INBOX_DIR, BUNDLE_DIR, backup.DIR) and not x.startswith(".")]
            for f in files:
                try:
                    by_size.setdefault(os.path.getsize(os.path.join(d, f)), []).append(os.path.join(d, f))
                except OSError:
                    pass
        still, roots = [], {}
        for k in lost:
            hits = [p for p in by_size.get(k[1], []) if _same(p, k[1], k[2])] if k[2] else []
            if not hits:
                still.append(k)
            for p in hits[:1]:
                if os.path.normcase(p).endswith(os.sep + os.path.normcase(k[0])):
                    root = p[:-len(k[0]) - 1]
                    roots[root] = roots.get(root, 0) + 1
        better = max(roots, key=roots.get, default="")
        if better and roots[better] * 2 > len(known):       # nearly all of them one or more folders deeper
            return len(known) - len(lost), len(known), better
        lost = still
    return len(known) - len(lost), len(known), ""


def suggest(syncer: Syncer) -> str:
    """A folder next to the old one that holds most of its files: that's where it went. "" if none does."""
    old = syncer.settings["root_folder"]
    if not old or not syncer.folder_gone() or not os.path.isdir(os.path.dirname(old)):
        return ""
    known = _sample(_known(syncer.db, old, old))
    taken = {os.path.normcase(r.get("root_folder") or "") for r in syncer.settings.data["semesters"].values()}
    best = (len(known) // 2, "")                    # more than half
    for p in _subfolders(os.path.dirname(old)):
        if os.path.normcase(p) not in taken:
            best = max(best, (_fits(known, p), p))
    return best[1]


def _moved_path(p: str | None, old: str, new: str) -> str | None:
    if not p or not os.path.normcase(p).startswith(os.path.normcase(old).rstrip(os.sep) + os.sep):
        return p
    return os.path.join(new, p[len(old.rstrip(os.sep)) + 1:])


def relink(syncer: Syncer, new: str, undo_of: int | None = None) -> dict:
    """The main folder is called something else now: update every path the app remembers, all or nothing."""
    s, db, old = syncer.settings, syncer.db, syncer.settings["root_folder"]
    new = os.path.normpath(new)
    if undo_of is None:
        found, total, better = count_files(syncer, new)
        if better:
            raise SemesterError(f"Your files are in {better}, not directly in {new}.")
        if total and found * 2 <= total:
            raise SemesterError(f"Only {found} of {total} files are in {new}, so it doesn't look like the same folder.")
    if not syncer.lock.acquire(blocking=False):
        raise SemesterError("A check or download is running. Try again when it's done.")
    try:
        previews = []
        with db._lock:
            try:
                x = db.conn.execute
                for r in x("SELECT content_id, local_path FROM items WHERE local_path IS NOT NULL").fetchall():
                    p = _moved_path(r["local_path"], old, new)
                    if p != r["local_path"]:
                        x("UPDATE items SET local_path=? WHERE content_id=?", (p, r["content_id"]))
                        previews.append((Path(r["local_path"]), Path(p)))
                for r in x("SELECT id, path, old_path FROM activity WHERE action NOT IN ('relinked','new_folder')").fetchall():
                    x("UPDATE activity SET path=?, old_path=? WHERE id=?",
                      (_moved_path(r["path"], old, new), _moved_path(r["old_path"], old, new), r["id"]))
                for table, case in (("local_files", str), ("exports", os.path.normcase)):
                    for r in x(f"SELECT path FROM {table}").fetchall():
                        p = case(_moved_path(r["path"], old, new))
                        if p != r["path"]:
                            x(f"UPDATE OR REPLACE {table} SET path=? WHERE path=?", (p, r["path"]))
                if undo_of is None:
                    x("INSERT INTO activity (ts,action,content_id,path,old_path,detail,run_id) VALUES (?,'relinked','',?,?,?,'')",
                      (time.time(), new, old, f"Found {found} of {total} files"))
                else:
                    x("UPDATE activity SET undone=1 WHERE id=?", (undo_of,))
                db.conn.commit()
            except BaseException:
                db.conn.rollback()
                raise
        chosen = _moved_path(s["backup_folder"], old, new)
        if chosen != s["backup_folder"]:
            s["backup_folder"] = chosen
        s["root_folder"] = new
        s.sem()["folder_seen"] = True                   # also after Undo: a folder that isn't there stays "gone"
        s.save()
        for was, now in previews:                       # PDFs made from PowerPoint and Word files
            office.moved(was, now)
    finally:
        syncer.lock.release()
    if not syncer.folder_gone():
        syncer.rescan()                                 # files you also moved around inside it
    return {"ok": True} if undo_of else {"ok": True, "found": found, "total": total}


def undo_relink(syncer: Syncer, activity: dict) -> dict:
    if activity["undone"]:
        return {"error": "Nothing to undo"}
    if os.path.normcase(syncer.settings["root_folder"]) != os.path.normcase(activity["path"]):
        return {"error": "The folder was changed again since. Undo that first."}
    try:
        return relink(syncer, activity["old_path"], undo_of=activity["id"])
    except SemesterError as e:
        return {"error": e.text}


def use_new_folder(syncer: Syncer, new: str):
    """Start over in another folder: the files count as not downloaded yet. Notes and ticks stay, the old
    folder isn't touched, and the new one is made by the first download."""
    s, db = syncer.settings, syncer.db
    if not syncer.lock.acquire(blocking=False):
        raise SemesterError("A check or download is running. Try again when it's done.")
    try:
        old = s["root_folder"]
        with db._lock:
            try:
                x = db.conn.execute
                x("UPDATE items SET status='pending_new' WHERE local_path IS NOT NULL AND status<>'ignored'")
                x("UPDATE items SET local_path=NULL, sha256=NULL, size=NULL, change=NULL, recheck=NULL, error=NULL WHERE local_path IS NOT NULL")
                x("DELETE FROM local_files")
                x("INSERT INTO activity (ts,action,content_id,path,old_path,detail,run_id) VALUES (?,'new_folder','',?,?,'','')",
                  (time.time(), new, old))
                db.conn.commit()
            except BaseException:
                db.conn.rollback()
                raise
        s["root_folder"] = new
    finally:
        syncer.lock.release()
    syncer.assign_folders(None)
    if os.path.isdir(new):
        syncer.rescan()
    syncer.replan_all()
