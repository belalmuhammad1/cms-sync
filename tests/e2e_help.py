# SPDX-License-Identifier: GPL-3.0-or-later
"""Help, the short explanation on each page and the tour, in the real page (Edge without a window) against the fake CMS:
start tests/fake_cms.py 9100 first. Temporary folders and a test keyring. With a folder as argument it saves two pictures."""
import json
import os
import re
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
from cmssync import server  # noqa: E402
ok = True


def check(label, cond, more=""):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label + ("" if cond else f"   {more}"), flush=True)


requests.post(BASE + "/_reset")
s = server.settings
s["base_url"], s["setup"] = BASE, "done"
_client = server.syncer._default_client


def fast():
    c = _client()
    c.pause = c.delay = 0
    return c


server.semesters.get("")[2].client_factory = fast
srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, log_level="warning"))
threading.Thread(target=srv.run, daemon=True).start()
while not srv.started:
    time.sleep(0.05)
URL = f"http://127.0.0.1:{srv.servers[0].sockets[0].getsockname()[1]}/"
def post(route, **b): return requests.post(URL + "api/" + route, json=b, headers={"X-Token": server.TOKEN}, timeout=60)


post("login", username=USER, password=PASS, remember=True)
(TMP / "Semester 5").mkdir()
post("settings", root_folder=str(TMP / "Semester 5"))
post("check", dry_run=True)
while server.syncer.progress.get("running") or not s["last_sync"]:
    time.sleep(0.2)
item = server.db.q("SELECT content_id FROM items WHERE course_key='203-70' LIMIT 1")[0]["content_id"]
post("bulk", ids=[item])
while server.syncer.progress.get("running"):
    time.sleep(0.2)
saved = lambda: {k: v for k, v in json.loads((TMP / "appdata" / "settings.json").read_text(encoding="utf-8")).items() if k not in ("last_here", "semesters")}

print("1) the welcome")
P = Page(URL)
P.until("document.querySelector('#newsModal').classList.contains('show')")
check("someone new: Welcome to CMS Sync, short", P.js("document.querySelector('#newsTitle').innerText") == f"Welcome to CMS Sync {server.VERSION}" and 4 <= P.js("document.querySelectorAll('#newsBody li').length") <= 8)
P.key("Escape", 27)
time.sleep(0.5)
P.go(URL)
time.sleep(0.8)
check("only once", not P.js("document.querySelector('#newsModal').classList.contains('show')"))

s["seen_version"] = "1.0.0"
P.go(URL)
P.until("document.querySelector('#newsModal').classList.contains('show')")
news = P.js("document.querySelector('#newsTitle').innerText + '|' + document.querySelector('#newsBody').innerText")
check("someone who comes from 1.0.0: What's new, without 1.0.0's own list", news.startswith(f"What's new in CMS Sync {server.VERSION}|") and "Fewer false virus warnings" in news and "first release" not in news, news[:200])
if PICS:
    P.shot(PICS / "news-101.png")
P.key("Escape", 27)
time.sleep(0.5)
P.go(URL)
time.sleep(0.8)
check("also only once", s["seen_version"] == server.VERSION and not P.js("document.querySelector('#newsModal').classList.contains('show')"))

print("2) Help")
P.key("F1", 112)
check("F1 opens it", P.js("tab") == "help" and P.js("document.querySelectorAll('.hp').length") == 21)
if PICS:
    time.sleep(0.6)
    P.shot(PICS / "13-help.png")
P.js("showTab('settings'); document.querySelector('#setNav [data-go=help]').click()")
check("Help in Settings too", P.js("tab") == "help")
text = P.js("document.querySelector('#hpList').innerText")
wanted = ["Home", "Courses and their files", "Reading and writing", "Search", "Sheet + Solution", "One PDF for me", "Export", "Find a file or action", "Check now", "File names and rules", "Course folders and Auto", "Folder layouts", "Semesters", "Backups", "Possible gaps", "Activity and Undo", "Settings", "near the clock"]
check("every feature has a section", all(w in text for w in wanted), [w for w in wanted if w not in text])
P.js("(i => { i.focus(); i.value='onedrive'; i.dispatchEvent(new Event('input')); })(document.querySelector('#hpBox'))")
check("the search leaves only what matches", P.js("[...document.querySelectorAll('.hp h2')].map(x=>x.innerText)") == ["Backups"], P.js("[...document.querySelectorAll('.hp h2')].map(x=>x.innerText)"))
check("a hit is open, the rest are titles", P.js("document.querySelector('.hp').open"))
P.js("render()")
check("and a check in the background doesn't clear it", P.js("document.querySelector('#hpBox').value") == "onedrive" and P.js("document.activeElement.id") == "hpBox")
P.js("(i => { i.value='xyzzy'; i.dispatchEvent(new Event('input')); })(document.querySelector('#hpBox'))")
check("nothing found says so", "Nothing found" in P.js("document.querySelector('#hpList').innerText"))
goes = {"home": "home", "files": "files", "viewer": "files", "search": "search", "pairs": "files", "quick": "Find", "check": "home", "bundle": "toolbox", "toolbox": "toolbox", "deadlines": "files", "gaps": "files", "courses": "settings", "rules": "settings", "layouts": "settings",
        "semesters": "settings", "backups": "settings", "activity": "Activity", "settings": "settings", "tray": "settings"}
at = {}
for h in goes:
    time.sleep(0.15)
    P.js("openHelpAt()")
    P.js(f"document.querySelector('#help-{h} button').click()")
    at[h] = P.js("document.querySelector('#quickModal').classList.contains('show') ? 'Find' : panelDraw ? document.querySelector('#panelTitle').innerText : tab")
    P.js("panelEnd(); closeModals()")
check("Go there opens the right page for all of them", at == goes, at)
P.js("openHelpAt()")
P.js("[...document.querySelectorAll('#t-help button')].find(b=>b.innerText===\"What's new\").click()")
P.until("document.querySelector('#newsModal').classList.contains('show')")
check("What's new opens the whole list again", "first release" in P.js("document.querySelector('#newsBody').innerText"))
P.key("Escape", 27)
P.js("[...document.querySelectorAll('#t-help button')].find(b=>b.innerText==='Run setup again').click()")
check("Run setup again, and the version", P.js("!!SU && SU.again") and server.VERSION in P.js("document.querySelector('#hpVersion').innerText"))
P.key("Escape", 27)
check("which AI takes what is there", P.js("document.querySelectorAll('#help-toolbox .hpAis dt').length === Object.keys(S.exports.ais).length") and "Course zip" in P.js("document.querySelector('#help-toolbox .hpAis').textContent"))
js = (ROOT / "cmssync" / "static" / "help.js").read_text(encoding="utf-8")
check("it needs no internet", not re.search(r"https?://|fetch\(", js))

print("3) the explanation on each page")
pages = ["home", "files", "search", "toolbox", "settings"]
opened = lambda: P.js("!!document.querySelector('#pageHelp .card')")
seen = {}
for p in pages:
    P.js(f"showTab('{p}')")
    seen[p] = opened()
check("there on every page", all(seen.values()), seen)
P.js("showTab('settings'); document.querySelector('#pageHelp .icbtn').click()")
P.until("(S.help_closed||[]).includes('settings')")
time.sleep(0.3)
P.go(URL)
P.js("showTab('settings')")
check("closed stays closed, also after a restart; a small ? is left", not opened() and P.js("!!document.querySelector('#titleRow .helpq')"))
P.js("showTab('files')")
check("the other pages keep theirs", opened())
P.js("showTab('settings'); document.querySelector('#titleRow .helpq').click()")
check("the ? opens it again", opened())
P.js("document.querySelector('#pageHelp .link:not(.icbtn)').click()")
check("with a link to its part of Help", P.js("tab") == "help" and P.js("document.querySelector('#help-settings').classList.contains('flash')"))
time.sleep(0.3)

print("   the AI limits are only estimates")
P.js("S.exports.ai='claude'; T=null; showTab('toolbox')")
P.until("document.querySelector('#tbxAi .limitnote') && document.querySelector('#tbxAll').innerText")
line = P.js("document.querySelector('#tbxAi').innerText")
check("said under the AI", "Limits are estimates" in line)
check("~ at every number", len(re.findall(r"~[\d,]+ (?:pages|MB|characters|files?)", line)) == 4 and len(re.findall(r"~[\d,]+ (?:pages|characters)", P.js("document.querySelector('#tbxAll').innerText"))) == 1, line)
if PICS:
    time.sleep(0.6)
    P.js("document.querySelector('main').scrollTo(0, document.querySelector('#tbxAi').offsetTop - 80)")
    time.sleep(0.3)
    P.shot(PICS / "15-ai-limits.png")
P.js("showTab('settings')")
check("and in Settings", "Estimates, not official limits." in P.js("(flash(document.querySelector('#limitsCard')), document.querySelector('#limitsCard').innerText)"))

print("4) the tour")
before = saved()
P.js("[...document.querySelectorAll('#t-help button')].find(b=>b.innerText==='Take the tour').click()")
heads, off = [], []
for n in range(20):
    time.sleep(0.4)
    heads.append(P.js("document.querySelector('#tourCard h2').innerText"))
    fits = P.js("(() => { const c=document.querySelector('#tourCard').getBoundingClientRect(), b=document.querySelector('#tourBox').getBoundingClientRect(); return !!tourTarget() && b.width>20 && b.height>20 && c.left>=0 && c.top>=0 && c.right<=innerWidth && c.bottom<=innerHeight; })()")
    if not fits:
        off.append(heads[-1])
    if PICS and n == 5:
        P.shot(PICS / "14-tour.png")
    if n == 2:
        P.js("document.querySelectorAll('#tourCard button')[1].click()")
        check("Back goes back", P.js("document.querySelector('#tourCard h2').innerText") == "Home")
        P.key("ArrowRight", 39)
    last = P.js("document.querySelector('#tourNext').innerText") == "Done"
    P.key("Enter", 13, "\r")
    if last:
        break
check("start to finish, each part lit up and the text on the screen", heads == ["The menu", "Home", "Check now", "Find anything", "Your files", "Search", "Export", "Activity"] and not off, (heads, off))
check("then it's closed, on Home", P.js("TOUR===null && document.querySelector('#tour').hidden && tab==='home'"))
check("no setting changed", saved() == before, {k: v for k, v in saved().items() if before.get(k) != v})
P.js("startTour()")
P.key("Escape", 27)
P.js("startTour()")
P.js("[...document.querySelectorAll('#tourCard button')].find(b=>b.innerText==='Skip').click()")
check("Esc and Skip close it", P.js("TOUR===null") and saved() == before)

P.js("T=null; showTab('toolbox'); showTab('files')")
time.sleep(1)
check("leaving the AI toolbox while it's loading doesn't bring you back", P.js("tab") == "files")

print("5) buttons with only an icon say what they do")
BARE = "[...document.querySelectorAll('button')].filter(b=>b.offsetParent && !/[a-z]{2}/i.test(b.innerText || b.textContent) && !b.title).map(b=>b.outerHTML.slice(0,160))"
bare = []
P.js("document.body.classList.add('app')")
for p in [*pages, "help"]:
    P.js(f"showTab('{p}')")
    bare += P.js(BARE)
P.js(f"showFile({json.dumps(item)})")
time.sleep(2.5)
bare += P.js(BARE)
check("a tooltip on every one, also in the viewer", not bare, sorted(set(bare)))
check("no error on the page", not P.errors, P.errors)
P.close()
print("\nALL GOOD" if ok else "\nSOMETHING FAILED")
sys.stdout.flush()
os._exit(0 if ok else 1)
