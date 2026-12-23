# SPDX-License-Identifier: GPL-3.0-or-later
"""The one check for every path that comes from the page: is it really inside one of the app's folders?

From the student's point of view: the app shows, opens and selects files in your own folders, and nothing else.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path


def inside(path, *folders) -> Path | None:
    """The real path (".." and links followed), if it's one of these folders or in one of them. Otherwise None."""
    text = str(path or "")
    roots = [str(f) for f in folders if f and os.path.isabs(str(f))]
    if not roots or not os.path.isabs(text) or "\0" in text:
        return None
    try:
        real = [os.path.realpath(r) for r in roots]
        # a network or device path: only looking at it would already contact that computer
        if text.replace("/", "\\").startswith("\\\\") and not any(
                os.path.normcase(text).startswith(os.path.normcase(r)) for r in roots + real):
            return None
        full = os.path.realpath(text)
        for root in real:
            if full == root:
                return Path(root)
            if full.startswith(root.rstrip("\\/") + os.sep):
                return Path(full)
    except (OSError, ValueError):
        pass
    return None


def reveal(p: Path):
    """Show a file in its folder, selected. Asks Windows directly: there's no command line a file name could change."""
    shell, ole = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32")       # type: ignore[attr-defined]
    shell.ILCreateFromPathW.argtypes, shell.ILCreateFromPathW.restype = [ctypes.c_wchar_p], ctypes.c_void_p
    shell.ILFree.argtypes, shell.ILFree.restype = [ctypes.c_void_p], None
    shell.SHOpenFolderAndSelectItems.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint32]
    shell.SHOpenFolderAndSelectItems.restype = ctypes.c_long
    started = ole.CoInitializeEx(None, 2) >= 0
    item = shell.ILCreateFromPathW(str(p))
    try:
        if not item or shell.SHOpenFolderAndSelectItems(item, 0, None, 0) < 0:
            os.startfile(str(p.parent))         # type: ignore[attr-defined]      # at least its folder
    finally:
        if item:
            shell.ILFree(item)
        if started:
            ole.CoUninitialize()
