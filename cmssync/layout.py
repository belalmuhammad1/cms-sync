# SPDX-License-Identifier: GPL-3.0-or-later
"""Folder layout: how the course files are arranged inside a semester's main folder.

A layout is a pattern of folders, e.g. "{course}\\{type}". The student picks a preset or types a pattern, per
semester. New files go where the pattern says; the ones already there move only when asked ("Reorganize"),
after a preview, and one Undo puts all of them back. Files that aren't from the CMS are never moved.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from pathlib import Path

from . import backup, office
from . import rules as R
from .errors import Said, plain

CLASSIC = "{course}"
PRESETS = {
    "course": CLASSIC,                      # with the subfolders of the naming rules (Lab, Project...)
    "course_type": "{course}\\{type}",
    "course_week": "{course}\\{week}",
    "type_course": "{type}\\{course}",
    "flat": "",                             # everything in the main folder, the course in the file name
}
TYPES = {"lecture": "Lectures", "tutorial": "Tutorials", "sheet": "Sheets", "assignment": "Assignments",
         "lab": "Labs", "exam": "Exams", "project": "Project", "other": "Other"}
NO_WEEK = "No week"
MAX_PATH = 250


class LayoutError(Said, ValueError):
    """Something in the layout can't be used; the text is shown to the student."""


# ---------------------------------------------------------------- the layout itself

def current(s) -> dict:
    """This semester's layout, complete: {preset, custom, types}."""
    lay = s["layout"] or {}
    return {"preset": lay.get("preset") or "course", "custom": lay.get("custom") or "", "types": {**TYPES, **(lay.get("types") or {})}}


def pattern(lay: dict) -> str:
    return PRESETS.get(lay["preset"], lay["custom"])


def classic(lay: dict) -> bool:
    return pattern(lay) == CLASSIC


def course_first(lay: dict) -> bool:
    """Is each course one folder in the main folder?"""
    return pattern(lay).split("\\")[0] == CLASSIC


def _segments(lay: dict) -> list[str]:
    return [x for x in pattern(lay).split("\\") if x]


def clean(lay: dict, reserved=()) -> dict:
    """Check a layout from the page. reserved: folder names the app uses itself."""
    preset = lay.get("preset")
    if preset not in PRESETS and preset != "custom":
        raise LayoutError("Choose a folder layout.")
    types = {}
    for k, default in TYPES.items():
        name = str((lay.get("types") or {}).get(k) or "").strip()
        types[k] = R.safe_name(name) if name else default
    custom = str(lay.get("custom") or "").strip().replace("/", "\\")
    if preset == "custom":
        if re.match(r"^(\\|[A-Za-z]:)", custom):
            raise LayoutError("The pattern starts inside your main folder: leave out the drive.")
        segs = [x.strip() for x in custom.split("\\") if x.strip()]
        if not segs:
            raise LayoutError("Type a pattern, like {course}\\{type}\\{week}.")
        for x in segs:
            unknown = [t for t in re.findall(r"\{([^{}]*)\}", x) if t not in ("course", "type", "week")]
            if unknown or re.search(r"[{}]", re.sub(r"\{(course|type|week)\}", "", x)):
                raise LayoutError("Use only {course}, {type} and {week} in the pattern.")
            rest = re.sub(r"\{\w+\}", "", x)
            if set(x) <= {".", " "} or (rest and R._INVALID.search(rest)):
                raise LayoutError(f"“{x}” can't be a folder name.")
        custom = "\\".join(segs)
    out = {"preset": preset, "custom": custom, "types": types}
    names = list(types.values()) + [x for x in _segments(out) if "{" not in x]
    for x in names:
        if x.startswith((".", "_Inbox")) or x.lower() in {r.lower() for r in reserved}:
            raise LayoutError(f"“{x}” is a folder the app uses itself. Choose another name.")
    return out


def _fill(seg: str, lay: dict, course: str, kind: str, week: int) -> str:
    out = seg.replace("{course}", course).replace("{type}", lay["types"][kind]).replace("{week}", f"Week {week}" if week else NO_WEEK)
    return R.safe_name(out)


def _varies(seg: str) -> bool:
    return "{type}" in seg or "{week}" in seg


def auto_folder(lay: dict, course: str, kind: str, week: int) -> str:
    """What the layout adds to the course: "Lectures", "Week 10" or "Lectures/Week 10"."""
    return "/".join(_fill(x, lay, course, kind, week) for x in _segments(lay) if _varies(x))


def rel_dir(lay: dict, course: str, kind: str, week: int, folder: str) -> str:
    """The folder of one file, inside the main folder. folder: its plan's; the layout's own (auto_folder),
    or one you chose for that file or in a custom rule, which then takes the place of the type or week."""
    auto = auto_folder(lay, course, kind, week)
    folder = folder.strip("/\\")
    if classic(lay):
        parts = [course, folder]
    elif not folder or folder.lower() == auto.lower():
        parts = [_fill(x, lay, course, kind, week) for x in _segments(lay)]
    else:
        parts, placed = [], False
        for x in _segments(lay):
            if not _varies(x):
                parts.append(_fill(x, lay, course, kind, week))
            elif not placed:
                parts += [course, folder] if "{course}" in x else [folder]
                placed = True
        if not placed:
            parts.append(folder)
    return os.path.join(*[p.replace("/", os.sep) for p in parts if p]) if any(parts) else ""


def file_name(lay: dict, course: str, name: str) -> str:
    """Without a course folder, the course goes in front of the name."""
    if "{course}" in pattern(lay) or name.lower().startswith(course.lower() + " - "):
        return name
    return f"{course} - {name}"


def in_course(rel: str, course: str) -> bool:
    """Does this file (path inside the main folder) belong to the course, whichever layout put it there?"""
    parts = [x.lower() for x in Path(rel).parts]
    c = course.lower()
    return c in parts[:-1] or bool(parts) and parts[-1].startswith(c + " - ")


# ---------------------------------------------------------------- moving what's already there

def _layout_before(sy, lay: dict) -> dict:
    """The layout the files are in now. A reorganization to `lay` that left files behind (they were open) has
    already saved it: then those files are still in the one before."""
    now = current(sy.settings)
    if now == lay:
        for a in sy.db.q("SELECT old_path FROM activity WHERE action='reorg' AND undone=0 ORDER BY id DESC"):
            entry = json.loads(a["old_path"])
            if entry["after"] != lay:
                break
            if entry["before"] != lay:
                return entry["before"]
    return now


def plan_moves(sy, lay: dict) -> dict:
    """Every move that reorganizing to this layout would make. Touches nothing."""
    from .sync import INBOX_DIR, SKIP_DIRS
    root, old_lay = sy.root, _layout_before(sy, lay)
    plans = sy.plans_all(lay=lay)
    rows: dict[str, list[dict]] = {}
    for r in sy.db.q("SELECT * FROM items WHERE local_path IS NOT NULL ORDER BY course_key, title, content_id"):
        rows.setdefault(os.path.normcase(r["local_path"]), []).append(r)
    moves, skipped, stay = [], [], 0
    wanted = []
    for group in rows.values():
        r = group[0]
        old = Path(r["local_path"])
        try:
            rel = old.relative_to(root)
        except ValueError:
            continue                                    # not in the main folder: not ours to move
        if not old.is_file():
            continue
        if rel.parts[0] in SKIP_DIRS or r["status"] == "review":        # _Inbox: file it first (Rename)
            stay += 1
            continue
        pl, label = plans[r["content_id"]], sy.course_label(r["course_key"])
        stem = old.stem
        if "{course}" not in pattern(old_lay) and stem.lower().startswith(label.lower() + " - "):
            stem = stem[len(label) + 3:]                # the layout before put the course in the name
        kind, week = R.kind_of(r), R.week_number(r["week"])
        if classic(lay) and rel.parts[0].lower() == label.lower():
            was = auto_folder(old_lay, label, kind, week).replace("/", os.sep)
            if classic(old_lay) or not was or str(Path(*rel.parts[1:-1])).lower() != was.lower():
                stay += 1                               # in its course folder, in a subfolder you made: fine as it is
                continue
        folder = "" if pl.status != "ok" else pl.folder
        new = root / rel_dir(lay, label, kind, week, folder) / (file_name(lay, label, stem) + old.suffix)
        if os.path.normcase(new) == os.path.normcase(old):
            stay += 1
            continue
        wanted.append((r, old, new))
        for copy_ in sy.db.q("SELECT path FROM exports"):               # your annotated copy goes along
            if copy_["path"] == os.path.normcase(old.with_name(f"{old.stem} (annotated).pdf")) and os.path.isfile(copy_["path"]):
                wanted.append((None, old.with_name(f"{old.stem} (annotated).pdf"), new.with_name(f"{new.stem} (annotated).pdf")))
    leaving = {os.path.normcase(o) for _, o, _ in wanted}
    taken = set()
    for r, old, new in wanted:
        if len(str(new)) > MAX_PATH:
            skipped.append({"path": str(old.relative_to(root)), "why": "the new path would be too long for Windows"})
            taken.add(os.path.normcase(old))
            continue
        base, n = new, 2
        # a name that is only free once another file has left counts as taken: no move can depend on another
        while os.path.normcase(new) in taken or os.path.normcase(new) in leaving or new.exists():
            new, n = base.with_name(f"{base.stem} ({n}){base.suffix}"), n + 1
        taken.add(os.path.normcase(new))
        moves.append({"id": r["content_id"] if r else "", "title": r["title"] if r else "Annotated copy",
                      "course": sy.course_label(r["course_key"]) if r else "", "from": str(old.relative_to(root)), "to": str(new.relative_to(root))})
    known = set(rows) | {e["path"] for e in sy.db.q("SELECT path FROM exports")}
    others = sum(os.path.normcase(f["path"]) not in known for f in sy.db.q("SELECT path FROM local_files"))
    sig = hashlib.sha256(json.dumps([moves, lay], sort_keys=True).encode()).hexdigest()[:16]
    return {"moves": moves, "skipped": skipped, "stay": stay, "others": others, "sig": sig, "inbox": INBOX_DIR}


def _move(sy, old: str, new: str):
    """Move one file on the same drive and everything that knows where it is. Never replaces a file, and leaves
    it where it is when another program has it open (shutil.move would make a second copy then)."""
    if os.path.exists(new):
        raise FileExistsError(new)
    os.makedirs(os.path.dirname(new), exist_ok=True)
    os.rename(old, new)
    office.moved(Path(old), Path(new))
    db = sy.db
    db.x("UPDATE items SET local_path=? WHERE lower(local_path)=lower(?)", (new, old))
    db.x("DELETE FROM local_files WHERE lower(path)=lower(?)", (new,))
    db.x("UPDATE local_files SET path=? WHERE lower(path)=lower(?)", (new, old))
    db.x("DELETE FROM exports WHERE path=?", (os.path.normcase(new),))
    db.x("UPDATE exports SET path=? WHERE path=?", (os.path.normcase(new), os.path.normcase(old)))
    # so Undo of an earlier download or update still finds the file
    db.x("UPDATE activity SET path=? WHERE lower(path)=lower(?) AND undone=0 AND action IN ('downloaded','replaced','moved','accepted')", (new, old))


def _tidy(sy, folders: set[str]):
    """Remove folders that this left empty (Windows refuses to remove one that isn't)."""
    root = os.path.normcase(str(sy.root))
    for f in folders:
        while os.path.normcase(f).startswith(root + os.sep):
            try:
                os.rmdir(f)
            except OSError:
                break
            f = os.path.dirname(f)


def save(sy, lay: dict):
    """New files follow this layout from now on."""
    sy.settings["layout"] = lay
    sy.replan_all()


def reorganize(sy, lay: dict, sig: str) -> dict:
    """Move the files you have into this layout. sig: the preview you agreed to."""
    if not sy.lock.acquire(blocking=False):
        raise LayoutError("A check or download is running. Try again when it's done.")
    try:
        plan = plan_moves(sy, lay)
        if plan["sig"] != sig:
            raise LayoutError("Your files changed since the preview. Look at it again.")
        if not plan["moves"]:
            save(sy, lay)
            return {"moved": 0, "failed": []}
        try:
            backup.make(sy.settings)
        except backup.BackupError as e:
            raise LayoutError(f"Nothing was moved, because the backup before it failed. {e.text}") from e
        root, run, before = sy.root, uuid.uuid4().hex[:8], current(sy.settings)
        entry = sy.db.log("reorg", "", "", json.dumps({"before": before, "after": lay}), "Reorganising…", run)
        done, failed, left = 0, [], set()
        try:
            save(sy, lay)
            for m in plan["moves"]:
                old, new = str(root / m["from"]), str(root / m["to"])
                try:
                    _move(sy, old, new)
                except OSError as e:
                    failed.append({"path": m["from"], "why": "open in another program" if isinstance(e, PermissionError) else plain(e)})
                    continue
                sy.db.log("reorganized", m["id"], new, old, m["title"], run)
                left.add(os.path.dirname(old))
                done += 1
        finally:
            sy.db.x("UPDATE activity SET detail=? WHERE id=?", (f"{done} file{'' if done == 1 else 's'} moved into the new folder layout", entry))
            _tidy(sy, left)
        return {"moved": done, "failed": failed}
    finally:
        sy.lock.release()


def undo(sy, a: dict) -> dict:
    """Put every file of one reorganization back, and go back to the layout before it."""
    if not sy.lock.acquire(blocking=False):
        return {"error": "A check or download is running. Try again when it's done."}
    try:
        sy.root                                         # folder gone: say so, change nothing
        if sy.db.one("SELECT 1 FROM activity WHERE action='reorg' AND undone=0 AND id>?", (a["id"],)):
            return {"error": "You reorganised again after this. Undo that one first."}
        kept, gone, left = 0, 0, set()
        for c in sy.db.q("SELECT * FROM activity WHERE run_id=? AND action='reorganized' AND undone=0 ORDER BY id DESC", (a["run_id"],)):
            mine = not c["content_id"] or sy.db.one("SELECT 1 FROM items WHERE content_id=? AND lower(local_path)=lower(?)", (c["content_id"], c["path"]))
            if not mine or not os.path.isfile(c["path"]):   # you renamed, moved or deleted it since: it stays yours
                gone += 1
                continue
            try:
                _move(sy, c["path"], c["old_path"])
            except OSError:
                kept += 1
                continue
            sy.db.x("UPDATE activity SET undone=1 WHERE id=?", (c["id"],))
            left.add(os.path.dirname(c["path"]))
        _tidy(sy, left)
        lay = json.loads(a["old_path"])
        if current(sy.settings) == lay["after"]:
            save(sy, lay["before"])
        if kept:
            return {"error": f"{kept} file{'' if kept == 1 else 's'} couldn't be put back (open in another program, or something else has that name now). The rest were. You can press Undo again."}
        sy.db.x("UPDATE activity SET undone=1 WHERE id=?", (a["id"],))
        return {"ok": True, "note": f"Undone. {gone} file{'' if gone == 1 else 's'} you renamed, moved or deleted since stayed as {'it is' if gone == 1 else 'they are'}." if gone else ""}
    finally:
        sy.lock.release()
