# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings > "Remove CMS Sync from this PC", in the real page (Edge without a window): start tests/fake_cms.py 9100 first.
A temporary APPDATA, temporary Desktop / Start menu / Startup folders, a test keyring and a pretend Task Scheduler:
nothing of the real Windows is changed. With a folder as argument it saves pictures."""
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp())
os.environ.pop("CMSSYNC_HOME", None)
os.environ["APPDATA"] = str(TMP / "Roaming")
(TMP / "Roaming").mkdir()
PICS = Path(sys.argv[1]) if len(sys.argv) > 1 else None

import keyring  # noqa: E402
import keyring.backend  # noqa: E402
import requests  # noqa: E402
import uvicorn  # noqa: E402


class TestRing(keyring.backend.KeyringBackend):
    priority = 1
    kept: dict = {}
    def set_password(self, service, user, pw): self.kept[service, user] = pw
    def get_password(self, service, user): return self.kept.get((service, user))
    def delete_password(self, service, user): self.kept.pop((service, user), None)


keyring.set_keyring(TestRing())
from tests.fake_cms import BASE, PASS, USER  # noqa: E402
from tests.edge import Page  # noqa: E402
from cmssync import desktop, server, shortcuts, toolbox, uninstall, version, winsched  # noqa: E402
from cmssync.store import app_dir  # noqa: E402
ok = True


def check(label, cond, more=""):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label + ("" if cond else f"   {more}"), flush=True)


DATA = TMP / "Roaming" / "CMSSync"
places = {w: TMP / "Windows" / w for w in ("desktop", "startmenu", "startup")}
for f in places.values():
    f.mkdir(parents=True)
    (f / "Another app.lnk").write_bytes(b"not ours")
shortcuts.folder = places.get
tasks, asked = set(), []


def schtasks(cmd, **kw):
    asked.append(cmd)
    name = cmd[cmd.index("/TN") + 1]
    if cmd[1] == "/Create":
        tasks.add(name)
    found = name in tasks
    if cmd[1] == "/Delete":
        tasks.discard(name)
    return SimpleNamespace(returncode=0 if found else 1, stdout="", stderr="")


winsched.subprocess = SimpleNamespace(run=schtasks)
docs = TMP / "Documents"
docs.mkdir()
toolbox.documents = lambda: docs
copies = []
real_copy, server._start_copy = server._start_copy, lambda *o: copies.append(o)
requests.post(BASE + "/_reset")
s = server.settings
s["base_url"], s["setup"], s["seen_version"] = BASE, "done", version.VERSION
srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, log_level="warning"))
threading.Thread(target=srv.run, daemon=True).start()
while not srv.started:
    time.sleep(0.05)
URL = f"http://127.0.0.1:{srv.servers[0].sockets[0].getsockname()[1]}/"
def post(route, **b): return requests.post(URL + "api/" + route, json=b, headers={"X-Token": server.TOKEN}, timeout=60)
def files(f): return sorted((p.relative_to(f).as_posix(), p.read_bytes()) for p in f.rglob("*") if p.is_file())
def ours(): return [w for w, f in places.items() if (f / "CMS Sync.lnk").exists()]


def put_back():
    """Everything the app can add to Windows."""
    post("login", username=USER, password=PASS, remember=True)
    post("shortcut", where="desktop"); post("shortcut", where="startmenu")
    post("settings", start_with_windows=True, daily_enabled=True, daily_time="20:00")


sem = TMP / "Semester 5"
(sem / "Course").mkdir(parents=True)
(sem / "Course" / "Lecture 1.pdf").write_bytes(b"%PDF mine")
(sem / "_CMS Sync backups").mkdir()
(sem / "_CMS Sync backups" / "Semester 5 backup.zip").write_bytes(b"zip")
post("settings", root_folder=str(sem))
before = files(sem)

print("1) what it says before it changes Windows")
check("the data folder is the temporary one", app_dir() == DATA, app_dir())
put_back()
check("shortcuts, start with Windows, task and password are there", ours() == ["desktop", "startmenu", "startup"] and tasks == {winsched.TASK_NAME} and len(TestRing.kept) == 1, (ours(), tasks))
P = Page(URL, height=1000)
P.js("showTab('settings')")
text = P.js("SET_CATS.map(c => { setOpen(c[0]); return document.querySelector('#setMain').innerText; }).join('\\n')")
check("Start with Windows: a shortcut in the Startup folder", "puts a shortcut in your Startup folder" in text)
check("Check every day: a task in Task Scheduler, with its name", winsched.TASK_NAME in text and "Windows Task Scheduler" in text)
check("Shortcuts: one on the desktop or in the Start menu", "puts one shortcut called “CMS Sync” on your desktop or in your Start menu" in text)
check("the setup says it too", "START_NOTE" in (server.STATIC / "setup.js").read_text(encoding="utf-8"))

print("2) asking first")
P.js("askRemove()")
box = P.js("document.querySelector('#semBody').innerText")
check("it lists what goes, and that your files stay", all(x in box for x in ("Start with Windows", "Start menu", "Task Scheduler", "Credential Manager", "never touched", "can't be undone")), box)
check("deleting the app data isn't ticked", P.js("document.querySelector('#rmData').checked") is False)
if PICS:
    time.sleep(0.4); P.shot(PICS / "remove-1-ask.png")
P.js("closeModals()")
check("Cancel changes nothing", len(ours()) == 3 and tasks and TestRing.kept and not uninstall.done["removed"])
check("nor does a request without a yes", post("uninstall").status_code == 400 and post("uninstall", sure="true").status_code == 400 and len(ours()) == 3)
server.syncer.progress["running"] = True
check("not during a check or download", post("uninstall", sure=True).status_code == 409 and len(ours()) == 3)
server.syncer.progress["running"] = False

print("3) removing it, the app data stays")
P.js("askRemove()"); P.js("document.querySelector('#semYes').click()")
P.until("document.querySelector('#removed')")
text = P.js("document.body.innerText")
check("shortcuts, task and password are gone", not ours() and not tasks and not TestRing.kept, (ours(), tasks))
check("other programs' shortcuts aren't", all((f / "Another app.lnk").exists() for f in places.values()))
check("only its own task was asked for", all(c[c.index("/TN") + 1] == winsched.TASK_NAME for c in asked))
check("logged out, daily check off", not s["username"] and not s["daily_enabled"])
check("settings and database are still there", (DATA / "settings.json").exists() and list(DATA.glob("cmssync*.db")) and not copies)
check("it says what went, what stays, and what to delete yourself", all(x in text for x in ("daily task", "saved password", "still in", uninstall.program(), "untouched")), text)
if PICS:
    P.shot(PICS / "remove-2-done.png")
time.sleep(1.5)
check("the last page stays, without errors", P.js("!!document.querySelector('#removed')") and not P.errors, P.errors)
r = post("uninstall", sure=True).json()
check("again: there's nothing left to take away", r["gone"] == [] and r["problems"] == [], r)
P.close()

print("4) the window")
quits = []
app = SimpleNamespace(quitting=False, _broken=False, quit=lambda: quits.append(1))
check("closing it now quits instead of staying near the clock", desktop.DesktopApp._on_closing(app) is False and (time.sleep(0.3) or quits == [1]))

print("5) in the exe")
put_back()
sys.frozen = True
P = Page(URL)
P.js("askRemove()"); P.js("document.querySelector('#semYes').click()")
P.until("document.querySelector('#removed')")
del sys.frozen
text = P.js("document.body.innerText")
check("it says which file to delete yourself", "Last step" in text and "delete CMSSync.exe yourself" in text and sys.executable in text, text)
P.close()

print("6) what can't be removed is said")
put_back()
real = winsched.exists
winsched.exists = lambda: True
r = post("uninstall", sure=True).json()
winsched.exists = real
check("a task Windows keeps", any(winsched.TASK_NAME in x for x in r["problems"]) and "the daily task" not in r["gone"], r)

print("7) with the app data")
put_back()
s["backup_folder"] = str(DATA / "mine")
r = post("uninstall", sure=True, data=True)
check("not when a folder of yours is inside it, and then nothing is removed", r.status_code == 400 and len(ours()) == 3 and not copies, r.text)
s["backup_folder"] = ""
r = post("uninstall", sure=True, data=True).json()
check("a second copy gets the job, for when this one has stopped", copies == [("--delete-data", "--after-pid", str(os.getpid()))] and r["data"] is True and DATA.exists(), copies)

# the real second copy, on a made-up APPDATA, waiting for a program that's still running
fake = TMP / "Other" / "CMSSync"
(fake / "webview" / "deep").mkdir(parents=True)
for f in ("settings.json", "cmssync.db", "webview/deep/x"):
    (fake / f).write_bytes(b"x")
keep = TMP / "Other" / "Another app"
keep.mkdir()
subprocess.run(["cmd", "/c", "mklink", "/J", str(fake / "link"), str(sem)], capture_output=True)
env = {**os.environ, "APPDATA": str(TMP / "Other")}
waiting = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
helper = subprocess.Popen([sys.executable, str(ROOT / "main.py"), "--delete-data", "--after-pid", str(waiting.pid)], env=env)
time.sleep(3)
check("it waits while the app is running", helper.poll() is None and (fake / "settings.json").exists())
waiting.communicate(b"\n")
check("then deletes the app data", helper.wait(60) == 0 and not fake.exists())
check("and nothing next to it, nor what a link points to", keep.exists() and files(sem) == before)
fake.mkdir()
r = subprocess.run([sys.executable, str(ROOT / "main.py"), "--delete-data"], env=env)
check("started by hand it deletes nothing", r.returncode == 1 and fake.exists())

print("8) your files")
check("the semester folder is exactly as it was", files(sem) == before)

print("\nALL GOOD" if ok else "\nSOMETHING FAILED")
sys.stdout.flush()
os._exit(0 if ok else 1)
