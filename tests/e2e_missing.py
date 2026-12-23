# SPDX-License-Identifier: GPL-3.0-or-later
"""What happens when something isn't on the PC. Runs on its own: no CMS, temp folders, pages in Edge without a window.
With a folder as argument it saves pictures.

1. Pillow's ImageMath (left out of the exe): nothing uses it, and the pictures, thumbnails and the tray icon work without it
2. WebView2 isn't installed: the browser opens instead, and the page says what to do
3. WebView2 is there but can't start: the same, and no empty window stays
4. Microsoft Office isn't installed: every place says so, with what still works
"""
import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
TMP = Path(os.path.realpath(tempfile.mkdtemp()))
os.environ["CMSSYNC_HOME"] = str(TMP / "appdata")
(TMP / "appdata").mkdir()
PICS = Path(sys.argv[1]) if len(sys.argv) > 1 else None

import requests  # noqa: E402
from tests.edge import Page  # noqa: E402
from cmssync import browsers, desktop, office, server, toolbox, version  # noqa: E402

ok = True


def check(label, cond, more=""):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label + ("" if cond else f"   {more}"), flush=True)


def child(code: str, seconds: int, **env) -> str:
    home = tempfile.mkdtemp(dir=TMP)
    try:
        r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(ROOT)!r})\n{code}"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=seconds, env={**os.environ, "CMSSYNC_HOME": home, "PYTHONIOENCODING": "utf-8", **env})
        return r.stdout + r.stderr
    except subprocess.TimeoutExpired as e:
        return f"TIMEOUT {e.stdout!r} {e.stderr!r}"


print("1) without Pillow's ImageMath")
import PIL  # noqa: E402
import check_build  # noqa: E402
packages = Path(PIL.__file__).parent.parent
users = [p for d in (ROOT / "cmssync", packages) for p in d.rglob("*.py") if p.name != "ImageMath.py" and "PyInstaller" not in p.parts and re.search(rb"ImageMath|_imagingmath", p.read_bytes())]
check("nothing in the app or its packages mentions it", not users, users)
check("the build leaves it out", all((ROOT / f).read_text(encoding="utf-8").count("--exclude-module PIL.ImageMath --exclude-module PIL._imagingmath") == 1 for f in ("build.bat", ".github/workflows/build.yml")))
check("and stops if it's in there after all", len(check_build.unwanted(["PIL.ImageMath", "PIL._imagingmath", "PIL\\_imagingmath.cp312-win_amd64.pyd", "_internal/PIL/_imagingmath.pyd"])) == 4
      and not check_build.unwanted(["PIL.Image", "PIL\\_imaging.cp312-win_amd64.pyd", "PIL/_imagingcms.pyd", "PIL.ImageMorph"]))
said = child("""
class Without:
    def find_spec(self, name, path=None, target=None):
        if name in ("PIL.ImageMath", "PIL._imagingmath"):
            raise ImportError("left out: " + name)
sys.meta_path.insert(0, Without())
import time
from pathlib import Path
from cmssync import server, desktop, office, winframe
import webview, pystray, os
app = desktop.DesktopApp(server, 0, Path(os.environ["CMSSYNC_HOME"]) / "running.json", True, False)
app._start_tray()
for _ in range(100):
    if getattr(app.icon, "_icon_handle", None): break
    time.sleep(0.1)
print("tray", bool(app.icon._icon_handle))
app.set_dot(True); time.sleep(0.3)
print("dot", app.icon.icon is app._tray_images[1])
png = office.thumbnail(server.STATIC / "brand" / "none.png") or b""
from PIL import Image
import io
f = Path(os.environ["CMSSYNC_HOME"]) / "a.png"; Image.new("RGB", (400, 300), "red").save(f)
got = office.thumbnail(f)
print("thumb", got is None or got.startswith(b"\\x89PNG"))
print("loaded", [n for n in sys.modules if "ImageMath" in n or "imagingmath" in n])
app.icon.stop(); sys.stdout.flush(); os._exit(0)
""", 60)
check("the tray icon, its red dot, and thumbnails work without it", all(x in said for x in ("tray True", "dot True", "thumb True", "loaded []")), said[-1500:])

print("2) WebView2 isn't installed")
import winreg  # noqa: E402


class Registry:
    """winreg, where only these entries exist: {(hive, path): version}"""
    HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE = winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE
    def __init__(self, has): self.has = has
    def QueryValueEx(self, k, name): return k, 1
    @contextlib.contextmanager
    def OpenKey(self, hive, path):
        if (hive, path) not in self.has:
            raise FileNotFoundError(path)
        yield self.has[hive, path]


def looked(has):
    sys.modules["winreg"] = Registry(has)
    try:
        return browsers.webview2()
    finally:
        sys.modules["winreg"] = winreg


where = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
pc, me = (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + where), (winreg.HKEY_CURRENT_USER, "SOFTWARE\\" + where)
check("found: installed for the PC or only for you", looked({pc: "143.0.1.2"}) == "143.0.1.2" and looked({me: "120.0.0.0"}) == "120.0.0.0")
check("not found: nothing there, removed, nonsense, or too old", [looked(x) for x in ({}, {pc: "0.0.0.0"}, {pc: ""}, {pc: "85.0.1.2"})] == [""] * 4)

sem = TMP / "Semester 5" / "Engines"
sem.mkdir(parents=True)
docs = TMP / "Documents"
docs.mkdir()
toolbox.documents = lambda: docs
s, db = server.settings, server.db
s["root_folder"], s["setup"], s["seen_version"], s["username"] = str(sem.parent), "done", version.VERSION, "student.test"
s["courses"] = {"1-1": {"code": "ENGR501", "name": "Engines", "folder": "Engines", "enabled": True}}
server._logged_in = lambda: True
server.syncer.client_factory = lambda: (_ for _ in ()).throw(RuntimeError("no CMS in this test"))
s["check_on_open"] = False


def add(cid, title, name, xml=""):
    f = sem / name
    if name.endswith(".pdf"):
        from pypdf import PdfWriter
        w = PdfWriter(); w.add_blank_page(300, 200); w.write(f)
    else:
        with zipfile.ZipFile(f, "w") as z:
            z.writestr("docProps/app.xml", f"<Properties>{xml}</Properties>")
    db.upsert_item({"content_id": cid, "course_key": "1-1", "title": title, "category": "Lecture slides", "week": "Week 1", "ext": f.suffix, "status": "have", "local_path": str(f), "first_seen": time.time()})


add("p1", "Lecture 1", "Lecture 1.pptx", "<Slides>24</Slides>"); add("w1", "Sheet 1", "Sheet 1.docx", "<Pages>3</Pages>")
add("x1", "Tutorial 1", "Tutorial 1.xlsx"); add("d1", "Lecture 2", "Lecture 2.pdf")
opened, log = [], io.StringIO()
browsers.open_url = lambda url, choice="default": opened.append((url, choice))
desktop.DesktopApp._start_tray = lambda self: None
real_version, browsers.webview2 = browsers.webview2, lambda: ""
office.can_convert = lambda p: False
import socket  # noqa: E402
with socket.socket() as x:
    x.bind(("127.0.0.1", 0))
    port = x.getsockname()[1]
app = desktop.DesktopApp(server, port, TMP / "appdata" / "running.json", False, False)
URL, H = f"http://127.0.0.1:{port}/", {"X-Token": server.TOKEN}
threading.Thread(target=app.run, daemon=True).start()
end = time.time() + 20
while not opened and time.time() < end:
    time.sleep(0.1)
check("the browser opens by itself, with your default browser", opened == [(URL, "default")], opened)
check("pywebview isn't even loaded (it would open an Internet Explorer window)", "webview" not in sys.modules)
app.show()
check("Open in the tray opens the browser too", len(opened) == 2 and not app.visible and not server.visit["window"])
app.start_hidden = True
state = lambda: requests.get(URL + "api/state", headers=H, timeout=20).json()
check("the page knows", state()["no_window"] is True)
P = Page(URL, height=1000)
TEXT = "The app window needs Microsoft Edge WebView2. Install it from Microsoft, then restart CMS Sync."
P.until("document.querySelector('#wvBox .btn')")
check("the banner says what to do", P.js("document.querySelector('#wvBox span').innerText") == TEXT)
P.js("window.went = []; window.open = (...a) => { went.push(a); }; document.querySelector('#wvBox button').click()")
check("its button goes to Microsoft's page, nothing else happens", P.js("went.map(x => x[0]).join()") == "https://developer.microsoft.com/microsoft-edge/webview2/" and P.js("went[0][2]") == "noopener,noreferrer")
if PICS:
    time.sleep(0.5); P.shot(PICS / "missing-1-webview2.png")
requests.post(URL + "api/settings", json={"browser": "default"}, headers=H, timeout=20)
P.js("load()"); P.until("!document.querySelector('#wvBox .btn')")
check("no banner for someone who chose the browser", state()["no_window"] is False)
code = "".join((ROOT / f).read_text(encoding="utf-8") for f in ("cmssync/browsers.py", "cmssync/desktop.py"))
check("the app never downloads or installs WebView2", not re.search(r"https?://(?!127\.0\.0\.1)|urlretrieve|msiexec|Bootstrapper", code))

print("3) WebView2 can't start")
if real_version():
    empty = TMP / "no runtime"
    empty.mkdir()
    said = child("""
import os, threading, time
from pathlib import Path
from cmssync import browsers, desktop, server
server.settings["setup"], server.settings["check_on_open"] = "done", False
opened = []
browsers.open_url = lambda url, choice="default": opened.append(url)
desktop.DesktopApp._start_tray = lambda self: None
app = desktop.DesktopApp(server, 0, Path(os.environ["CMSSYNC_HOME"]) / "running.json", True, False)
def watch():
    end = time.time() + 45
    while not server.no_window["on"] and time.time() < end: time.sleep(0.1)
    print("noticed", server.no_window["on"], "window gone", app.window is None, "hidden: nothing opens", opened == [])
    app.show()
    print("browser", len(opened), "still running", not app.quitting)
    sys.stdout.flush(); os._exit(0)
threading.Thread(target=watch, daemon=True).start()
app.run()
print("run() ended")
""", 90, WEBVIEW2_BROWSER_EXECUTABLE_FOLDER=str(empty))
    check("noticed, the empty window is closed, the browser takes over, the app stays", "noticed True window gone True hidden: nothing opens True" in said and "browser 1 still running True" in said and "run() ended" not in said, said[-2500:])
else:
    print("     (WebView2 isn't on this PC, so it can't fail to start)")

print("4) Microsoft Office isn't installed")
check("the page knows", state()["office"] == {"PowerPoint": False, "Word": False, "Excel": False})
P.js("showTab('files')")
for cid, prog in (("p1", "PowerPoint"), ("w1", "Word"), ("x1", "Excel")):
    P.js(f"openPreview('{cid}')")
    P.until(f"prevId === '{cid}' && document.querySelector('#pview .btn')")
    note = P.js("document.querySelector('#pview').innerText + document.querySelector('#pnote').innerText")
    check(f"{prog} file: what it needs, and Open", note.count("without Microsoft Office") == 1 and note.count("Open\n") + note.endswith("Open") == 1 and "Preview as PDF" not in note, note)
if PICS:
    time.sleep(0.5); P.shot(PICS / "missing-2-office-file.png")
P.js("openPreview('d1')"); P.until("prevId === 'd1'")
P.js("openPair('d1', 'p1')"); P.until("document.querySelector('#psview')?.innerText.includes('Microsoft')")
side = P.js("document.querySelector('#psview').innerText")
check("side by side: the same, with Open", "needs Microsoft PowerPoint" in side and "Open" in side, side)
r = requests.post(URL + "api/items/p1/convert", json={}, headers=H, timeout=20)
check("asking for the PDF anyway: a plain line", "isn't installed" in r.json()["error"] and "Open still works" in r.json()["error"], r.text)
P.js("closeSide()"); P.js("showTab('toolbox')"); P.until("typeof T !== 'undefined' && T")
P.js("toolSet(p => { p.tools.clear(); p.tools.add('pdf'); p.tools.add('text'); })")
P.until("document.querySelector('#t-toolbox [data-office]')")
line = P.js("document.querySelector('#t-toolbox [data-office]').innerText")
check(f"AI toolbox: {line}", line.startswith("3 ") and "need Microsoft Office" in line and "upload folder" in line)
P.js("showTab('search')"); P.until("document.querySelector('#sqState')?.innerText.includes('Office')", 60)
check("Search: why those files aren't in it", "need Microsoft Office; PDFs are searched without it" in P.js("document.querySelector('#sqState').innerText"), P.js("document.querySelector('#sqState').innerText"))
office.can_convert = lambda p: True
P.js("load()"); P.js("showTab('files')"); P.js("openPreview('d1')"); P.js("openPreview('p1')"); P.until("document.querySelector('#pnote')?.innerText.includes('Preview as PDF')")
check("with Office: Preview as PDF, and no such line", "needs Microsoft" not in P.js("document.querySelector('#pnote').innerText"))
P.js("openHelpAt('needs')"); P.until("document.querySelector('#help-needs')")
text = P.js("document.querySelector('#help-needs').innerText")
check("Help: What CMS Sync needs", all(x in text for x in ("Windows 10 or 11, 64-bit", "WebView2", "Office is optional", "don't need Python")), text)
readme = (ROOT / "README.md").read_text(encoding="utf-8")
check("README: the same", all(x in readme for x in ("## What CMS Sync needs", "Windows 10 or 11, 64-bit", "WebView2", "Office is optional", "No Python needed")))
if PICS:
    time.sleep(0.5); P.shot(PICS / "missing-4-help.png")
check("no errors in the page", not P.errors, P.errors)

P.close()
print("\nALL GOOD" if ok else "\nSOME CHECKS FAILED")
sys.stdout.flush()
os._exit(0 if ok else 1)
