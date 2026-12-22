# SPDX-License-Identifier: GPL-3.0-or-later
"""The full archive of a semester: one zip with every file in its folder, plus its backup (notes and data).

From the student's point of view: when a semester is over, the app offers "Semester 5 archive.zip" next to the
folder. You see the size first and can cancel. The folder itself stays as it is, and an earlier archive zip
is never replaced.
"""
from __future__ import annotations

import os
import shutil
import threading
import zipfile
from pathlib import Path

from . import backup
from .errors import plain
from .rules import safe_name

job = {"running": False, "name": "", "done": 0, "total": 0, "error": "", "path": "", "skipped": 0}
_cancel = threading.Event()
_start = threading.Lock()


def _files(root: Path):
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x != ".cmssync-tmp" and not (Path(d) == root and x == backup.DIR)]
        for f in files:
            yield Path(d) / f


def _target(s) -> Path:
    root = Path(s["root_folder"])
    dest, n = root.parent / f"{safe_name(s.sem_name())} archive.zip", 2
    while dest.exists():
        dest, n = root.parent / f"{safe_name(s.sem_name())} archive ({n}).zip", n + 1
    return dest


def plan(s) -> dict:
    """What it would make: where, how many files, how big at most, and the free space there."""
    root = Path(s["root_folder"] or "")
    if not s["root_folder"] or not root.is_dir() or root.parent == root:
        raise backup.BackupError("That semester's folder isn't there right now.")
    n = size = 0
    for p in _files(root):
        try:
            size += p.stat().st_size
            n += 1
        except OSError:
            pass
    return {"path": str(_target(s)), "files": n, "size": size, "free": shutil.disk_usage(root.parent).free}


def start(s):
    p = plan(s)
    if p["free"] < p["size"] * 1.05:
        raise backup.BackupError("There isn't enough free space on that drive.")
    with _start:
        if job["running"]:
            raise backup.BackupError("An archive zip is already being made.")
        job.update(running=True, name=s.sem_name(), done=0, total=p["size"], error="", path="", skipped=0)
        _cancel.clear()
    threading.Thread(target=_work, args=(s, Path(p["path"])), daemon=True).start()


def cancel():
    _cancel.set()


def _work(s, dest: Path):
    root, tmp = Path(s["root_folder"]), dest.with_name(dest.name + ".tmp")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            data = backup.newest(s)
            if data:
                z.write(data, f"{backup.DIR}/{data.name}")
            for p in _files(root):
                if _cancel.is_set():
                    return
                try:
                    size = p.stat().st_size
                    z.write(p, str(p.relative_to(root)))
                    job["done"] += size
                except (PermissionError, FileNotFoundError):    # open in another program: said at the end
                    job["skipped"] += 1
        with zipfile.ZipFile(tmp) as z:
            if z.testzip():
                raise OSError("the zip isn't readable")
        os.replace(tmp, dest)
        job["path"] = str(dest)
    except (OSError, ValueError) as e:
        job["error"] = f"The archive zip couldn't be made: {plain(e)}"
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        job["running"] = False
