# SPDX-License-Identifier: GPL-3.0-or-later
"""PowerPoint, Word and Excel files in the preview panel.

From the student's point of view: you see the picture Windows shows for the file, and if Microsoft
Office is installed you can press "Preview as PDF" to read all of it inside the app. The PDF is kept in
%APPDATA%\\CMSSync\\preview-cache. Your own file is only read: Office works on a copy in that same folder.
"""
from __future__ import annotations

import ctypes
import hashlib
import io
import os
import re
import shutil
import threading
import uuid
import zipfile
from pathlib import Path

from .errors import Refused
from .store import app_dir

PROGRAMS = {**dict.fromkeys((".ppt", ".pptx", ".pps", ".ppsx"), "PowerPoint.Application"),
            **dict.fromkeys((".doc", ".docx", ".rtf"), "Word.Application"),
            **dict.fromkeys((".xls", ".xlsx"), "Excel.Application")}
WAIT = 180                      # seconds before we say Office isn't answering
CACHE_MAX = 500 * 1024 * 1024   # the oldest converted PDFs go first above this
# how many slides / pages Office wrote into the file, and what to call them
COUNT = {".pptx": ("Slides", "slides"), ".docx": ("Pages", "pages")}
_busy = threading.Lock()        # one conversion at a time


def busy() -> bool:
    """Is a file being converted now? (also when Office stopped answering)"""
    return _busy.locked()


def is_office(path: Path) -> bool:
    return path.suffix.lower() in PROGRAMS


def count(path: Path) -> tuple[int | None, str]:
    """(12, "slides") as Office wrote it into the file; (None, "") if it doesn't say."""
    tag, unit = COUNT.get(path.suffix.lower(), ("", ""))
    if tag:
        try:
            with zipfile.ZipFile(path) as z:
                m = re.search(rf"<{tag}>(\d{{1,5}})</{tag}>", z.read("docProps/app.xml").decode("utf-8", "replace"))
            if m and int(m[1]):
                return int(m[1]), unit
        except (OSError, KeyError, zipfile.BadZipFile):
            pass                        # no count: the panel just doesn't show one
    return None, ""


def can_convert(path: Path) -> bool:
    """Is the Office program for this file installed? (looks in the registry, starts nothing)"""
    prog = PROGRAMS.get(path.suffix.lower())
    if os.name != "nt" or not prog:
        return False
    import winreg
    try:
        clsid = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, prog + r"\CLSID")
        return bool(winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\LocalServer32"))
    except OSError:
        return False


def installed() -> dict[str, bool]:
    """{PowerPoint, Word, Excel: is it there?}"""
    return {name: can_convert(Path("x" + ext)) for name, ext in (("PowerPoint", ".pptx"), ("Word", ".docx"), ("Excel", ".xlsx"))}


# ---------------------------------------------------------------- converted PDFs

def cache_dir() -> Path:
    return app_dir() / "preview-cache"


def cached_pdf(path: Path, at: Path | None = None) -> Path:
    """Where the PDF of this version of the file is kept (a changed file gets a new one).
    at: where the file is now, if `path` is where it was before you moved the folder."""
    st = (at or path).stat()
    who = hashlib.sha256(os.path.normcase(str(path)).encode()).hexdigest()[:16]
    return cache_dir() / f"{who}-{st.st_size:x}-{st.st_mtime_ns:x}.pdf"


def moved(was: Path, now: Path):
    """A file is somewhere else now: its PDF stays usable, so it isn't converted again."""
    try:
        if is_office(now) and now.is_file():
            a, b = cached_pdf(was, now), cached_pdf(now)
            if a.is_file():
                os.replace(a, b)
    except OSError:
        pass


def convert(path: Path) -> Path:
    """Make (or reuse) the PDF. Raises RuntimeError with a message for the student."""
    out = cached_pdf(path)
    if out.is_file():
        return out
    if not can_convert(path):
        raise Refused("Microsoft Office isn't installed, so this file can't be shown as a PDF. Open still works with any program that can read it.")
    if not _busy.acquire(blocking=False):
        raise Refused("Another file is being converted. Try again in a moment.")
    out.parent.mkdir(parents=True, exist_ok=True)
    for f in out.parent.glob("work-*"):         # left behind if the app was closed while Office worked
        try:
            f.unlink()
        except OSError:
            pass
    work = out.parent / f"work-{uuid.uuid4().hex[:8]}{path.suffix.lower()}"
    made = work.with_suffix(".pdf")
    result: dict = {}

    def job():
        try:
            shutil.copyfile(path, work)         # Office puts lock files next to what it opens: not in your folder
            _run_office(work, made)
            made.replace(out)
            _tidy(out)
        except Exception as e:
            result["error"] = e
        finally:
            for f in (work, made):
                try:
                    f.unlink(missing_ok=True)
                except OSError:
                    pass
            _busy.release()                     # only when Office is really done

    t = threading.Thread(target=job, daemon=True)
    t.start()
    t.join(WAIT)
    if t.is_alive():
        raise Refused("Office isn't answering. If it shows a message, close it and try again.")
    if "error" in result or not out.is_file():
        print(f"[office] {path.name}: {result.get('error')}")
        raise Refused("Office couldn't convert this file. Press Open to see it in Office.")
    return out


def _run_office(src: Path, pdf: Path):
    """Start PowerPoint / Word / Excel unseen, save as PDF, close it. Macros are switched off."""
    import clr  # noqa: F401  (pythonnet; it comes with pywebview)
    import System
    from System.Reflection import BindingFlags
    from System.Threading import ApartmentState, Thread, ThreadStart

    def member(obj, name, how, *args):
        vals = System.Array[System.Object](len(args))
        for i, a in enumerate(args):
            vals[i] = (System.Boolean(a) if isinstance(a, bool) else System.Int32(a) if isinstance(a, int)
                       else System.String(a))
        return obj.GetType().InvokeMember(name, how, None, obj, vals)

    def get(obj, name): return member(obj, name, BindingFlags.GetProperty)
    def put(obj, name, value): member(obj, name, BindingFlags.SetProperty, value)
    def call(obj, name, *args): return member(obj, name, BindingFlags.InvokeMethod, *args)

    powerpoint, excel = (PROGRAMS[src.suffix.lower()].startswith(x) for x in ("PowerPoint", "Excel"))
    failed: list = []

    def work():
        app = doc = None
        was = {}
        try:
            app = System.Activator.CreateInstance(System.Type.GetTypeFromProgID(PROGRAMS[src.suffix.lower()]))
            was = {k: int(get(app, k)) for k in ("AutomationSecurity", "DisplayAlerts")}
            put(app, "AutomationSecurity", 3)                       # no macros
            if powerpoint:
                put(app, "DisplayAlerts", 1)                        # none
                doc = call(get(app, "Presentations"), "Open", str(src), -1, 0, 0)   # read-only, no window
                call(doc, "SaveAs", str(pdf), 32)
            elif excel:
                put(app, "DisplayAlerts", False)
                doc = call(get(app, "Workbooks"), "Open", str(src), 0, True, 5, "-")            # links not updated, read-only; "-" as for Word
                call(doc, "ExportAsFixedFormat", 0, str(pdf))
            else:
                put(app, "DisplayAlerts", 0)
                doc = call(get(app, "Documents"), "Open", str(src), False, True, False, "-")   # read-only; "-": fail, don't ask, if it has a password
                call(doc, "ExportAsFixedFormat", str(pdf), 17)
        except Exception as e:
            failed.append(getattr(e, "InnerException", None) or e)
        finally:
            try:
                if doc is not None:
                    call(doc, "Close") if powerpoint else call(doc, "Close", False if excel else 0)     # 0: don't save
                # PowerPoint has one instance for everybody: leave it alone if you have something open in it
                if app is not None and powerpoint and get(get(app, "Presentations"), "Count"):
                    for k, v in was.items():
                        put(app, k, v)
                elif app is not None:
                    call(app, "Quit")
            except Exception as e:
                print(f"[office] closing: {e}")
            for o in (doc, app):
                if o is not None:
                    System.Runtime.InteropServices.Marshal.FinalReleaseComObject(o)

    t = Thread(ThreadStart(work))
    t.SetApartmentState(ApartmentState.STA)                         # what Office expects
    t.IsBackground = True
    t.Start()
    t.Join()
    if failed:
        raise RuntimeError(str(failed[0]))       # Office's own words: only for the log


def _tidy(new: Path):
    """Drop PDFs of older versions of the same file, and the oldest ones when the cache gets big."""
    who = new.name.split("-")[0]
    pdfs = sorted(cache_dir().glob("*-*-*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)
    total = 0
    for p in pdfs:
        total += p.stat().st_size
        if p != new and (p.name.startswith(who + "-") or total > CACHE_MAX):
            try:
                p.unlink()
            except OSError:
                pass


# ---------------------------------------------------------------- the picture Windows shows

def thumbnail(path: Path, size: int = 640) -> bytes | None:
    """The first page / slide as Explorer shows it, as a PNG. None if Windows has no picture for it."""
    if os.name != "nt":
        return None
    box: list = []

    def job():
        try:
            box.append(_shell_thumbnail(str(path), size))
        except Exception as e:
            print(f"[office] no thumbnail for {path.name}: {e}")
    t = threading.Thread(target=job, daemon=True)
    t.start()
    t.join(10)
    return box[0] if box else None


def _shell_thumbnail(path: str, size: int) -> bytes | None:
    from ctypes import wintypes as w
    from PIL import Image

    class SIZE(ctypes.Structure):
        _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]

    class BITMAP(ctypes.Structure):
        _fields_ = [("type", w.LONG), ("width", w.LONG), ("height", w.LONG), ("row", w.LONG),
                    ("planes", w.WORD), ("bits", w.WORD), ("data", ctypes.c_void_p)]

    class HEAD(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("width", w.LONG), ("height", w.LONG), ("planes", w.WORD),
                    ("bits", w.WORD), ("rest", w.DWORD * 6)]

    ole, shell = ctypes.WinDLL("ole32"), ctypes.WinDLL("shell32")
    user, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    gdi.GetObjectW.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p]
    gdi.DeleteObject.argtypes = [w.HANDLE]
    gdi.GetDIBits.argtypes = [w.HDC, w.HBITMAP, w.UINT, w.UINT, ctypes.c_void_p, ctypes.c_void_p, w.UINT]
    user.GetDC.restype, user.GetDC.argtypes = w.HDC, [w.HWND]
    user.ReleaseDC.argtypes = [w.HWND, w.HDC]
    shell.SHCreateItemFromParsingName.argtypes = [w.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]

    ole.CoInitializeEx(None, 2)
    item, hbmp = ctypes.c_void_p(), w.HBITMAP()
    try:
        iid = (ctypes.c_ubyte * 16).from_buffer_copy(        # IShellItemImageFactory
            uuid.UUID("bcc18b79-ba16-442f-80c4-8a59c30c463b").bytes_le)
        if shell.SHCreateItemFromParsingName(path, None, iid, ctypes.byref(item)) != 0:
            return None
        table = ctypes.cast(ctypes.cast(item, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        get_image = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, SIZE, ctypes.c_int,
                                       ctypes.POINTER(w.HBITMAP))(table[3])
        if get_image(item, SIZE(size, size), 0x8 | 0x1, ctypes.byref(hbmp)) != 0:    # a real picture, not the icon
            return None
        bm = BITMAP()
        gdi.GetObjectW(hbmp, ctypes.sizeof(bm), ctypes.byref(bm))
        head = HEAD(40, bm.width, -bm.height, 1, 32)
        buf = ctypes.create_string_buffer(bm.width * bm.height * 4)
        dc = user.GetDC(None)
        gdi.GetDIBits(dc, hbmp, 0, bm.height, buf, ctypes.byref(head), 0)
        user.ReleaseDC(None, dc)
        out = io.BytesIO()
        Image.frombuffer("RGB", (bm.width, bm.height), buf, "raw", "BGRX", 0, 1).save(out, "PNG")
        return out.getvalue()
    finally:
        if hbmp:
            gdi.DeleteObject(hbmp)
        if item:
            release = ctypes.cast(ctypes.cast(item, ctypes.POINTER(ctypes.c_void_p))[0],
                                  ctypes.POINTER(ctypes.c_void_p))[2]
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(release)(item)
        ole.CoUninitialize()
