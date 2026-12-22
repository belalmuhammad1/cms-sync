# SPDX-License-Identifier: GPL-3.0-or-later
"""The app window without the Windows title bar (the dashboard draws its own).

From the student's point of view: the window still drags by the top bar, resizes from its
edges, snaps to the side of the screen, maximises without covering the taskbar, and the
close button hides it to the tray.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes


def _on_ui(form, fn):
    """Window changes must happen on the window's own thread."""
    from System import Action  # pythonnet: already loaded by pywebview
    form.BeginInvoke(Action(fn))


def _fit_maximised(form):
    """A window without a title bar would cover the taskbar when maximised: stop at the work area."""
    from System.Drawing import Rectangle
    from System.Windows.Forms import FormWindowState, Screen
    if form.WindowState != FormWindowState.Normal:
        return
    s = Screen.FromControl(form)
    area, full = s.WorkingArea, s.Bounds
    height = area.Height - (1 if area.Height == full.Height else 0)     # 1 px lets a hidden taskbar pop up
    form.MaximizedBounds = Rectangle(area.X - full.X, area.Y - full.Y, area.Width, height)


_kept: set = set()


def _keep_size(form):
    """WinForms thinks this window has no border, so each restore from minimised or maximised would
    shrink it by the border's width. Remember the real size and put it back."""
    from System.Windows.Forms import FormWindowState
    hwnd = wintypes.HWND(form.Handle.ToInt64())
    if hwnd.value in _kept:
        return
    _kept.add(hwnd.value)
    u = ctypes.windll.user32
    size, was_normal = [None], [True]

    def current():
        r = wintypes.RECT()
        u.GetWindowRect(hwnd, ctypes.byref(r))
        return r.right - r.left, r.bottom - r.top

    def put_back():
        if size[0] and form.WindowState == FormWindowState.Normal:
            u.SetWindowPos(hwnd, None, 0, 0, size[0][0], size[0][1], 0x16)   # size only
        was_normal[0] = form.WindowState == FormWindowState.Normal

    def resized(sender, args):
        normal = form.WindowState == FormWindowState.Normal
        if not normal:
            was_normal[0] = False
        elif was_normal[0]:
            size[0] = current()                 # you resized or snapped it
        else:
            _on_ui(form, put_back)              # just restored: after WinForms has had its say

    size[0] = current() if form.WindowState == FormWindowState.Normal else None
    form.Resize += resized


def setup(window):
    """Give the frameless window back what Windows would: edges to resize, minimise, maximise,
    snap, round corners; and let the dashboard's top bar drag it."""
    form = window.native

    def apply():
        u = ctypes.windll.user32
        u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        u.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
        u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        hwnd = form.Handle.ToInt64()
        style = u.GetWindowLongPtrW(hwnd, -16)                       # GWL_STYLE
        wanted = style | 0x00040000 | 0x00020000 | 0x00010000 | 0x00080000  # sizing edges, min, max, menu
        if wanted != style:
            u.SetWindowLongPtrW(hwnd, -16, wanted)
            u.SetWindowPos(wintypes.HWND(hwnd), None, 0, 0, 0, 0, 0x37)   # same place, redo the frame
        corners = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 33, ctypes.byref(corners), 4)
        _keep_size(form)
        _fit_maximised(form)

    _on_ui(form, apply)


def bring_to_front(window) -> None:
    """Restore (to maximised, if it was) and raise above other windows. On the window's thread:
    setting TopMost from another thread can freeze the whole app."""
    form = window.native

    def apply():
        from System.Windows.Forms import FormWindowState
        if form.WindowState == FormWindowState.Minimized:
            ctypes.windll.user32.ShowWindow(wintypes.HWND(form.Handle.ToInt64()), 9)   # SW_RESTORE
        form.TopMost = True          # raise it even if Windows won't hand over keyboard focus
        form.TopMost = False
        form.Activate()

    _on_ui(form, apply)


def allow_drag_region(window) -> None:
    """Let CSS "app-region: drag" move the window (takes effect when the page next loads)."""
    form = window.native

    def apply():
        form.webview.CoreWebView2.Settings.IsNonClientRegionSupportEnabled = True
        form.webview.CoreWebView2.Reload()

    _on_ui(form, apply)


class Buttons:
    """What the dashboard's minimise / maximise / close buttons call."""

    def __init__(self, on_close):
        self._window = None
        self._on_close = on_close

    def minimize(self):
        self._window.minimize()

    def toggle_maximize(self):
        from System.Windows.Forms import FormWindowState
        form = self._window.native

        def apply():
            if form.WindowState == FormWindowState.Maximized:
                form.WindowState = FormWindowState.Normal
            else:
                _fit_maximised(form)
                form.WindowState = FormWindowState.Maximized

        _on_ui(form, apply)

    def close(self):
        self._on_close()            # same as Alt+F4: hide to the tray, keep running
