# SPDX-License-Identifier: GPL-3.0-or-later
"""Daily background check + Windows notifications.

From the student's point of view: turning on "Check every day" makes Windows run
the app quietly once a day; if it finds new files you get a pop-up near the clock.
"""
from __future__ import annotations

import os
import re
import subprocess

TASK_NAME = "CMS Sync daily check"


def available() -> bool:
    return os.name == "nt"


def _command() -> str:
    from .shortcuts import target               # same program as the shortcuts: pythonw.exe, no console
    exe, args, _cwd, _icon = target()
    return f'"{exe}" {args} --check'.replace("  ", " ")


def set_daily(enabled: bool, hhmm: str) -> str | None:
    """Create/remove the Windows scheduled task. Returns a warning message or None."""
    if not available():
        return "Daily checks can only be set up on Windows."
    if not re.fullmatch(r"\d{2}:\d{2}", hhmm or ""):
        hhmm = "20:00"
    flags = 0x08000000  # CREATE_NO_WINDOW
    if not enabled:
        subprocess.run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"], capture_output=True, creationflags=flags)
        return None
    r = subprocess.run(["schtasks", "/Create", "/TN", TASK_NAME, "/TR", _command(), "/SC", "DAILY",
                        "/ST", hhmm, "/F"], capture_output=True, text=True, creationflags=flags)
    if r.returncode != 0:
        return f"Windows refused to create the daily task: {(r.stderr or r.stdout).strip()}"
    return None


def exists() -> bool:
    return available() and subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME], capture_output=True, creationflags=0x08000000).returncode == 0


def notify(title: str, message: str):
    """Show a Windows notification (no extra installs needed)."""
    if not available():
        print(f"[{title}] {message}")
        return
    t = title.replace("'", "''")
    m = message.replace("'", "''")
    ps = (
        "Add-Type -AssemblyName System.Windows.Forms;"
        "$n=New-Object System.Windows.Forms.NotifyIcon;"
        "$n.Icon=[System.Drawing.SystemIcons]::Information;$n.Visible=$true;"
        f"$n.ShowBalloonTip(10000,'{t}','{m}',[System.Windows.Forms.ToolTipIcon]::Info);"
        "Start-Sleep -Seconds 11;$n.Dispose()"
    )
    subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                     creationflags=0x08000000)
