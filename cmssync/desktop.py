# SPDX-License-Identifier: GPL-3.0-or-later
"""The desktop app around the dashboard: its own window, a tray icon, background checks.

From the student's point of view:
  * CMS Sync opens in its own window (or in a browser, if chosen in Settings).
  * Closing the window keeps it running in the tray (next to the clock).
    Right-click the tray icon for Open / Check now / Pause automatic checks / Quit;
    double-click it to open the window.
  * While it runs it checks the CMS every few hours (Settings), never two checks at once.
  * Quit stops everything.
"""
from __future__ import annotations

import ctypes
import json
import os
import threading
import time
from pathlib import Path

from . import backup, browsers, matcher, search, theme, uninstall, winframe
from .version import VERSION

TITLE = "CMS Sync"
NIN_BALLOONUSERCLICK = 0x405      # Windows: the pop-up was clicked


def _static(name: str) -> str:
    from .server import STATIC
    return str(STATIC / name)


def _with_dot(img):
    from PIL import ImageDraw
    out = img.copy()
    w = out.width
    d = ImageDraw.Draw(out)
    d.ellipse((w * 0.58, 0, w - 1, w * 0.42), fill=theme.RED, outline=theme.WHITE, width=max(1, w // 24))
    return out


class DesktopApp:
    def __init__(self, server_mod, port: int, info_file: Path, start_hidden: bool, check_on_open: bool):
        self.srv = server_mod
        self.settings = server_mod.settings
        self.syncer = server_mod.syncer
        self.port = port
        self.url = f"http://127.0.0.1:{port}/"
        self.info_file = info_file
        self.start_hidden = start_hidden
        self.check_on_open = check_on_open
        self.started = time.time()
        self.window = None
        self.icon = None
        self._tray_images = None                # (plain, with the red dot)
        self._hicons: dict = {}
        self._drag_ready = False
        self.visible = False                    # is the app window on screen?
        self._hwnd = 0
        self.uvicorn = None
        self.quitting = False
        self._broken = False                    # the window opened, but WebView2 in it didn't start
        self._stop = threading.Event()
        self._told_gone = False
        self._popup_go = ""
        self._search = search.Watcher(self.srv.semesters)      # keeps the text of your files ready for Search
        self._check_lock = threading.Lock()     # one check at a time, from any button or timer

    # ------------------------------------------------------------ start

    def run(self):
        """Blocks until Quit."""
        if os.name == "nt":     # own taskbar button/icon instead of being grouped as "Python"
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GUC.CMSSync")  # type: ignore[attr-defined]
            except Exception:
                pass
        self._start_server()
        self.info_file.write_text(json.dumps({"port": self.port, "pid": os.getpid(), "token": self.srv.TOKEN}))
        self.srv.hooks.update(quit=self.quit, show=self.show, check=lambda: self.check_now(quiet=True))
        self.syncer.on_finished = self._on_check_finished     # any check: button, tray, timer, daily task
        self._start_tray()
        threading.Thread(target=self._scheduler, daemon=True).start()
        threading.Thread(target=self._watch_visits, daemon=True).start()
        self._search.start()
        print(f"CMS Sync is running at {self.url}")

        if self.settings["browser"] == "app" and self._start_window():
            return                              # webview.start() returned: the app is quitting
        if not self.start_hidden:
            self._open_in_browser()
        while not self._stop.wait(0.5):         # browser mode: the tray keeps the app alive
            pass

    def _watch_visits(self):
        """Is the app window in front of you right now? (That's what counts as being here.)"""
        while os.name == "nt" and not self._stop.wait(1):
            if not self.visible or not self._hwnd:
                continue
            if ctypes.windll.user32.GetForegroundWindow() == self._hwnd:
                self.srv.in_front()
            else:
                self.srv.not_in_front()

    def _start_server(self):
        import uvicorn
        cfg = uvicorn.Config(self.srv.app, host="127.0.0.1", port=self.port, log_level="warning")
        self.uvicorn = uvicorn.Server(cfg)
        threading.Thread(target=self.uvicorn.run, daemon=True).start()
        for _ in range(100):                    # wait until it answers (max ~10 s)
            if self.uvicorn.started:
                return
            time.sleep(0.1)

    def _start_window(self) -> bool:
        """False: there's no app window, so the dashboard opens in the browser and says why."""
        # looked up before pywebview does: without WebView2 it would open an old Internet Explorer window, where the page doesn't work
        if not browsers.webview2():
            return self._no_window("Microsoft Edge WebView2 isn't installed")
        try:
            import webview
            from webview.platforms import winforms
            if not winforms.is_chromium:
                return self._no_window("pywebview can't use this WebView2")
            self._watch_webview2(winforms.Chromium.EdgeChrome)
        except Exception as e:
            return self._no_window(f"{type(e).__name__}: {e}")
        w, h = 1280, 860
        try:                                    # fit small / scaled screens (e.g. 1280x720 at 150 %)
            scr = webview.screens[0]
            w, h = min(w, int(scr.width * 0.9)), min(h, int(scr.height * 0.85))
        except Exception:
            pass
        buttons = winframe.Buttons(self._on_closing)
        self.window = webview.create_window(TITLE, self.url, width=w, height=h, min_size=(760, 520),
                                            hidden=self.start_hidden, frameless=True, easy_drag=False,
                                            js_api=buttons,
                                            background_color=theme.background(self.settings["theme"]))
        self.window.events.closing += self._on_closing
        buttons._window = self.window
        self.window.events.shown += self._set_window_icons
        self.window.events.shown += self._set_window_frame
        self.window.events.loaded += self._allow_drag
        self.visible = not self.start_hidden
        self.srv.visit["window"] = True
        try:
            webview.start(icon=_static("icon.ico"), private_mode=False,
                          storage_path=str(self.info_file.parent / "webview"))
        except Exception as e:
            return self._no_window(f"{type(e).__name__}: {e}")
        return not self._broken or self.quitting or self._no_window("WebView2 didn't start")

    def _no_window(self, why: str) -> bool:
        print(f"[desktop] no app window ({why}); using the browser")
        self.window = None
        self._hwnd = 0
        self.visible = self.srv.visit["window"] = False
        self.srv.no_window["on"] = True             # the page's banner
        return False

    def _watch_webview2(self, view):
        """pywebview only logs it when WebView2 can't start, and leaves an empty window. Close that one instead."""
        ready = view.on_webview_ready

        def on_webview_ready(this, sender, args):
            if not args.IsSuccess and not self._broken:
                self._broken = True
                threading.Thread(target=self.window.destroy, daemon=True).start()       # not from inside its own event
            return ready(this, sender, args)
        view.on_webview_ready = on_webview_ready

    def _set_window_frame(self):
        try:
            winframe.setup(self.window)
        except Exception as e:
            print(f"[desktop] couldn't set up the window frame: {e}")

    def _allow_drag(self):
        if self._drag_ready:
            return                              # the reload it causes loads the page again
        self._drag_ready = True
        try:
            winframe.allow_drag_region(self.window)
        except Exception as e:
            print(f"[desktop] the top bar can't drag the window: {e}")

    def _set_window_icons(self):
        """The logo's S on its tile, as the window's small icon (Alt+Tab thumbnails) and its big one (taskbar).
        Set explicitly, each at the size this screen's scaling needs."""
        if os.name != "nt" or self.window is None or self.window.native is None:
            return
        try:
            from ctypes import wintypes
            u = ctypes.windll.user32
            u.LoadImageW.restype = wintypes.HANDLE
            u.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                                     ctypes.c_int, ctypes.c_int, wintypes.UINT]
            u.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            hwnd = self._hwnd = self.window.native.Handle.ToInt64()
            dpi = u.GetDpiForWindow(wintypes.HWND(hwnd)) or 96
            for which, metric in ((0, 49), (1, 11)):         # SMALL, BIG
                size = u.GetSystemMetricsForDpi(metric, dpi)
                if (which, size) not in self._hicons:       # kept: Windows uses the handle, not a copy
                    self._hicons[(which, size)] = u.LoadImageW(None, _static("icon.ico"), 1, size, size, 0x10)
                u.SendMessageW(hwnd, 0x80, which, self._hicons[(which, size)])              # WM_SETICON
        except Exception as e:
            print(f"[desktop] couldn't set the window icons: {e}")

    def _start_tray(self):
        try:
            import pystray
            from PIL import Image
        except Exception as e:
            print(f"[desktop] tray icon unavailable: {e}")
            return
        img = Image.open(_static("icon-mini.ico"))
        img.size = (48, 48)                     # the mini icon (sync arrows)
        img.load()
        img = img.convert("RGBA")
        self._tray_images = (img, _with_dot(img))
        M = pystray.MenuItem
        menu = pystray.Menu(
            M("Open CMS Sync", lambda: self.show(), default=True),     # default = double-click
            M("Check now", lambda: threading.Thread(target=self.check_now, daemon=True).start()),
            M(lambda _: "Resume automatic checks" if self.settings["auto_checks_paused"]
              else "Pause automatic checks", lambda: self.toggle_pause()),
            pystray.Menu.SEPARATOR,
            M("Quit", lambda: self.quit()),
        )
        self.icon = pystray.Icon("CMSSync", img, f"{TITLE} {VERSION}", menu)
        self._popup_clicks()
        threading.Thread(target=self.icon.run, daemon=True).start()

    # ------------------------------------------------------------ window / tray actions

    def _popup_clicks(self):
        """A click on a Windows pop-up opens the app, on the files it's about. pystray doesn't pass that click on."""
        try:
            from pystray._util import win32
            handlers = self.icon._message_handlers
            before = handlers[win32.WM_NOTIFY]

            def on_message(wparam, lparam):
                if lparam == NIN_BALLOONUSERCLICK:
                    threading.Thread(target=self.show, args=(self._popup_go,), daemon=True).start()
                    return None
                return before(wparam, lparam)
            handlers[win32.WM_NOTIFY] = on_message
        except Exception as e:                  # then the pop-up only tells you
            print(f"[desktop] pop-ups can't be clicked: {e}")

    def notify(self, message: str, title: str = TITLE, go: str = ""):
        """go="found": a click shows what the last check found."""
        self._popup_go = go
        try:
            if self.icon is not None:
                self.icon.notify(message, title)
                return
        except Exception:
            pass
        from . import winsched
        winsched.notify(title, message)

    def set_dot(self, on: bool):
        """Red dot on the tray icon: the last check found something you haven't looked at."""
        if self.icon is not None and self._tray_images:
            try:
                self.icon.icon = self._tray_images[1 if on else 0]
            except Exception:
                pass

    def _on_check_finished(self, summary: dict):
        if not self.visible and any(summary.get(k) for k in ("new", "updated", "review", "fresh", "found")):
            self.set_dot(True)

    def _on_closing(self):
        if self.quitting or self._broken:
            return True
        if uninstall.done["removed"]:           # not from inside this event: quit() closes the window itself
            threading.Thread(target=self.quit, daemon=True).start()
            return False
        self.set_dot(False)                     # you've had the window open: seen
        self.srv.end_visit()
        self.visible = False
        self.window.hide()                      # keep running in the tray
        if not self.settings["tray_hint_shown"]:
            self.settings["tray_hint_shown"] = True
            self.notify("Still running in the tray. Right-click the icon near the clock to quit.")
        return False                            # cancel the close

    def show(self, go: str = ""):
        """Open / bring to front (tray, double-click, a pop-up, or starting the app a second time).
        go="found": on the files of the last check."""
        self.set_dot(False)
        if self.settings["browser"] == "app" and self.window is not None and not self._broken:
            self.window.show()
            self.visible = True
            try:
                winframe.bring_to_front(self.window)
            except Exception as e:
                print(f"[desktop] couldn't raise the window: {e}")
            self._set_window_icons()
            self._set_window_frame()
            if go == "found":
                try:
                    self.window.evaluate_js("showFound()")
                except Exception as e:
                    print(f"[desktop] couldn't show the new files: {e}")
            return
        self._open_in_browser(go)

    def _open_in_browser(self, go: str = ""):
        choice = self.settings["browser"]
        browsers.open_url(self.url + ("#found" if go == "found" else ""), "default" if choice == "app" else choice)

    def toggle_pause(self):
        self.settings["auto_checks_paused"] = not self.settings["auto_checks_paused"]
        if self.icon is not None:
            self.icon.update_menu()
        self.notify("Automatic checks paused. Check now still works." if self.settings["auto_checks_paused"]
                    else "Automatic checks resumed.")

    # ------------------------------------------------------------ checks

    def _ready(self) -> str | None:
        if not self.srv._logged_in():
            return "Log in first (Settings)."
        if not self.settings["root_folder"]:
            return "Choose your main folder first (Settings)."
        if self.settings.sem()["archived"]:
            return f"{self.settings.sem_name()} is archived. Start a new semester, or make it active again (Settings)."
        if self.syncer.folder_gone():
            return f"{self.settings['root_folder']} wasn't found. Did you rename or move it? Checks are paused."
        return None

    def check_now(self, quiet: bool = False, automatic: bool = False):
        """Run one check and say what it found. Never two at once."""
        problem = self._ready()
        if problem:
            if not automatic:
                self.notify(problem)
                self.show()
            return
        # the tray/timer lock, plus the engine's own lock (the dashboard's Check now uses that one)
        if not self._check_lock.acquire(blocking=False):
            if not (quiet or automatic):
                self.notify("A check is already running.")
            return
        try:
            if self.syncer.progress["running"]:
                if not (quiet or automatic):
                    self.notify("A check is already running.")
                return
            res = self.syncer.run()
        finally:
            self._check_lock.release()
        if res.get("busy"):                     # a bulk download got there first
            if not (quiet or automatic):
                self.notify("A check or download is already running.")
            return
        if res.get("error"):
            self.notify(res["error"][:200], "CMS Sync: check failed")
            return
        if res["found"] and (self.settings["notify_new"] or not automatic):
            self.notify(res["text"][:250], "CMS Sync: " + res["counts"], go="found")
        elif not res["found"] and not quiet and not automatic:
            self.notify(res["text"][:250] + ".")

    def _due(self) -> bool:
        s = self.settings
        if not s["auto_check"] or s["auto_checks_paused"] or s.setting_up() or self._ready():
            return False
        hours = s["check_every_hours"]
        if not s["last_sync"]:                  # never checked yet: the first check is the student's call
            return False
        due = s["last_sync"] + hours * 3600
        if not (self.check_on_open and s["check_on_open"]):
            due = max(due, self.started + hours * 3600)     # "don't check when the app opens"
        return time.time() >= due

    def _daily_backup(self):
        problem = backup.daily_all(self.srv.semesters.settings)
        if problem:
            self.notify(problem[:200], "CMS Sync: today's backup failed")

    def _tell_folder_gone(self):
        """Once each time it disappears; the dashboard's banner helps you find it."""
        s = self.settings
        gone = bool(s["root_folder"]) and not s.sem()["archived"] and self.syncer.folder_gone()
        if gone and not self._told_gone:
            self.notify(f"{s['root_folder']} wasn't found. Did you rename or move it? Checks are paused.")
        self._told_gone = gone

    def _scheduler(self):
        s = self.settings
        self._daily_backup()                    # first: before anything below changes the database
        self._tell_folder_gone()
        if s["root_folder"] and Path(s["root_folder"]).is_dir() and not s.sem()["archived"]:
            self.syncer.replan_all()            # the naming rules may be newer than the last check
            self.syncer.rescan()                # follow files you moved while the app was closed
        for key in s["courses"] if not s.sem()["archived"] else ():
            self.syncer.find_deadlines(key)     # from the texts the last check stored: asks the CMS nothing
        if self.check_on_open and s["check_on_open"] and not s["auto_checks_paused"] and not s.setting_up() and not self._ready():
            time.sleep(2)
            self.check_now(quiet=True, automatic=True)
        while not self._stop.wait(60):
            self._daily_backup()                # does nothing when today's is there, or nothing changed
            self._tell_folder_gone()
            if self._due():
                self.check_now(quiet=True, automatic=True)

    # ------------------------------------------------------------ quit

    def quit(self):
        """Stop the server, the tray icon and the window; forget running.json."""
        if self.quitting:
            return
        self.quitting = True
        self.srv.end_visit()
        self._stop.set()
        self._search.stop()
        matcher.stop()
        try:
            self.info_file.unlink(missing_ok=True)
        except OSError:
            pass
        if self.uvicorn is not None:
            self.uvicorn.should_exit = True
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:
                pass
        if self.window is not None:
            try:
                self.window.destroy()
            except Exception:
                pass

        def hard_exit():            # a check or download thread must not keep the process alive
            time.sleep(3)
            os._exit(0)
        threading.Thread(target=hard_exit, daemon=True).start()
