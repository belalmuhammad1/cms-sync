# SPDX-License-Identifier: GPL-3.0-or-later
"""The engine: compares the CMS with your folder, downloads, sorts, and can undo.

From the student's point of view:
  * "Check now" reads every course on the CMS and labels each file as
    New / Have it / Updated / Needs review / Ignored.
  * New files are downloaded and named by your rules (if auto is on for that course).
  * When a file you have is re-uploaded with different content, your old copy is
    moved to "_Old versions" and the new one takes its place.
  * Every change is written to the Activity list, and each one can be undone.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from pathlib import Path

from . import backup, deadlines, found
from . import folders as F
from . import layout as L
from . import rules as R
from .cms import CMSClient, Course, Item, LoginError, parse_items, parse_course_name
from .errors import Refused, plain
from .store import DB, Settings, load_password, season_of

OLD_DIR = "_Old versions"
INBOX_DIR = "_Inbox"
BUNDLE_DIR = "_Bundles"      # exam bundles, in each course folder (bundle.py)
SKIP_DIRS = {OLD_DIR, INBOX_DIR, BUNDLE_DIR, backup.DIR, ".git", "__pycache__"}
SKIP_EXT = {".zip", ".rar", ".7z", ".tmp", ".crdownload", ".part"}


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _trash(path: str):
    """Send a file to the Recycle Bin if possible (so Undo is never destructive)."""
    try:
        from send2trash import send2trash
        send2trash(path)
    except Exception:
        try:
            os.remove(path)
        except OSError:
            pass


def _unique(path: Path) -> Path:
    if not path.exists():
        return path
    i = 2
    while True:
        p = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not p.exists():
            return p
        i += 1


class Stopped(Refused):
    """A check that can't go on, with a message for the student."""


class FolderGone(Stopped):
    """The main folder was there and isn't now: renamed, moved, or its drive isn't connected."""


class Syncer:
    def __init__(self, settings: Settings, db: DB, client_factory=None, share: "Syncer | None" = None):
        """share: another semester's Syncer. They never work at the same time, and show one progress bar."""
        self.settings = settings
        self.db = db
        self.client_factory = client_factory or self._default_client
        self.lock = share.lock if share else threading.Lock()
        self._events = share._events if share else {"finished": None}
        self.cancel = share.cancel if share else threading.Event()      # "Cancel" on a bulk download
        self._pages: dict[str, str] = {}      # course pages fetched while picking folders
        self.progress = share.progress if share else {"running": False, "step": "", "done": 0, "total": 0,
                                                      "error": "", "summary": None, "found": []}

    # ------------------------------------------------------------ helpers

    @property
    def on_finished(self):
        """The desktop app sets this: it puts the red dot on the tray icon."""
        return self._events["finished"]

    @on_finished.setter
    def on_finished(self, fn):
        self._events["finished"] = fn

    def _default_client(self) -> CMSClient:
        user = self.settings["username"]
        pw = load_password(user) if user else None
        if not user or not pw:
            raise LoginError("Log in first (Settings).")
        return CMSClient(user, pw, base=self.settings["base_url"])

    @property
    def root(self) -> Path:
        r = self.settings["root_folder"]
        if not r:
            raise Refused("Choose your main folder first (Settings).")
        if self.folder_gone():      # everything that writes files asks here first: it's never made again
            raise FolderGone(f"{r} wasn't found. Did you rename or move it?")
        return Path(r)

    def folder_gone(self) -> bool:
        """Was the main folder there before, and is it gone now? (A new semester's folder doesn't exist
        yet: that's fine, the first download makes it.)"""
        r, sem = self.settings["root_folder"], self.settings.sem()
        if not r:
            return False
        if os.path.isdir(r):
            if not sem.get("folder_seen"):
                sem["folder_seen"] = True
                self.settings.save()
            return False
        return bool(sem.get("folder_seen") or self.db.one("SELECT 1 FROM items WHERE local_path IS NOT NULL"))

    def course_cfg(self, key: str) -> dict:
        return self.settings["courses"].get(key, {})

    def course_label(self, key: str) -> str:
        cfg = self.course_cfg(key)
        return R.safe_name(cfg.get("folder") or cfg.get("code") or key)

    def course_dir(self, key: str) -> Path:
        return self.root / self.course_label(key)

    def plan_for(self, row: dict) -> R.Plan:
        """Name and folder for one file. Planned together with the rest of its course,
        so two CMS files never get the same name."""
        rows = {r["content_id"]: r for r in self.db.q("SELECT * FROM items WHERE course_key=?",
                                                        (row["course_key"],))}
        rows[row["content_id"]] = row
        return self.plan_course(row["course_key"], list(rows.values()))[row["content_id"]]

    def plans_all(self, user_rules: dict | None = None, lay: dict | None = None) -> dict[str, R.Plan]:
        by_course: dict[str, list] = {}
        for r in self.db.q("SELECT * FROM items"):
            by_course.setdefault(r["course_key"], []).append(r)
        out = {}
        for key, rows in by_course.items():
            out.update(self.plan_course(key, rows, user_rules, lay))
        return out

    def plan_course(self, key: str, rows: list[dict], user_rules: dict | None = None,
                    lay: dict | None = None) -> dict[str, R.Plan]:
        """lay: a folder layout to try; normally the semester's own."""
        lay = lay or L.current(self.settings)
        code = self.course_cfg(key).get("code", "")
        rules = self.settings["rules"] if user_rules is None else user_rules
        seq = R.sequence_numbers(rows, code, rules)
        plans: dict[str, R.Plan] = {}
        for r in rows:
            cid = r["content_id"]
            if r.get("override_name"):
                plans[cid] = R.Plan("ok", "override", r["override_name"], r.get("override_folder") or "",
                                    "Your manual rename")
            else:
                plans[cid] = R.plan({**r, "_seq": seq.get(cid, {})}, code, rules)
        if L.classic(lay):
            self._apply_learned_folders(key, rows, plans)
        else:
            for r in rows:
                self.layout_folder(r, plans[r["content_id"]], lay)
        self._review_clashes(rows, plans)
        self._separate_same_names(rows, plans)
        return plans

    def layout_folder(self, row: dict, plan: R.Plan, lay: dict | None = None):
        """In a layout with type or week folders, those replace the naming rules' own subfolders.
        A folder you gave one file (Rename) or a custom rule stays your choice."""
        lay = lay or L.current(self.settings)
        if not L.classic(lay) and plan.status == "ok" and not (plan.type in ("override", "custom") and plan.folder):
            plan.folder = L.auto_folder(lay, self.course_label(row.get("course_key", "")), R.kind_of(row), R.week_number(row.get("week", "")))

    def _apply_learned_folders(self, key: str, rows: list[dict], plans: dict[str, R.Plan]):
        """New files go where you already keep that kind of file: if your Assignment 1 and 2 are in
        'Assignments', Assignment 3 goes there too; Milestone 0-2 in 'Project/Milestone N' -> Milestone 3 too."""
        try:
            cdir = os.path.normcase(str(self.course_dir(key)))
        except RuntimeError:
            return
        base = str(self.course_dir(key))
        seen: dict[str, dict[str, int]] = {}
        spelling: dict[str, str] = {}               # lower-case template -> how you spelled it
        for r in rows:
            pl = plans[r["content_id"]]
            lp = r.get("local_path")
            if r.get("status") != "have" or not lp or pl.type not in R.TYPES:
                continue
            if not os.path.normcase(lp).startswith(cdir + os.sep):
                continue
            rel = os.path.relpath(os.path.dirname(lp), base)
            rel = "" if rel == "." else rel.replace("\\", "/")
            if pl.n and rel:
                rel = re.sub(rf"(?<![\d.]){re.escape(pl.n)}(?![\d.])", "{n}", rel)
            spelling.setdefault(rel.lower(), rel)
            seen.setdefault(pl.type, {}).setdefault(rel.lower(), 0)
            seen[pl.type][rel.lower()] += 1
        for r in rows:
            pl = plans[r["content_id"]]
            counts = seen.get(pl.type)
            if r.get("status") == "have" or pl.status != "ok" or not counts                     or not pl.reason.startswith("Default rule"):
                continue                    # files you already have stay where they are
            tpl, k = max(counts.items(), key=lambda kv: kv[1])
            if k < 2 or k * 2 <= sum(counts.values()):
                continue                    # no clear habit yet: keep the rule's folder
            tpl = spelling[tpl]
            if "{n}" in tpl and not pl.n:
                continue
            folder = tpl.replace("{n}", pl.n)
            if folder.lower() != (pl.folder or "").lower():
                pl.folder = folder
                pl.reason += f" · folder like your other {pl.type} files"

    def _review_clashes(self, rows: list[dict], plans: dict[str, R.Plan]):
        """A file named only by its CMS category isn't put next to another file with that name (one from
        the CMS, or one already in the folder): it needs review. Files you already have are left alone."""
        def key(r):
            pl = plans[r["content_id"]]
            return pl.folder.lower(), pl.name.lower(), (r.get("ext") or "").lower()

        count: dict[tuple, int] = {}
        for r in rows:
            if plans[r["content_id"]].status == "ok":
                count[key(r)] = count.get(key(r), 0) + 1
        clashes = []
        for r in rows:
            pl, st = plans[r["content_id"]], r.get("status")
            if pl.status != "ok" or not pl.reason.startswith(R.CATEGORY_REASON):
                continue
            if not (st in (None, "pending_new", "review") or (st == "error" and not r.get("local_path"))):
                continue
            if count[key(r)] > 1 or self._on_disk(r, pl):
                clashes.append(pl)
        for pl in clashes:
            pl.status, pl.folder = "review", ""
            pl.reason = "Another file already has this name: needs review"

    def _on_disk(self, row: dict, plan: R.Plan) -> bool:
        try:
            return self.target_path(row, plan).exists()
        except RuntimeError:            # no main folder chosen yet
            return False

    @staticmethod
    def _separate_same_names(rows: list[dict], plans: dict[str, R.Plan]):
        """Two CMS files planned to the same name ('Lecture 14: Part 1' / 'Part 2' -> 'Lecture 14'):
        the one whose title is exactly that name keeps it, the others keep their full CMS title."""
        groups: dict[tuple, list[dict]] = {}
        for r in rows:
            pl = plans[r["content_id"]]
            if pl.status == "ignore":
                continue
            groups.setdefault((pl.status == "review", pl.folder.lower(), pl.name.lower(),
                               (r.get("ext") or "").lower()), []).append(r)
        taken = {k[1:] for k in groups}
        for (_rev, folder, name, ext), members in groups.items():
            if len(members) < 2:
                continue
            keeper = [m for m in members if R.safe_name(R.clean_title(m.get("title", ""))).lower() == name]
            keep_id = keeper[0]["content_id"] if len(keeper) == 1 else None
            for m in members:
                if m["content_id"] == keep_id:
                    continue
                pl = plans[m["content_id"]]
                new = R.safe_name(R.clean_title(m.get("title", "")))
                i = 2
                cand = new
                while (folder, cand.lower(), ext) in taken:
                    cand = f"{new} ({i})"; i += 1
                taken.add((folder, cand.lower(), ext))
                pl.name = cand
                pl.reason += " · full title, another file has the same name"

    def rel_target(self, row: dict, plan: R.Plan) -> str:
        """Where a file goes, inside the main folder."""
        label, name, lay = self.course_label(row["course_key"]), plan.name, L.current(self.settings)
        if plan.status == "review":
            base = os.path.join(INBOX_DIR, label)
        else:
            base = L.rel_dir(lay, label, R.kind_of(row), R.week_number(row.get("week", "")), plan.folder)
            name = L.file_name(lay, label, name)
        return os.path.join(base, f"{name}{row.get('ext', '')}")

    def target_path(self, row: dict, plan: R.Plan) -> Path:
        return self.root / self.rel_target(row, plan)

    # ------------------------------------------------------------ local scan

    def _skip(self, parent, name: str) -> bool:
        """Folders that are never course folders: the app's own, hidden ones, and a chosen backup folder."""
        if name in SKIP_DIRS or name.startswith("."):
            return True
        chosen = self.settings["backup_folder"]
        return bool(chosen) and os.path.normcase(os.path.join(parent, name)) == os.path.normcase(chosen)

    def scan_local(self) -> int:
        """Fingerprint every file already in the main folder."""
        root = self.root
        if not root.exists():           # a new semester: made when its first file downloads
            return 0
        known = {r["path"]: r for r in self.db.q("SELECT * FROM local_files")}
        exports = {r["path"]: r["sha256"] for r in self.db.q("SELECT path, sha256 FROM exports")}
        found = set()
        n = 0
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not self._skip(dirpath, d)]
            for fn in filenames:
                p = os.path.join(dirpath, fn)
                if Path(fn).suffix.lower() in SKIP_EXT or fn.startswith("~$"):
                    continue
                if self._is_export(p, exports):         # your annotated copy, not a course file
                    continue
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                found.add(p)
                k = known.get(p)
                if k and k["size"] == st.st_size and abs(k["mtime"] - st.st_mtime) < 1:
                    continue
                try:
                    sha = sha256_file(p)
                except OSError:
                    continue
                if sha in exports.values():             # an annotated copy you moved or renamed
                    found.discard(p)
                    self.db.x("INSERT OR REPLACE INTO exports (path,sha256,made) VALUES (?,?,?)",
                              (os.path.normcase(p), sha, st.st_mtime))
                    continue
                self.db.x("INSERT OR REPLACE INTO local_files (path,size,mtime,sha256) VALUES (?,?,?,?)",
                          (p, st.st_size, st.st_mtime, sha))
                n += 1
        for p in set(known) - found:
            self.db.x("DELETE FROM local_files WHERE path=?", (p,))
        return n

    def _is_export(self, path: str, exports=None) -> bool:
        """An annotated copy made by the app. A course file that later got the same name still counts."""
        key = os.path.normcase(path)
        if exports is None:
            exports = {r["path"] for r in self.db.q("SELECT path FROM exports WHERE path=?", (key,))}
        return key in exports and not self.db.one("SELECT 1 FROM items WHERE local_path=?", (path,))

    # ------------------------------------------------------------ files you moved

    def relocate_moved(self) -> int:
        """A file the app knows isn't where it was: if exactly one file in your main folder is that
        file (same fingerprint), remember the new place. Only otherwise is it "Missing".
        Reads your folder only (run scan_local first); nothing is moved and the CMS isn't asked."""
        if not os.path.isdir(self.settings["root_folder"] or ""):
            return 0                        # drive not connected: don't call everything Missing
        gone: dict[str, list[dict]] = {}
        for r in self.db.q("SELECT * FROM items WHERE local_path IS NOT NULL "
                           "AND status IN ('have','review','missing','pending_update')"):
            if not os.path.exists(r["local_path"]):
                gone.setdefault(r["local_path"], []).append(r)
            elif r["status"] == "missing":                  # you put it back
                self.db.update_item(r["content_id"], status="have")
        found = 0
        for old, rows in gone.items():
            new = self._find_moved(rows)
            for r in rows:
                if not new:
                    self.db.update_item(r["content_id"], status="missing")
                    continue
                status = r["status"] if r["status"] == "pending_update" else "have"
                self.db.update_item(r["content_id"], local_path=new, status=status,
                                    size=os.path.getsize(new), error=None)
                self.db.log("found_moved", r["content_id"], new, old, r["title"])
                found += 1
        return found

    def _find_moved(self, rows: list[dict]) -> str | None:
        """The one file that is this item's missing file, or None if there is none or more than one."""
        row = rows[0]
        ext = (row.get("ext") or "").lower()
        sha, size = row.get("sha256"), row.get("size")
        if not size:
            r = self.db.one("SELECT size FROM remote_sizes WHERE url=?", (row.get("url"),))
            size = r["size"] if r else None
        if sha:
            hits = self.db.q("SELECT path FROM local_files WHERE sha256=?", (sha,))
        else:
            hits = self.db.q("SELECT path FROM local_files WHERE size=?", (size,)) if size else []
        ids = [r["content_id"] for r in rows]
        marks = ",".join("?" * len(ids))
        refused = {r["path"] for r in self.db.q(            # places you pressed Undo on
            f"SELECT path FROM activity WHERE action='found_moved' AND undone=1 AND content_id IN ({marks})", ids)}
        cands = [h["path"] for h in hits
                 if Path(h["path"]).suffix.lower() == ext and os.path.isfile(h["path"])
                 and not self.db.one("SELECT 1 FROM items WHERE local_path=?", (h["path"],))]
        if not sha:                                          # same size and type: confirm by content
            if len({sha256_file(p) for p in cands}) > 1:
                return None
        if len(cands) != 1 or cands[0] in refused:
            return None
        return cands[0]

    def rescan(self) -> dict:
        """Fingerprint the folder and follow files you moved (Settings button, and when the app starts)."""
        if self.folder_gone():
            return {"error": f"{self.settings['root_folder']} wasn't found."}
        if not self.lock.acquire(blocking=False):
            return {"error": "A check or download is running; try again when it's done."}
        try:
            hashed = self.scan_local()
            return {"hashed": hashed, "moved": self.relocate_moved()}
        finally:
            self.lock.release()

    def _local_by_sha(self, sha: str) -> str | None:
        r = self.db.one("SELECT path FROM local_files WHERE sha256=?", (sha,))
        return r["path"] if r and os.path.exists(r["path"]) else None

    def _claimed(self, path: str, content_id: str) -> bool:
        r = self.db.one("SELECT content_id FROM items WHERE local_path=? AND content_id<>?", (path, content_id))
        return r is not None

    def _match_existing(self, row: dict, target: Path, remote_size: int | None) -> str | None:
        """Find a file the student already has for this CMS item, without downloading it."""
        if target.exists() and not self._claimed(str(target), row["content_id"]) and not self._is_export(str(target)):
            if remote_size is None or target.stat().st_size == remote_size:
                return str(target)
        if remote_size:
            label, root = self.course_label(row["course_key"]), str(self.root)
            inside = os.path.normcase(root.rstrip("\\/")) + os.sep
            cands = [r["path"] for r in self.db.q("SELECT path FROM local_files WHERE size=?", (remote_size,))
                if os.path.normcase(r["path"]).startswith(inside)       # not one remembered from another folder
                and L.in_course(os.path.relpath(r["path"], root), label)
                and os.path.exists(r["path"]) and not self._claimed(r["path"], row["content_id"])
                and Path(r["path"]).suffix.lower() == row.get("ext", "").lower()]
            if len(cands) == 1:
                return cands[0]
            if not cands:
                return self._same_upload(row, remote_size)
        return None

    def _same_upload(self, row: dict, remote_size: int) -> str | None:
        """The CMS has this exact file twice (e.g. 'Formula Sheet of Final Exam' and 'Final exam formula
        sheet'): if another CMS file of this course with the same size and type is already on disk, it's that."""
        hits = self.db.q("""SELECT DISTINCT i.local_path FROM items i JOIN remote_sizes s ON s.url=i.url
                            WHERE i.course_key=? AND i.content_id<>? AND s.size=? AND i.status='have'
                            AND lower(i.ext)=lower(?) AND i.local_path IS NOT NULL""",
                         (row["course_key"], row["content_id"], remote_size, row.get("ext") or ""))
        paths = [h["local_path"] for h in hits if os.path.exists(h["local_path"])]
        return paths[0] if len(paths) == 1 else None

    @staticmethod
    def _changed_after_upload(row: dict, path: Path) -> bool:
        """You saved this file after the CMS upload (e.g. opened and saved it in PowerPoint):
        a different size then means your edit, not a newer version on the CMS."""
        try:
            up = time.mktime(time.strptime(row.get("upload_ts") or "", "%Y-%m-%dT%H_%M_%S"))
            return path.stat().st_mtime > up
        except (ValueError, OSError):
            return False

    def _belongs_to_other(self, row: dict, path: Path) -> bool:
        """Is this file on disk really another CMS file of the course (same size as one)?"""
        try:
            size = path.stat().st_size
        except OSError:
            return False
        r = self.db.one("""SELECT 1 FROM items i JOIN remote_sizes s ON s.url=i.url
                           WHERE i.course_key=? AND i.content_id<>? AND s.size=?""",
                        (row["course_key"], row["content_id"], size))
        return r is not None

    # ------------------------------------------------------------ file ops

    def _download_tmp(self, client: CMSClient, url: str, ext: str) -> str:
        tdir = self.root / ".cmssync-tmp"      # hidden, same drive -> instant moves
        tdir.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(suffix=ext or ".bin", dir=str(tdir))
        os.close(fd)
        try:
            client.download(url, tmp)
        except Exception:
            os.remove(tmp)
            raise
        return tmp

    def _place(self, tmp: str, target: Path, content_id: str) -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            target = _unique(target)
        shutil.move(tmp, target)
        return target

    def _old_version_path(self, current: Path) -> Path:
        try:
            rel = current.relative_to(self.root)
        except ValueError:
            rel = Path(current.name)
        stamp = time.strftime("%Y-%m-%d", time.localtime(current.stat().st_mtime))
        dest = self.root / OLD_DIR / rel.parent / f"{current.stem} (until {stamp}){current.suffix}"
        return _unique(dest)

    def _record_local(self, path: Path, sha: str):
        st = path.stat()
        self.db.x("INSERT OR REPLACE INTO local_files (path,size,mtime,sha256) VALUES (?,?,?,?)",
                  (str(path), st.st_size, st.st_mtime, sha))

    def download_new(self, client, row: dict, run_id: str = "", plan: R.Plan | None = None) -> dict:
        plan = plan or self.plan_for(row)
        tmp = self._download_tmp(client, row["url"], row["ext"])
        sha = sha256_file(tmp)
        dup = self._local_by_sha(sha)
        if dup and not self._claimed(dup, row["content_id"]):
            os.remove(tmp)      # identical file already on disk under another name
            self.db.update_item(row["content_id"], status="have", local_path=dup, sha256=sha,
                                size=os.path.getsize(dup), error=None)
            return {"result": "already_had", "path": dup}
        target = self._place(tmp, self.target_path(row, plan), row["content_id"])
        self._record_local(target, sha)
        status = "review" if plan.status == "review" else "have"
        self.db.update_item(row["content_id"], status=status, local_path=str(target), sha256=sha,
                            size=target.stat().st_size, change="new", changed_at=time.time(), error=None)
        self.db.log("downloaded", row["content_id"], str(target), "", row["title"], run_id)
        return {"result": "downloaded", "path": str(target)}

    def apply_update(self, client, row: dict, run_id: str = "") -> dict:
        tmp = self._download_tmp(client, row["url"], row["ext"])
        sha = sha256_file(tmp)
        cur = Path(row["local_path"]) if row.get("local_path") else None
        if cur and cur.exists():
            cur_sha = row.get("sha256") or sha256_file(cur)
            if cur_sha == sha:          # same content re-uploaded: a false alarm
                os.remove(tmp)
                self.db.update_item(row["content_id"], status="have", sha256=sha)
                return {"result": "same_content"}
            old = self._old_version_path(cur)
            old.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(cur), old)
            self.db.x("DELETE FROM local_files WHERE path=?", (str(cur),))
            shutil.move(tmp, cur)
            self._record_local(cur, sha)
            self.db.update_item(row["content_id"], status="have", sha256=sha, size=cur.stat().st_size,
                                change="updated", changed_at=time.time(), error=None)
            self._changed_since_studied(row["content_id"])
            self.db.log("replaced", row["content_id"], str(cur), str(old), row["title"], run_id)
            return {"result": "replaced", "path": str(cur), "old": str(old)}
        os.remove(tmp)
        res = self.download_new(client, row, run_id)
        if row.get("sha256") and row["sha256"] != sha and not res.get("error"):
            self._changed_since_studied(row["content_id"])
        return res

    def _changed_since_studied(self, content_id: str):
        """You had ticked it as studied and it has new content: "Updated since you studied"."""
        self.db.x("UPDATE items SET recheck=? WHERE content_id=? AND studied IS NOT NULL", (time.time(), content_id))

    def remote_size(self, client, url: str) -> int | None:
        """Size of a CMS file: asked once per upload (the url changes on re-upload), then remembered."""
        r = self.db.one("SELECT size FROM remote_sizes WHERE url=?", (url,))
        if r:
            return r["size"]
        size = client.head_size(url)
        if size is not None:
            self.db.x("INSERT OR REPLACE INTO remote_sizes (url,size) VALUES (?,?)", (url, size))
        return size

    # ------------------------------------------------------------ course folders

    @staticmethod
    def _course(key: str, cfg: dict) -> Course:
        return Course(cfg.get("cms_id") or key.split("-")[0], cfg.get("season_id") or key.split("-")[1],
                      cfg.get("code", ""))

    def _existing_folders(self) -> list[str]:
        r = self.settings["root_folder"]
        if not r or not os.path.isdir(r):
            return []
        return sorted(d.name for d in os.scandir(r) if d.is_dir() and not self._skip(r, d.name))

    def _size_match(self, client, key: str, cands: list[str]) -> dict[str, int]:
        """How many files in each candidate folder have the size of one of this course's CMS files."""
        local: dict[str, list[int]] = {}
        for f in cands:
            sizes = []
            for dirpath, dirnames, filenames in os.walk(self.root / f):
                dirnames[:] = [d for d in dirnames if not self._skip(dirpath, d)]
                for fn in filenames:
                    if Path(fn).suffix.lower() in SKIP_EXT or fn.startswith("~$") \
                            or self._is_export(os.path.join(dirpath, fn)):
                        continue
                    try:
                        sizes.append(os.path.getsize(os.path.join(dirpath, fn)))
                    except OSError:
                        pass
            local[f] = sizes
        if not any(local.values()):
            return {}                       # nothing to compare with: don't ask the CMS anything
        html = self._pages.get(key)
        if html is None:
            html = self._pages[key] = client.course_page(self._course(key, self.course_cfg(key)))
        remote = set()
        for it in parse_items(html, key, client.base):
            size = self.remote_size(client, it.url)
            if size:
                remote.add(size)
        return {f: sum(1 for x in sizes if x in remote) for f, sizes in local.items()}

    def assign_folders(self, client=None, keys=None) -> dict:
        """Pick folders for courses on automatic (all of them, or just `keys`). Creates nothing on disk."""
        courses = {k: dict(v) for k, v in self.settings["courses"].items()}
        for c in courses.values():
            if F.folder_mode(c) == "manual":
                c.update(folder_mode="manual", folder_reason=c.get("folder_reason") or "You chose this folder")
            else:
                c["folder_mode"] = "auto"
        auto = {k for k, c in courses.items() if c["folder_mode"] == "auto"}
        decide = auto if keys is None else auto & set(keys)
        folders = self._existing_folders()
        if not L.course_first(L.current(self.settings)):    # the folders there are types or weeks, not courses
            decide, folders = {k for k in decide if not courses[k].get("folder")}, []
        if decide:
            sm = (lambda k, cands: self._size_match(client, k, cands)) if client else None
            for k, v in F.choose(courses, decide, folders, sm).items():
                courses[k].update(v)
        self.settings["courses"] = courses
        return courses

    # ------------------------------------------------------------ the main check

    def notice_semesters(self, listed: list[Course]) -> list[Course]:
        """The CMS may list courses of several semesters: returns this one's. A newer semester the app
        doesn't know yet is remembered, and the dashboard asks about it. Its courses never end up in here."""
        s, sem = self.settings, self.settings.sem()
        seasons = {c.season_id for c in listed if c.season_id.isdigit()}
        if not sem["cms"] and seasons:          # first login ever
            sem["cms"] = max(seasons, key=int)
            s.save()
        if s["seasons"] != sorted(seasons):
            s["seasons"] = sorted(seasons)
        known = [int(r["cms"]) for r in s.data["semesters"].values() if r["cms"].isdigit()]
        newer = [x for x in seasons if known and int(x) > max(known)]
        if newer:
            cms = max(newer, key=int)
            old = s["found_semester"] or {}
            s["found_semester"] = {"cms": cms, "courses": [c.code or c.key for c in listed if c.season_id == cms],
                                   "snoozed": old.get("snoozed", 0) if old.get("cms") == cms else 0}
        elif s["found_semester"]:
            s["found_semester"] = None
        return [c for c in listed if c.season_id == sem["cms"] or not sem["cms"]]

    def refresh_courses(self, client=None, rematch: str = "all") -> list[dict]:
        """Ask the CMS which courses this student has; add new ones, read their names, pick folders.

        rematch="all": re-pick folders for every course on automatic (login, "Reload course list")
        rematch="new": only for courses that just appeared (during a normal check)
        """
        client = client or self.client_factory()
        courses = self.notice_semesters(client.courses())
        if getattr(client, "student", "") and client.student != self.settings["cms_name"]:
            self.settings["cms_name"] = client.student      # for the greeting on Home
        cfg = dict(self.settings["courses"])
        new = []
        for c in courses:
            if c.key not in cfg:
                # auto starts OFF: the student sees "Waiting" first and turns auto on per course
                cfg[c.key] = {"code": c.code, "name": "", "folder": "", "folder_mode": "auto",
                              "enabled": True, "auto": False, "cms_id": c.cms_id, "season_id": c.season_id}
                new.append(c.key)
        self._pages = {}
        try:
            for k in (list(cfg) if rematch == "all" else new):
                if not cfg[k].get("name"):
                    html = self._pages[k] = client.course_page(self._course(k, cfg[k]))
                    name = parse_course_name(html)
                    cfg[k] = {**cfg[k], "name": R.safe_name(name) if name else ""}
            self.settings["courses"] = cfg
            self.assign_folders(client, None if rematch == "all" else new)
        finally:
            self._pages = {}
        return [{"key": k, **v} for k, v in self.settings["courses"].items()]

    def run(self, download: bool = True) -> dict:
        if not self.lock.acquire(blocking=False):
            return {"error": "A check or download is already running.", "busy": True}
        run_id, began, first = uuid.uuid4().hex[:8], time.time(), not self.settings["last_sync"]
        waiting_before = self._waiting_ids()
        summary = {"new": 0, "updated": 0, "review": 0, "same": 0, "errors": 0, "files": []}
        p = self.progress
        p.update(running=True, kind="check", step="Logging in…", done=0, total=0, error="", summary=None)
        try:
            if self.settings["root_folder"]:
                self.root                           # folder gone: stop before asking the CMS anything
            client = self.client_factory()
            self.refresh_courses(client, rematch="new")
            p["step"] = "Looking at files you already have…"
            self.scan_local()
            self.relocate_moved()
            courses = [(k, v) for k, v in self.settings["courses"].items() if v.get("enabled", True)]
            if self.settings.sem()["archived"]:         # "Check once more": what the CMS still has of it
                courses = [(k, v) for k, v in courses if season_of(k, v) in self.settings["seasons"]]
                if not courses:
                    raise Stopped(f"The CMS doesn't list the courses of {self.settings.sem_name()} any more.")
            p["total"] = len(courses)
            for key, cfg in courses:
                p["step"] = f"Checking {cfg.get('folder') or cfg.get('code')}…"
                course = Course(cfg.get("cms_id") or key.split("-")[0], cfg.get("season_id") or key.split("-")[1],
                                cfg.get("code", ""))
                html = client.course_page(course)
                if not cfg.get("name"):
                    name = parse_course_name(html)
                    if name:
                        allc = dict(self.settings["courses"]); allc[key] = {**cfg, "name": R.safe_name(name)}
                        self.settings["courses"] = allc
                items = parse_items(html, key, client.base)
                plans = self._course_plans(key, items)
                if any(self.db.one("SELECT 1 FROM items WHERE content_id=?", (it.content_id,)) is None
                       for it in items):
                    # files seen for the first time: find which ones you have before planning names and
                    # folders (folders are learned from where your files are), then download
                    for it in items:
                        self._process_item(client, it, cfg, False, run_id, dict(summary, files=[]),
                                           plans[it.content_id])
                    plans = self._course_plans(key, items)
                for it in items:
                    self._process_item(client, it, cfg, download, run_id, summary, plans[it.content_id])
                self.find_deadlines(key, html)
                p["done"] += 1
            self.settings["last_sync"] = time.time()
            # files that started waiting in this check (with Auto off nothing counts as "new")
            summary["fresh"] = len(self._waiting_ids() - waiting_before)
            files = found.collect(self.db, began, run_id)
            names = {k: v.get("folder") or v.get("code") or k for k, v in self.settings["courses"].items()}
            summary.update(first=first, found=[f["id"] for f in files], counts=found.counts(files),
                           text=found.say(files, names, summary["review"], summary["errors"]))
            p["found"] = summary["found"]           # kept until the next check, also after a download
            p["summary"] = summary
            if self.on_finished:
                self.on_finished(summary)
            return summary
        except (LoginError, Stopped) as e:
            p["error"] = e.text
            return {"error": e.text}
        except Exception as e:  # keep the app alive, show the problem in the UI
            p["error"] = plain(e)
            return {"error": p["error"]}
        finally:
            p["running"] = False
            p["step"] = ""
            self.lock.release()

    def find_deadlines(self, key: str, html: str | None = None):
        """Read deadlines from what is already here: the course page of this check, and the files' texts."""
        try:
            rows = self.db.q("SELECT * FROM items WHERE course_key=?", (key,))
            deadlines.save_found(self.db, key, deadlines.from_items(rows), "item")
            if html is not None:
                deadlines.save_found(self.db, key, deadlines.from_page(html, key), "page")
        except Exception as e:                  # never let an odd announcement stop a check
            print(f"[deadlines] {key}: {type(e).__name__}: {e}")

    def _waiting_ids(self) -> set[str]:
        return {r["content_id"] for r in
                self.db.q("SELECT content_id FROM items WHERE status IN ('pending_new','pending_update')")}

    def _course_plans(self, key: str, items: list[Item]) -> dict[str, R.Plan]:
        rows = []
        for it in items:
            old = self.db.one("SELECT * FROM items WHERE content_id=?", (it.content_id,))
            rows.append({**(old or {}), **it.to_dict()})
        return self.plan_course(key, rows)

    def _process_item(self, client, it: Item, cfg: dict, download: bool, run_id: str, summary: dict,
                      plan: R.Plan | None = None):
        now = time.time()
        old = self.db.one("SELECT * FROM items WHERE content_id=?", (it.content_id,))
        row = {**(old or {}), **it.to_dict()}
        row.setdefault("first_seen", now)
        row["last_seen"] = now
        plan = plan or self.plan_for(row)
        row.update(plan_name=plan.name, plan_folder=plan.folder, plan_reason=plan.reason, plan_type=plan.type)
        auto = download and cfg.get("auto", False)

        if old and old["status"] == "ignored":
            self.db.upsert_item(row)
            return
        if plan.status == "ignore":
            row["status"] = "ignored"
            self.db.upsert_item(row)
            return

        try:
            self.root                               # gone since the check began? then nothing is "missing"
            if old and old.get("status") == "pending_update" and old.get("local_path")                     and self._belongs_to_other(row, Path(old["local_path"])):
                # an older version of the app paired this with a file that is really another CMS file
                # (e.g. "Assignment 2 - Problem 6" with your Assignment 2.pdf): decide again
                row.update(local_path=None, status=None, sha256=None, size=None)
                old = None
            if old and old.get("local_path"):
                if not os.path.exists(old["local_path"]):
                    row["status"] = "missing"         # student moved/deleted it: don't fight them
                    self.db.upsert_item(row)
                    return
                skipped = old.get("skip_upload_ts") == it.upload_ts
                waiting = old["status"] == "pending_update" and not skipped   # an update you haven't taken yet
                if waiting and old["upload_ts"] == it.upload_ts \
                        and self._changed_after_upload(row, Path(old["local_path"])):
                    waiting = False                     # your copy is newer than the upload: keep it
                if (old["upload_ts"] == it.upload_ts or skipped) and not waiting:
                    if old["status"] not in ("review",):
                        row["status"] = "have"
                    self.db.upsert_item(row)
                    return
                # re-uploaded on the CMS (or still waiting): "Update waiting", taken now if Auto is on
                row["status"] = "pending_update"
                if old["status"] != "pending_update" or old["upload_ts"] != it.upload_ts:
                    row["update_seen"] = now
                self.db.upsert_item(row)
                if auto:
                    res = self.apply_update(client, row, run_id)
                    if res["result"] == "replaced":
                        summary["updated"] += 1
                        summary["files"].append(f"Updated: {Path(res['path']).name}")
                    else:
                        summary["same"] += 1
                return

            # never placed on disk before
            target = self.target_path(row, plan)
            # files no rule understands are looked for too: you may have saved them under your own name
            remote_size = self.remote_size(client, it.url)
            match = self._match_existing(row, target, remote_size)
            if not match and plan.status == "review":       # the file with this name may be this very file
                match = self._match_existing(row, self.course_dir(row["course_key"]) / target.name, remote_size)
            if match:
                lf = self.db.one("SELECT sha256 FROM local_files WHERE path=?", (match,))
                row.update(status="have", local_path=match, size=os.path.getsize(match),
                           sha256=lf["sha256"] if lf else None)
                self.db.upsert_item(row)
                return
            if plan.status != "review":
                if target.exists() and remote_size and target.stat().st_size != remote_size \
                        and not self._is_export(str(target)) \
                        and not self._claimed(str(target), it.content_id) \
                        and not self._belongs_to_other(row, target):
                    if self._changed_after_upload(row, target):
                        # same name, but you changed it after the upload: it's your copy of this file
                        lf = self.db.one("SELECT sha256 FROM local_files WHERE path=?", (str(target),))
                        row.update(status="have", local_path=str(target), size=target.stat().st_size,
                                   sha256=lf["sha256"] if lf else None)
                        self.db.upsert_item(row)
                        return
                    # same name, different content: a newer version of a file you have
                    row.update(status="pending_update", local_path=str(target), update_seen=now)
                    self.db.upsert_item(row)
                    if auto:
                        res = self.apply_update(client, row, run_id)
                        if res["result"] == "replaced":
                            summary["updated"] += 1
                            summary["files"].append(f"Updated: {target.name}")
                        else:
                            self.db.update_item(it.content_id, status="have")
                            summary["same"] += 1
                    return

            row["status"] = "pending_new"
            self.db.upsert_item(row)
            if auto:
                res = self.download_new(client, row, run_id, plan)
                if res["result"] == "downloaded":
                    if plan.status == "review":
                        summary["review"] += 1
                    else:
                        summary["new"] += 1
                    summary["files"].append(f"{cfg.get('folder')}: {Path(res['path']).name}")
        except (LoginError, FolderGone):
            raise
        except Exception as e:
            summary["errors"] += 1
            self.db.update_item(it.content_id, status="error", error=plain(e))

    # ------------------------------------------------------------ actions from the UI

    def action_download(self, content_id: str) -> dict:
        row = self.db.one("SELECT * FROM items WHERE content_id=?", (content_id,))
        if not row:
            return {"error": "Unknown file"}
        if self.progress["running"] and self.progress.get("kind") == "download":
            return {"error": "Wait for the bulk download to finish (or cancel it) first."}
        client = self.client_factory()
        if row["status"] == "pending_update":
            return self.apply_update(client, row, "manual")
        if row["status"] == "ignored":
            self.db.update_item(content_id, status="pending_new")
        row["local_path"] = None
        return self.download_new(client, row, "manual")

    # ------------------------------------------------------------ bulk download

    @staticmethod
    def is_waiting(row: dict | None, picked: bool = False) -> bool:
        """What the dashboard labels "Waiting": not downloaded yet, or an update not taken yet.
        picked=True (you ticked them): also "Needs review" files, and missing or failed ones."""
        if not row:
            return False
        if row["status"] == "pending_update":
            return True
        if picked and (row["status"] == "error" or (
                row["status"] == "missing" and not os.path.exists(row.get("local_path") or ""))):
            return True
        reason = row.get("plan_reason") or ""
        return row["status"] == "pending_new" and (
            picked or ("needs review" not in reason and "needs a value" not in reason))

    def start_bulk(self, ids: list[str], picked: bool = False) -> dict:
        """Take the check lock (so no check runs meanwhile). run_bulk() then does the work.
        picked=True: files that need review (they go to _Inbox) and missing ones may be among them."""
        if not self.lock.acquire(blocking=False):
            return {"error": "A check or download is already running."}
        ids = [c for c in dict.fromkeys(ids)
               if self.is_waiting(self.db.one("SELECT * FROM items WHERE content_id=?", (c,)), picked)]
        if not ids:
            self.lock.release()
            return {"error": "Nothing waiting to download."}
        self.cancel.clear()
        self.progress.update(running=True, kind="download", step=f"Downloading 1 of {len(ids)}…",
                             done=0, total=len(ids), error="", summary=None)
        return {"ids": ids}

    def run_bulk(self, ids: list[str], picked: bool = False) -> dict:
        """Download the files one by one. Finished ones stay if you cancel; the rest stay Waiting."""
        p = self.progress
        batch = uuid.uuid4().hex[:8]
        summary = {"new": 0, "updated": 0, "same": 0, "errors": 0, "cancelled": False}
        try:
            client = self.client_factory()      # one login; the client waits politely between requests
            for i, cid in enumerate(ids):
                if self.cancel.is_set():
                    summary["cancelled"] = True
                    break
                p["step"] = f"Downloading {i + 1} of {len(ids)}…"
                row = self.db.one("SELECT * FROM items WHERE content_id=?", (cid,))
                if self.is_waiting(row, picked):
                    try:
                        if row["status"] == "pending_update" or (
                                row["status"] == "error" and os.path.exists(row.get("local_path") or "")):
                            res = self.apply_update(client, row, batch)
                        else:
                            row["local_path"] = None
                            res = self.download_new(client, row, batch)
                        kind = {"downloaded": "new", "replaced": "updated"}.get(res["result"], "same")
                        summary[kind] += 1
                    except (LoginError, FolderGone):
                        raise
                    except Exception as e:      # it stays Waiting, with the reason under its title
                        summary["errors"] += 1
                        self.db.update_item(cid, error=plain(e))
                p["done"] = i + 1
        except (LoginError, FolderGone) as e:
            p["error"] = e.text
        except Exception as e:
            p["error"] = plain(e)
        finally:
            done = self.db.one("SELECT COUNT(*) AS n FROM activity WHERE run_id=?", (batch,))["n"]
            if done:
                self.db.log("batch", "", "", "", f"{done} file{'s' if done != 1 else ''} downloaded together",
                            batch)
            p["summary"] = summary
            p["running"] = False
            p["step"] = ""
            self.lock.release()
        return summary

    def _undo_batch(self, a: dict) -> dict:
        """Undo every file of one bulk download that hasn't been undone on its own."""
        failed = 0
        for c in self.db.q("SELECT id FROM activity WHERE run_id=? AND action<>'batch' AND undone=0 ORDER BY id DESC",
                           (a["run_id"],)):
            try:
                if self.action_undo(c["id"]).get("error"):
                    failed += 1
            except Exception:
                failed += 1
        if failed:
            return {"error": f"{failed} file(s) couldn't be undone (open in another program?). The rest were."}
        self.db.x("UPDATE activity SET undone=1 WHERE id=?", (a["id"],))
        return {"ok": True}

    def action_ignore(self, content_id: str, ignore: bool = True) -> dict:
        row = self.db.one("SELECT * FROM items WHERE content_id=?", (content_id,))
        if not row:
            return {"error": "Unknown file"}
        if ignore:
            self.db.update_item(content_id, status="ignored")
            self.db.log("ignored", content_id, "", "", row["title"])
        else:
            st = "have" if row.get("local_path") and os.path.exists(row["local_path"]) else "pending_new"
            self.db.update_item(content_id, status=st)
            self.db.log("unignored", content_id, "", "", row["title"])
        return {"ok": True}

    def action_accept(self, content_id: str) -> dict:
        """"Looks fine": keep a downloaded "Needs review" file as it is, name and place."""
        row = self.db.one("SELECT * FROM items WHERE content_id=?", (content_id,))
        if not row or row["status"] != "review" or not row.get("local_path"):
            return {"error": "Download the file first."}
        if not os.path.exists(row["local_path"]):
            return {"error": "That file isn't there any more."}
        self.db.update_item(content_id, status="have", change=None)     # "Have it", not "New"
        self.db.log("accepted", content_id, row["local_path"], "", row["title"])
        return {"ok": True}

    def action_rename(self, content_id: str, name: str, folder: str, remember: bool,
                      rule_match: str = "exact", rule_pattern: str = "") -> dict:
        """Rename/move one file; optionally remember it as a rule."""
        row = self.db.one("SELECT * FROM items WHERE content_id=?", (content_id,))
        if not row:
            return {"error": "Unknown file"}
        name = R.safe_name(name)
        folder = "/".join(R.safe_name(x) for x in folder.replace("\\", "/").split("/") if x.strip())
        lay = L.current(self.settings)
        if not L.classic(lay) and folder.lower() == L.auto_folder(
                lay, self.course_label(row["course_key"]), R.kind_of(row), R.week_number(row["week"])).lower():
            folder = ""                 # the layout's own folder isn't a choice for this file: it follows the layout
        self.db.update_item(content_id, override_name=name, override_folder=folder)
        plan = R.Plan("ok", "override", name, folder, "Your manual rename")
        new_path = self.target_path(row, plan)
        moved = None
        if row.get("local_path") and os.path.exists(row["local_path"]):
            old = Path(row["local_path"])
            if old != new_path:
                new_path.parent.mkdir(parents=True, exist_ok=True)
                new_path = _unique(new_path)
                shutil.move(str(old), new_path)
                self.db.x("UPDATE local_files SET path=? WHERE path=?", (str(new_path), str(old)))
                self.db.log("moved", content_id, str(new_path), str(old), row["title"])
                moved = str(new_path)
            self.db.update_item(content_id, local_path=str(new_path), status="have")
        if remember:
            code = self.course_cfg(row["course_key"]).get("code", "*")
            ru = dict(self.settings["rules"])
            pattern = (rule_pattern or row["title"]).strip()
            match = rule_match if rule_match in ("exact", "contains", "regex") else "exact"
            custom = [c for c in ru.get("custom", []) if not (c.get("match") == match
                      and c.get("pattern", "").lower() == pattern.lower() and c.get("course") == code)]
            custom.insert(0, {"course": code, "match": match, "pattern": pattern,
                              "name": name if match == "exact" else name, "folder": folder, "action": "save"})
            ru["custom"] = custom
            self.settings["rules"] = ru
        self.replan_all()               # so a file you named is "Waiting" at once, not at the next check
        return {"ok": True, "path": moved or str(new_path)}

    def action_undo(self, activity_id: int) -> dict:
        a = self.db.one("SELECT * FROM activity WHERE id=?", (activity_id,))
        if not a or a["undone"]:
            return {"error": "Nothing to undo"}
        if a["action"] == "batch":
            return self._undo_batch(a)
        if a["action"] == "reorg":
            return L.undo(self, a)
        row = self.db.one("SELECT * FROM items WHERE content_id=?", (a["content_id"],)) or {}
        if a["action"] == "downloaded":
            if a["path"] and os.path.exists(a["path"]):
                _trash(a["path"])
                self.db.x("DELETE FROM local_files WHERE path=?", (a["path"],))
            self.db.update_item(a["content_id"], status="ignored", local_path=None, change=None)
        elif a["action"] == "replaced":
            if a["path"] and os.path.exists(a["path"]):
                _trash(a["path"])
                self.db.x("DELETE FROM local_files WHERE path=?", (a["path"],))
            if a["old_path"] and os.path.exists(a["old_path"]):
                shutil.move(a["old_path"], a["path"])
                self._record_local(Path(a["path"]), sha256_file(a["path"]))
            self.db.update_item(a["content_id"], status="have", skip_upload_ts=row.get("upload_ts"),
                                sha256=sha256_file(a["path"]) if os.path.exists(a["path"]) else None,
                                change=None, recheck=None)      # the version you studied is back
        elif a["action"] == "moved":
            if a["path"] and os.path.exists(a["path"]):
                Path(a["old_path"]).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(a["path"], a["old_path"])
                self.db.x("UPDATE local_files SET path=? WHERE path=?", (a["old_path"], a["path"]))
            self.db.update_item(a["content_id"], local_path=a["old_path"], override_name=None, override_folder=None)
            self.replan_all()
            if (self.root / INBOX_DIR) in Path(a["old_path"]).parents:
                self.db.update_item(a["content_id"], status="review")       # back in _Inbox
        elif a["action"] == "accepted":
            if row.get("local_path") != a["path"]:
                return {"error": "You renamed or moved that file since. Undo that first."}
            self.db.update_item(a["content_id"], status="review")
        elif a["action"] == "found_moved":            # forget the new place; the file isn't touched
            self.db.update_item(a["content_id"], local_path=a["old_path"],
                                status="have" if os.path.exists(a["old_path"]) else "missing")
        elif a["action"] == "ignored":
            return self._undo_flag(a, self.action_ignore(a["content_id"], False))
        elif a["action"] == "unignored":
            return self._undo_flag(a, self.action_ignore(a["content_id"], True))
        else:
            return {"error": "This can't be undone"}
        self.db.x("UPDATE activity SET undone=1 WHERE id=?", (activity_id,))
        return {"ok": True}

    def _undo_flag(self, a, res):
        self.db.x("UPDATE activity SET undone=1 WHERE id=?", (a["id"],))
        # the follow-up log line created by action_ignore is itself not undoable noise
        self.db.x("DELETE FROM activity WHERE id=(SELECT MAX(id) FROM activity) AND id<>?", (a["id"],))
        return res

    def replan_all(self):
        """Re-run the rules on every known file (used for the Rules preview / after edits)."""
        for cid, pl in self.plans_all().items():
            self.db.update_item(cid, plan_name=pl.name, plan_folder=pl.folder,
                                plan_reason=pl.reason, plan_type=pl.type)
