# SPDX-License-Identifier: GPL-3.0-or-later
"""Which browser the dashboard opens in.

From the student's point of view: Settings -> "Open dashboard in" lets you pick
Chrome / Edge / Firefox instead of the Windows default. Only browsers that are
actually installed are offered; if the chosen one disappears, the default is used.
"""
from __future__ import annotations

import os
import subprocess
import webbrowser

# name -> (label, [paths relative to an install root], exe name for the registry "App Paths")
_KNOWN = {
    "chrome": ("Chrome", [r"Google\Chrome\Application\chrome.exe"], "chrome.exe"),
    "edge": ("Edge", [r"Microsoft\Edge\Application\msedge.exe"], "msedge.exe"),
    "firefox": ("Firefox", [r"Mozilla Firefox\firefox.exe"], "firefox.exe"),
}


def _roots() -> list[str]:
    names = ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "LocalAppData")
    out = []
    for n in names:
        v = os.environ.get(n)
        if v and v not in out:
            out.append(v)
    return out


def _app_path(exe: str) -> str | None:
    """Windows records installed browsers under ...\\CurrentVersion\\App Paths."""
    if os.name != "nt":
        return None
    try:
        import winreg
    except ImportError:
        return None
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as k:
                p = winreg.QueryValue(k, None).strip('"')
                if p and os.path.isfile(p):
                    return p
        except OSError:
            continue
    return None


def find(name: str) -> str | None:
    spec = _KNOWN.get(name)
    if not spec:
        return None
    for root in _roots():
        for rel in spec[1]:
            p = os.path.join(root, rel)
            if os.path.isfile(p):
                return p
    return _app_path(spec[2])


def app_window_available() -> bool:
    import importlib.util
    return importlib.util.find_spec("webview") is not None


def installed() -> list[dict]:
    """[{id, label}] for the "Open in" dropdown: app window, installed browsers, default browser."""
    out = [{"id": "app", "label": "App window"}] if app_window_available() else []
    for key, (label, _p, _e) in _KNOWN.items():
        if find(key):
            out.append({"id": key, "label": label})
    out.append({"id": "default", "label": "Default browser"})
    return out


def open_url(url: str, choice: str | None = "default"):
    path = find(choice or "") if choice and choice not in ("default", "app") else None
    if path:
        try:
            subprocess.Popen([path, url], close_fds=True)
            return
        except OSError:
            pass
    webbrowser.open(url)
