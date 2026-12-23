# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings > "Remove CMS Sync from this PC".

From the student's point of view: it takes away what the app added to Windows (the "Start with Windows" entry, the
shortcuts, the daily task, the saved password), and the app's own data only if you tick that. Your semester folders,
downloaded files and backups stay as they are. The program itself is one file, which you delete yourself.
"""
from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

from . import shortcuts, toolbox, winsched
from .errors import plain
from .store import app_dir, forget_password, load_password

PLACES = {"startup": "the “Start with Windows” entry", "desktop": "the desktop shortcut", "startmenu": "the Start menu shortcut"}
done = {"removed": False}       # then closing the window quits the app: nothing should stay near the clock


def program() -> str:
    """What the student deletes afterwards: the exe, or the folder when it runs from source."""
    return sys.executable if getattr(sys, "frozen", False) else str(shortcuts.PROJECT)


def _inside(p, folder: Path) -> bool:
    p, folder = (os.path.normcase(os.path.realpath(x)) for x in (p, folder))
    return p == folder or p.startswith(folder + os.sep)


def data_problem(s) -> str:
    """Why the app data can't be deleted: something of yours is kept inside it."""
    for f in [x.get("root_folder") for x in s["semesters"].values()] + [s["backup_folder"], str(toolbox.folder(s)), *(x["path"] for x in toolbox._made())]:
        if f and _inside(f, app_dir()):
            return f"Your own folder {f} is inside the app's data folder, so the data can't be deleted here."
    return ""


def remove(s) -> tuple[list[str], list[str]]:
    """Everything except the app data. Returns (what was removed, what couldn't be)."""
    gone, problems = [], []
    for where, name in PLACES.items():
        try:
            if shortcuts.exists(where):
                shortcuts.remove(where)
                gone.append(name)
        except OSError as e:
            problems.append(f"{name}: {plain(e)}")
    if winsched.exists():
        winsched.set_daily(False, "")
        if winsched.exists():
            problems.append(f"the daily task: remove “{winsched.TASK_NAME}” in Windows Task Scheduler")
        else:
            gone.append("the daily task")
    s["daily_enabled"] = False
    user = s["username"]
    if user:
        had = load_password(user) is not None
        forget_password(user)
        if load_password(user) is not None:
            problems.append("the saved password: remove “CMSSync” in Windows Credential Manager")
        elif had:
            gone.append("the saved password")
        s["username"] = ""
    done["removed"] = True
    return gone, problems


def delete_data(seconds: float = 30) -> bool:
    """Run by a second copy of the app, once the first has stopped. The window's files can stay locked a moment longer."""
    folder, end = app_dir(), time.time() + seconds
    while folder.exists():
        shutil.rmtree(folder, ignore_errors=True)       # doesn't follow links to other folders
        if not folder.exists() or time.time() > end:
            break
        time.sleep(0.5)
    return not folder.exists()
