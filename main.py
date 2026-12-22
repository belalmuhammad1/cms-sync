# SPDX-License-Identifier: GPL-3.0-or-later
"""CMS Sync: start here.

  CMSSync.exe            -> opens CMS Sync in its own window, with a tray icon
                            (starting it again just brings the window to the front)
  CMSSync.exe --tray     -> starts quietly in the tray (what "Start with Windows" runs)
  CMSSync.exe --check    -> one quiet check (what the daily Windows task runs)
From source, use .venv\\Scripts\\pythonw.exe main.py (no console window).
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import socket
import sys
import urllib.request
from pathlib import Path


def _free_port(preferred: int = 8765) -> int:
    for port in (preferred, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    return preferred


def _running(info_file: Path) -> dict | None:
    """The copy of CMS Sync that's already running, if any: {port, pid, token}."""
    try:
        info = json.loads(info_file.read_text())
        with socket.create_connection(("127.0.0.1", info["port"]), timeout=0.5):
            return info
    except Exception:
        return None


def _ask_running(info: dict, what: str, body: dict | None = None) -> bool:
    """Ask the running copy to do something (show its window, run a check)."""
    if not info.get("token"):
        return False
    req = urllib.request.Request(f"http://127.0.0.1:{info['port']}/api/{what}", method="POST",
                                 data=json.dumps(body or {}).encode(),
                                 headers={"X-Token": info["token"], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def _wait_for_exit(pid: int, seconds: int = 30) -> bool:
    """After "Restore from backup": the copy that started us must be gone before we open the database."""
    if not pid or os.name != "nt":
        return True
    k = ctypes.windll.kernel32                              # type: ignore[attr-defined]
    k.OpenProcess.restype = ctypes.c_void_p
    k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k.OpenProcess(0x00100000, False, pid)               # SYNCHRONIZE; none: it's already gone
    if not h:
        return True
    gone = k.WaitForSingleObject(h, seconds * 1000) == 0
    k.CloseHandle(h)
    return gone


def run_check() -> int:
    from cmssync.store import Settings, DB, app_dir
    from cmssync import backup, winsched
    if not _running(app_dir() / "running.json"):
        backup.apply_pending()
        backup.before_semesters()
    s = Settings()
    if s["auto_checks_paused"] or s.sem()["archived"] or s.setting_up():
        return 0
    info = _running(app_dir() / "running.json")
    if info and _ask_running(info, "check", {"notify": True}):
        return 0                    # the open app does it: never two checks at once
    from cmssync.sync import Syncer
    backup.daily_all(s)
    syncer = Syncer(s, DB(app_dir() / s.sem()["db"]))
    res = syncer.run()
    if res.get("error"):
        winsched.notify("CMS Sync: check failed", res["error"][:200])
        return 1
    n_new, n_upd, n_rev = res.get("new", 0), res.get("updated", 0), res.get("review", 0)
    if s["notify_new"] and (n_new or n_upd or n_rev):
        parts = []
        if n_new: parts.append(f"{n_new} new")
        if n_upd: parts.append(f"{n_upd} updated")
        if n_rev: parts.append(f"{n_rev} need review")
        detail = ", ".join(f.split(": ", 1)[-1] for f in res.get("files", [])[:4])
        winsched.notify("CMS Sync: " + ", ".join(parts), detail or "Open CMS Sync to see them.")
    return 0


def run_app(port: int, start_hidden: bool = False, check_on_open: bool = True):
    from cmssync.store import app_dir
    info_file = app_dir() / "running.json"
    info = _running(info_file)
    if info:
        if not start_hidden and os.name == "nt":
            try:    # we were just started by the student, so we may pass the right to take the front
                ctypes.windll.user32.AllowSetForegroundWindow(int(info["pid"]))  # type: ignore[attr-defined]
            except Exception:
                pass
        if not start_hidden and not _ask_running(info, "show"):
            from cmssync import browsers        # an older copy without /api/show
            browsers.open_url(f"http://127.0.0.1:{info['port']}/", "default")
        return
    from cmssync import backup
    backup.apply_pending()                      # before server.py opens the settings and database
    backup.before_semesters()
    from cmssync import server
    from cmssync.desktop import DesktopApp
    DesktopApp(server, _free_port(port), info_file, start_hidden, check_on_open).run()


def _fix_windowed_streams():
    """pythonw.exe and the .exe have no console; send output to a log file instead of crashing."""
    if sys.stdout is None or sys.stderr is None:
        from cmssync.errors import Log
        from cmssync.store import app_dir
        log = Log(open(app_dir() / "cmssync.log", "a", encoding="utf-8", buffering=1))
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log


def _delete_data(pid: int) -> int:
    """After "Remove CMS Sync": the app data goes when the app has stopped. Still open after a day: nothing is deleted."""
    if not pid:
        return 1                                # only the app itself starts this
    sys.stdout = sys.stderr = open(os.devnull, "w")     # not the log: it's in that folder
    if not _wait_for_exit(pid, 24 * 3600):
        return 1
    from cmssync import uninstall
    return 0 if uninstall.delete_data() else 1


if __name__ == "__main__":
    if "--delete-data" not in sys.argv:
        _fix_windowed_streams()
    ap = argparse.ArgumentParser(description="CMS Sync")
    ap.add_argument("--check", action="store_true", help="run one quiet check and exit")
    ap.add_argument("--tray", action="store_true", help="start quietly in the tray (no window)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true", help="same as --tray (older name)")
    ap.add_argument("--no-check", action="store_true", help="don't check the CMS on this start")
    ap.add_argument("--after-pid", type=int, default=0, help=argparse.SUPPRESS)
    ap.add_argument("--delete-data", action="store_true", help=argparse.SUPPRESS)      # started by the app itself: uninstall.py
    ap.add_argument("--index", default="", help=argparse.SUPPRESS)      # started by the app itself: search.py
    a = ap.parse_args()
    if a.index:
        from cmssync import search
        sys.exit(search.reader_main(a.index))
    if a.delete_data:
        sys.exit(_delete_data(a.after_pid))
    _wait_for_exit(a.after_pid)
    if a.check:
        sys.exit(run_check())
    run_app(a.port, a.tray or a.no_browser, not a.no_check)
