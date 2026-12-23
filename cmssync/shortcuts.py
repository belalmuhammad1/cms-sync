# SPDX-License-Identifier: GPL-3.0-or-later
"""Windows shortcuts: desktop, Start menu, and the Startup folder ("Start with Windows").

From the student's point of view: the buttons in Settings put a "CMS Sync" icon on
the desktop or in the Start menu, and "Start with Windows" makes it start quietly
in the tray when you log in. The shortcuts start the app without a console window.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from pathlib import Path

from .errors import Refused

NAME = "CMS Sync"
PROJECT = Path(__file__).resolve().parent.parent
_CSIDL = {"desktop": 0x10, "startmenu": 0x02, "startup": 0x07}   # Desktop, Start menu Programs, Startup


def available() -> bool:
    return os.name == "nt"


def folder(where: str) -> Path | None:
    """The real folder (follows OneDrive/redirected desktops)."""
    if not available() or where not in _CSIDL:
        return None
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, _CSIDL[where], None, 0, buf) != 0:  # type: ignore[attr-defined]
        return None
    return Path(buf.value)


def path(where: str) -> Path | None:
    f = folder(where)
    return f / f"{NAME}.lnk" if f else None


def exists(where: str) -> bool:
    p = path(where)
    return bool(p and p.exists())


def target() -> tuple[str, str, str, str]:
    """(program, arguments, working folder, icon) that start this app without a console."""
    if getattr(sys, "frozen", False):                     # CMSSync.exe: its icon is built in
        exe = sys.executable
        return exe, "", os.path.dirname(exe), exe
    pyw = Path(sys.executable).with_name("pythonw.exe")   # .venv\Scripts\pythonw.exe (signed)
    exe = str(pyw if pyw.exists() else Path(sys.executable))
    icon = PROJECT / "cmssync" / "static" / "icon.ico"
    return exe, f'"{PROJECT / "main.py"}"', str(PROJECT), str(icon)


def create(where: str, extra_args: str = "") -> str:
    """Create (or refresh) the shortcut; returns its path."""
    p = path(where)
    if p is None:
        raise Refused("Shortcuts can only be made on Windows.")
    p.parent.mkdir(parents=True, exist_ok=True)
    exe, args, cwd, icon = target()
    env = {**os.environ, "CMSSYNC_LNK": str(p), "CMSSYNC_EXE": exe, "CMSSYNC_ARGS": f"{args} {extra_args}".strip(),
           "CMSSYNC_CWD": cwd, "CMSSYNC_ICON": f"{icon},0"}
    # values travel as environment variables, so no quoting problems with spaces or "&"
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:CMSSYNC_LNK);"
          "$s.TargetPath=$env:CMSSYNC_EXE;$s.Arguments=$env:CMSSYNC_ARGS;"
          "$s.WorkingDirectory=$env:CMSSYNC_CWD;$s.IconLocation=$env:CMSSYNC_ICON;"
          "$s.Description='Keeps your GUC CMS course files in sync';$s.Save()")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env,
                       capture_output=True, text=True, creationflags=0x08000000)
    if r.returncode != 0 or not p.exists():
        print(f"[shortcut] {(r.stderr or r.stdout).strip()[:300]}")
        raise Refused("Windows didn't allow the shortcut.")
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)     # Windows: read the icons again
    return str(p)


def remove(where: str):
    p = path(where)
    if p and p.exists():
        p.unlink()
