# SPDX-License-Identifier: GPL-3.0-or-later
"""The first-run setup: when it shows, and which main folders make sense.

From the student's point of view: a new user is led through eight short steps. Closing it half way is fine, it goes on
from there at the next start. Somebody who already uses the app never sees it by itself.
"""
from __future__ import annotations

import ctypes
import os
import sys
import tempfile
from pathlib import Path

from . import toolbox
from .errors import Said
from .store import app_dir

STEPS = ("welcome", "login", "semester", "layout", "courses", "check", "running", "finish", "done")
COURSE_FILES = {".pdf", ".pptx", ".ppt", ".docx", ".doc", ".xlsx", ".xls", ".zip", ".rar"}
MOST = 20000                    # look at this many files at most: it's only a count


class FolderError(Said):
    pass


def _norm(p) -> str:
    return os.path.normcase(os.path.realpath(p)).rstrip("\\/")


def _in(p: str, folder) -> bool:
    f = _norm(folder)
    return p == f or p.startswith(f + os.sep)


def _program() -> tuple[Path, bool]:
    """(the app's own folder, whether everything in it is the app's)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent, False       # the exe can lie anywhere, also next to your semester
    return Path(__file__).resolve().parent.parent, True


def system_folder(p: str) -> bool:
    """Does it belong to Windows or to other programs? p: from _norm."""
    env = os.environ.get
    return any(_in(p, d) for d in (env("SystemRoot"), env("ProgramFiles"), env("ProgramFiles(x86)"), env("ProgramW6432"), env("ProgramData")) if d)


def check_backups(text: str) -> str:
    """A backup folder you typed or picked. FolderError says why it can't be one."""
    if not os.path.isabs(text):
        raise FolderError("Type the whole path, like D:\\Backups, or use Browse.")
    f = os.path.normpath(text)
    p = _norm(f)
    if system_folder(p):
        raise FolderError("That folder belongs to Windows or to other programs. Choose one of your own.")
    if _in(p, app_dir()):
        raise FolderError("CMS Sync keeps its own data there, and the backups would go with it. Choose another folder.")
    return f


def check_folder(s, text) -> str:
    """A main folder you typed or picked, as a whole path. FolderError says why it can't be one."""
    f = str(text or "").strip().strip('"')
    if not os.path.isabs(f):
        raise FolderError("Type the whole path, like D:\\Uni\\Semester 5, or use Browse.")
    f = os.path.normpath(f)
    p = _norm(f)
    if os.path.isfile(f):
        raise FolderError("That's a file. Choose a folder.")
    if os.path.splitdrive(f)[1].strip("\\/") == "" or p == _norm(Path(f).anchor):
        raise FolderError("That's a whole drive. Choose or type a folder on it, like D:\\Uni\\Semester 5.")
    env = os.environ.get
    if system_folder(p):
        raise FolderError("That folder belongs to Windows or to other programs. Choose one of your own.")
    if _in(p, app_dir()) or _in(_norm(app_dir()), f):
        raise FolderError("CMS Sync keeps its own settings there. Choose another folder.")
    program, all_of_it = _program()
    if p == _norm(program) or all_of_it and _in(p, program):
        raise FolderError("That's the folder of CMS Sync itself. Choose another one.")
    if any(_in(p, d) for d in (env("APPDATA"), env("LOCALAPPDATA")) if d) and not _in(p, tempfile.gettempdir()):
        raise FolderError("Windows hides that folder and programs keep their data there. Choose one of your own.")
    home, docs = Path.home(), toolbox.documents()
    if p in {_norm(d) for d in (home, home.parent, docs, docs.parent, docs.parent / "Desktop", home / "Desktop", home / "Downloads", home / "Documents")}:
        raise FolderError("That folder has all kinds of files. Choose or type a folder inside it, like “Semester 5”.")
    exports = toolbox.folder(s)
    if _in(p, exports) or _in(_norm(exports), f):
        raise FolderError("Export puts its copies there, and they would be taken for course files. Choose another folder.")
    return f


def look(folder) -> dict:
    """What's in it: only counts, nothing is read or changed."""
    n = 0
    names = []
    if os.path.isdir(folder):
        for at, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if not d.startswith((".", "_", "$"))]
            if at == str(folder):
                names = sorted(dirs)[:8]
            n += sum(Path(f).suffix.lower() in COURSE_FILES for f in files)
            if n > MOST:
                break
    return {"path": str(folder), "exists": os.path.isdir(folder), "files": n, "folders": names}


def _places() -> list[Path]:
    """Where a "Semester 5" folder usually is: Documents, Desktop, a drive, or one folder down from there."""
    docs, home = toolbox.documents(), Path.home()
    out = [docs, docs.parent / "Desktop", home / "Desktop", home]
    if os.name == "nt":
        k = ctypes.windll.kernel32                              # type: ignore[attr-defined]
        out += [Path(f"{c}:\\") for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ") if k.GetLogicalDrives() >> i & 1 and k.GetDriveTypeW(f"{c}:\\") == 3]     # 3: a fixed disk
    return out


def suggest(s, number: int) -> dict:
    """{path: a new folder in Documents, found: folders called like this semester that have course files}."""
    name, found, seen = f"Semester {number}", [], set()
    for place in _places():
        try:
            inside = [Path(d.path) for d in os.scandir(place) if d.is_dir() and not d.name.startswith(("$", "."))][:80]
        except OSError:
            continue
        for f in (place / name, *(d / name for d in inside)):
            if _norm(f) in seen or not f.is_dir():
                continue
            seen.add(_norm(f))
            try:
                x = look(check_folder(s, f))
            except (FolderError, OSError):
                continue
            if x["files"]:
                found.append(x)
    return {"path": str(toolbox.documents() / name), "found": found[:3]}
