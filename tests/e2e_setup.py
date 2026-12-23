# SPDX-License-Identifier: GPL-3.0-or-later
"""The first-run setup, in the real page (Edge without a window) against the fake CMS: start tests/fake_cms.py 9100 first.
Everything is in temporary folders, and passwords go to a test keyring. With a folder as argument it saves a picture of every step."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp())
os.environ["CMSSYNC_HOME"] = str(TMP / "appdata")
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
ok = True


def check(label, cond, more=""):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label + ("" if cond else f"   {more}"), file=sys.__stdout__, flush=True)


def step(text): print(text, file=sys.__stdout__, flush=True)


step("1) who sees it")
SHOWS = "import sys; sys.path.insert(0, sys.argv[1]); from cmssync.store import Settings; s = Settings(); print(s['setup'] or 'none', s.setting_up())"


def shows(home):
    return subprocess.run([sys.executable, "-c", SHOWS, str(ROOT)], env={**os.environ, "CMSSYNC_HOME": str(home)}, capture_output=True, text=True).stdout.split()


check("nothing there yet: the setup shows", shows(TMP / "new") == ["welcome", "True"])
check("and still at the next start", shows(TMP / "new") == ["welcome", "True"])
old = TMP / "old"
old.mkdir()
(old / "settings.json").write_text(json.dumps({"username": "somebody", "root_folder": "X:\\Semester 4", "courses": {}, "check_every_hours": 3}), encoding="utf-8")
before = (old / "settings.json").read_bytes()
check("somebody who already uses the app doesn't see it, and nothing of theirs changes", shows(old) == ["none", "False"] and (old / "settings.json").read_bytes() == before)
only_db = TMP / "db"
only_db.mkdir()
(only_db / "cmssync.db").write_bytes(b"")
check("also when only the database is there", shows(only_db) == ["none", "False"])

requests.post(BASE + "/_reset")
log = io.StringIO()
stdout = contextlib.redirect_stdout(log)
stdout.__enter__()
from cmssync import firstrun, server, shortcuts, toolbox  # noqa: E402
from cmssync.desktop import DesktopApp  # noqa: E402
s = server.settings
s["base_url"] = BASE
docs = TMP / "Documents"
docs.mkdir()
toolbox.documents = lambda: docs
firstrun._places = lambda: [docs, TMP / "Uni"]
links = set()
shortcuts.available, shortcuts.exists = lambda: True, lambda w: w in links
shortcuts.create, shortcuts.remove = lambda w, *a: links.add(w) or w, links.discard
_client = server.syncer._default_client


def fast():
    c = _client()
    c.pause = c.delay = 0
    return c


for sy in (server.semesters.get("")[2],):
    sy.client_factory = fast
srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, log_level="info", access_log=True))
threading.Thread(target=srv.run, daemon=True).start()
while not srv.started:
    time.sleep(0.05)
URL = f"http://127.0.0.1:{srv.servers[0].sockets[0].getsockname()[1]}/"
H = {"X-Token": server.TOKEN}


def post(route, **b): return requests.post(URL + "api/" + route, json=b, headers=H, timeout=60)
def state(): return requests.get(URL + "api/state", headers=H, timeout=30).json()
def cms_log(): return requests.get(BASE + "/_log").json()


step("2) folders that can't be the main folder")
env = os.environ
real_docs, real_home = docs, Path.home()
bad = {"Windows": env["SystemRoot"], "inside Windows": env["SystemRoot"] + "\\Temp\\x", "Program Files": env["ProgramFiles"] + "\\Uni", "a whole drive": "C:\\", "ProgramData": env["ProgramData"], "AppData": env["APPDATA"] + "\\Uni",
       "the app's settings": env["CMSSYNC_HOME"] + "\\x", "around the app's settings": str(TMP), "the app itself": str(ROOT / "cmssync"), "the exports folder": str(docs / "CMS Sync exports"),
       "inside the exports": str(docs / "CMS Sync exports" / "a"), "all of Documents": str(docs), "your whole user folder": str(real_home), "not a whole path": "Semester 5", "nothing": ""}
got = {k: post("setup/folder", path=v) for k, v in bad.items()}
check("refused, with the reason", all(r.status_code == 400 and len(r.json().get("detail") or r.json().get("error", "")) > 15 for r in got.values()), {k: r.status_code for k, r in got.items()})
check("saving them is refused too, and nothing was made", all(post("settings", root_folder=v).status_code == 400 for k, v in bad.items() if v) and not s["root_folder"] and not (docs / "CMS Sync exports").exists())
fine = post("setup/folder", path=str(docs / "Semester 5"))
check("a new folder in Documents is fine; asking doesn't make it", fine.status_code == 200 and fine.json()["exists"] is False and not (docs / "Semester 5").exists())

step("3) a fresh start, in the page")
from cmssync.cms import parse_items  # noqa: E402
from tests.fake_cms import content_for  # noqa: E402
have = TMP / "Uni" / "Semester 5" / "Compilers"
have.mkdir(parents=True)
page_ = (ROOT / "tests" / "sample_course_page.htm").read_text(encoding="utf-8", errors="ignore")
some = [i for i in parse_items(page_, "61-70") if i.ext == ".pdf"][:3]
for n, i in enumerate(some):
    (have / f"my own name {n}.pdf").write_bytes(content_for("/Uploads/" + i.url.split("/Uploads/", 1)[1]))
mine = sorted((p.name, p.read_bytes()) for p in have.iterdir())
P = Page(URL)
at = lambda: P.js("SU && suName()")
opened = lambda: P.js("document.querySelector('#setupModal').classList.contains('show')")


def picture(name, light=False):
    if PICS:
        if light:
            P.js("document.documentElement.dataset.theme='light'")
        time.sleep(0.4)
        P.js("document.querySelector('#toast').classList.remove('show')")
        P.shot(PICS / f"{name}.png")
        P.js("document.documentElement.dataset.theme=S.theme")


def nxt(to):
    P.js("document.querySelector('#suYes').click()")
    P.until(f"SU && suName()==='{to}' && !SU.busy")


def fill(sel, value):
    P.js(f"(() => {{ const i=document.querySelector({json.dumps(sel)}); i.value={json.dumps(str(value))}; i.dispatchEvent(new Event('input',{{bubbles:true}})); i.dispatchEvent(new Event('change',{{bubbles:true}})); }})()")


P.until("SU && document.querySelector('#setupModal').classList.contains('show')")
check("the setup opens by itself, at the welcome", at() == "welcome" and P.js("SU_STEPS.length") == 8)
picture("01-welcome-dark"), picture("01-welcome-light", True)
P.key("Enter", 13, "\r")
P.until("suName()==='login'")
check("Enter goes on", at() == "login")
fill("#suUser", USER), fill("#suPass", "wrong")
P.js("suLogin()")
P.until("document.querySelector('#suLogin .err')")
check("a wrong password: the reason is there, nothing is kept", len(P.js("document.querySelector('#suLogin .err').innerText")) > 10 and not TestRing.kept and not s["username"])
picture("02-login")
fill("#suPass", PASS)
check("one button, Log in, and Later beside it", P.js("[...document.querySelectorAll('#suBtns button')].map(b=>b.innerText).join()") == "Back,Later,Log in")
nxt("semester")
check("the login works: it goes on, courses found, nothing downloaded", s["username"] == USER and len(s["courses"]) > 3 and not any("/Uploads/" in x for x in cms_log()))
check("the password is in the keyring only", list(TestRing.kept.values()) == [PASS] and PASS not in P.js("document.querySelector('#suBody').innerHTML"))
check("Home doesn't ask for the semester a second time, behind the setup", P.js("!document.querySelector('#firstNo')") and P.js("document.querySelector('#semBtn').innerText.trim()") == "New semester")
check("the CMS's own number is shown", "70" in P.js("document.querySelector('#suBody').innerText"))
fill("#suNo", 0)
P.js("suNext()")
time.sleep(0.3)
check("no semester 0", at() == "semester")
fill("#suNo", 5)

step("4) closing half way")
P.until("SU.find && SU.find.path && SU.find.found.length")
P.key("Escape", 27)
P.until("!document.querySelector('#setupModal').classList.contains('show')")
check("Esc closes it; Home offers to go on", not opened() and "Continue the setup" in P.js("document.querySelector('#t-home').innerText"))
app = type("App", (), {"settings": s, "_ready": lambda self: None, "check_on_open": True, "started": 0})()
s["last_sync"] = 1.0
check("until it's finished nothing runs by itself: no checks, no backup", DesktopApp._due(app) is False and server.backup.daily_all(s) == "" and server.backup.last(s) is None)
s["last_sync"] = None
P.go(URL)
P.until("SU && document.querySelector('#setupModal').classList.contains('show')")
check("at the next start it goes on from there", at() == "semester" and shows(TMP / "appdata") == ["semester", "True"])

step("5) the folder you already have")
fill("#suNo", 5)
P.until("SU.find && SU.find.found.length && SU.find.path.endsWith('5')")
f = P.js("SU.find")
picture("03-semester")
check("a new one in Documents is suggested, and the one with your files is found", f["path"] == str(docs / "Semester 5") and [x["path"] for x in f["found"]] == [str(have.parent)] and f["found"][0]["files"] == 3, f)
check("the folder you have is chosen already; a new one is the other choice", P.js("document.querySelector('[name=suRootPick]:checked').value") == str(have.parent) and P.js("document.querySelectorAll('[name=suRootPick]').length") == 2 and P.js("suRoot()") == str(have.parent))
fill("#suRoot", env["SystemRoot"])
P.js("suNext()")
P.until("!SU.busy")
check("a refused folder: you stay here", at() == "semester" and not s["root_folder"])
P.js("document.querySelector('[name=suRootPick]').click()")
nxt("layout")
check("saved as you go: Semester 5", s.sem()["number"] == 5 and s.sem_name() == "Semester 5")
check("chosen; your files are as they were", s["root_folder"] == str(have.parent) and sorted((p.name, p.read_bytes()) for p in have.iterdir()) == mine)
check("one folder per course is the default, with a little tree", P.js("document.querySelector('[name=suLay]:checked').parentElement.innerText").strip() == "One folder per course" and "Lecture 1.pdf" in P.js("suTree('course')") and "Lectures" in P.js("suTree('course_type')"))
P.until("document.querySelector('#suTryOut').innerText")
check("Try a title", P.js("document.querySelector('#suTryOut').innerText") == "Sheet 7 Solution.pdf")
picture("04-layout")
nxt("courses")
check("every course with its folder, Auto off", P.js("document.querySelectorAll('#suBody tbody tr').length") == len(s["courses"]) and P.js("document.querySelectorAll('#suBody .switch:checked').length") == 0)
check("the folder you had is matched", s["courses"]["61-70"]["folder"] == "Compilers", s["courses"]["61-70"])
P.js("suCourse('203-70',{folder:'Stars',auto:true});suDraw()")
picture("05-courses")
nxt("check")
check("your folder name and Auto are saved", s["courses"]["203-70"]["folder"] == "Stars" and s["courses"]["203-70"]["auto"] is True)
check("before it: it downloads nothing, and exam dates are yours to add", (lambda t: "downloads nothing" in t and "exam dates yourself" in t)(P.js("document.querySelector('#suBody').innerText")))

step("6) the first check only looks")
P.js("document.querySelector('#suYes').click()")
P.until("!S.progress.running && S.last_sync && document.querySelector('#suCheck .sures')", 90)
rows = server.db.q("SELECT status, local_path FROM items")
n, h = len([r for r in rows if r["status"] != "ignored"]), len([r for r in rows if r["status"] in ("have", "pending_update")])
check("nothing was downloaded, not even for a course on Auto", not [x for x in cms_log() if "/Uploads/" in x] and sorted(p.name for p in have.parent.rglob("*") if p.is_file()) == sorted(x[0] for x in mine))
check(f"the files you had are recognised under your names ({h} of {n})", h >= 3 and P.js("document.querySelector('.sures').innerText") == f"Found {h} files you already have and {P.js('suWaiting().length')} new ones.", P.js("document.querySelector('.sures').innerText"))
check("the choices: per course, all, or not now", [t.split(" ")[0] for t in P.js("[...document.querySelectorAll('#suCheck button, #suYes')].map(b=>b.innerText)")] == ["Choose", "Download", "Not"] and P.js("document.querySelectorAll('#setupModal .btn.primary').length") == 1)
check("'It downloads nothing' is gone now", "downloads nothing" not in P.js("document.querySelector('#suBody').innerText"))
picture("06-first-check")
P.js("[...document.querySelectorAll('#suCheck button')][0].click()")
P.until("document.querySelector('.suPick')")
picture("06-choose-per-course")
P.js("document.querySelector('.suPick[value=\"203-70\"]').checked=true; document.querySelector('#suCheck .btn.primary').click()")
P.until("SU.ways==='started' && !S.progress.running && S.progress.summary", 60)
got = sorted(p.name for p in (have.parent / "Stars").rglob("*.pdf"))
check("only the course you chose downloads, into its folder", len(got) == 2 and len(list(have.parent.rglob("*.pdf"))) == 5, got)

step("7) the rest, and Finish")
nxt("running")
check("the defaults: not with Windows, every 6 hours, when it opens, pop-up", [P.js(f"document.querySelectorAll('#suBody input[type=checkbox]')[{i}].checked") for i in range(4)] == [False, True, True, True] and P.js("document.querySelector('#suBody select').value") == "6")
picture("07-running")
P.js("SU.d.start=true;SU.d.hours=3;SU.d.notify=false")
nxt("finish")
check("saved", links == {"startup"} and s["check_every_hours"] == 3 and s["notify_new"] is False)
check("no AI is asked about, and none is chosen for you", s["ai_chosen"] is False and P.js("S.exports.ai") == "" and "AI" not in P.js("document.querySelector('#suBody').innerText"))
fill("#suWho", "Sam")
picture("08-finish-dark"), picture("08-finish-light", True)
P.js("document.querySelector('#suYes').click()")
P.until("SU===null && tab==='home'")
check("Finish: Home with your name in the greeting, and it's done for good", s["setup"] == "done" and not opened() and "Sam" in P.js("document.querySelector('#greet').innerText") and not s.setting_up(), P.js("document.querySelector('#greet').innerText"))
P.until("document.querySelector('#newsModal').classList.contains('show')")
check("first the welcome, the tour waits", P.js("TOUR===null"))
P.key("Escape", 27)
P.until("TOUR && TOUR.n===0")
P.key("Escape", 27)
check("then the tour, which can be skipped", P.js("TOUR===null"))
time.sleep(0.5)
P.go(URL)
time.sleep(0.5)
check("it doesn't come back", not opened())

step("8) Run setup again")
saved = (TMP / "appdata" / "settings.json").read_bytes
want = {k: v for k, v in json.loads(saved()).items() if k not in ("last_here", "recap_shown")}
now = lambda: {k: v for k, v in json.loads(saved()).items() if k not in ("last_here", "recap_shown")}
strip = lambda d: json.dumps({**d, "semesters": {k: {a: b for a, b in v.items() if a not in ("last_here", "folder_seen")} for k, v in d["semesters"].items()}}, sort_keys=True)
files = sorted(str(p) for p in have.parent.rglob("*"))
cms_log()               # reading it empties it
P.js("showTab('settings');[...document.querySelectorAll('#aboutCard button')].find(b=>b.innerText==='Run setup again').click()")


def change_all():
    nxt("login"), nxt("semester")
    check("what you have now is filled in", P.js("document.querySelector('#suNo').value") == "5")
    fill("#suNo", 6)
    nxt("layout")
    P.js("[...document.querySelectorAll('[name=suLay]')][1].click()")
    nxt("courses")
    check("also the course folders and Auto", P.js("[...document.querySelectorAll('#suBody input[type=text]')].some(i=>i.value==='Stars') && document.querySelectorAll('#suBody .switch:checked').length") == 1)
    P.js("suCourse('203-70',{auto:false,folder:'Stars 2'})")
    nxt("check")
    P.js("suTick()")
    check("the check isn't run again", P.js("document.querySelectorAll('#suCheck button').length") == 0)
    nxt("running")
    P.js("SU.d.start=false;SU.d.hours=12;SU.d.open=false")
    P.js("SU.d.bkOn=false")
    fill("#suBk", TMP / "Cloud")
    nxt("finish")
    fill("#suWho", "Alex")


change_all()
A, B = json.loads(strip(now())), json.loads(strip(want))
check("nothing is changed before Finish", strip(now()) == strip(want) and links == {"startup"} and not (TMP / "Cloud").exists() and sorted(str(p) for p in have.parent.rglob("*")) == files and not (asked := cms_log()),
      (links, (TMP / "Cloud").exists(), set(map(str, have.parent.rglob("*"))) ^ set(files), asked, {k: (B.get(k), A.get(k)) for k in {**A, **B} if A.get(k) != B.get(k)}))
P.key("Escape", 27)
P.until("SU===null")
check("nor by closing it", strip(now()) == strip(want) and s["setup"] == "done")
P.js("openSetup(true)")
check("and it starts from what's saved, not from what you typed", P.js("suNumber()") == 5)
change_all()
P.js("document.querySelector('#suYes').click()")
P.until("SU===null", 60)
check("Finish saves all of it", s.sem()["number"] == 6 and server.layout.current(s)["preset"] == "course_type" and s["courses"]["203-70"]["auto"] is False and s["courses"]["203-70"]["folder"] == "Stars 2" and s["check_every_hours"] == 12
      and s["check_on_open"] is False and not links and s["backup_auto"] is False and s["backup_folder"] == str(TMP / "Cloud") and s["display_name"] == "Alex" and s["root_folder"] == str(have.parent))
check("no file was moved or renamed", sorted(str(p) for p in have.parent.rglob("*") if p.is_file()) == [f for f in files if Path(f).is_file()])
post("logout")
P.go(URL)
P.js("openSetup(true)")
nxt("login")
fill("#suUser", USER), fill("#suPass", PASS)
P.js("suNext()")
P.until("SU.d.tested && !SU.busy")
check("logged out: testing the login saves nothing yet", not TestRing.kept and not state()["logged_in"])
P.js("suGo('finish')")
P.js("document.querySelector('#suYes').click()")
P.until("SU===null", 60)
check("Finish does", list(TestRing.kept.values()) == [PASS] and state()["logged_in"])
check("no backup by itself when it's off", server.backup.daily_all(s) == "" and server.backup.last(s) is None)
check("no error on the page", not P.errors, P.errors)

step("9) where the password is")
P.close()
srv.should_exit = True
time.sleep(0.5)
stdout.__exit__(None, None, None)
left = [str(p) for p in TMP.rglob("*") if p.is_file() and p.stat().st_size < 50 << 20 and (PASS.encode() in p.read_bytes() or PASS.encode("utf-16-le") in p.read_bytes())]
check("in no file and in no log", not left and PASS not in log.getvalue(), left)

print("\nALL GOOD" if ok else "\nSOMETHING FAILED")
sys.stdout.flush()
os._exit(0 if ok else 1)
