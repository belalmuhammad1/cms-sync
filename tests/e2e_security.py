# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end test of what a harmful request, file name or rule can't do. Runs on its own: no CMS, temp folders, nothing is opened.

1. paths: "..", absolute paths, other drives, network paths, links and look-alike folders are refused everywhere
2. opening and selecting files: only in the app's folders, and never through a command line
3. choosing folders: Windows, other programs and the app's own data are refused
4. extreme titles don't slow the built-in rules down
5. a custom rule that would hang: stopped, named in a plain message, and the app goes on
6. errors: the page gets plain words, the log gets the whole error without folders
"""
import contextlib
import io
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import requests
import uvicorn

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(os.path.realpath(tempfile.mkdtemp()))
os.environ["CMSSYNC_HOME"] = str(TMP / "appdata")
(TMP / "appdata").mkdir()

from cmssync import backup, bundle, gaps, matcher, paths, server, toolbox  # noqa: E402
from cmssync import rules as R  # noqa: E402
from cmssync.cms import LoginError  # noqa: E402
from cmssync.errors import Log, plain  # noqa: E402

ok = True


def check(label, cond, more=""):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label + ("" if cond else f"   {more}"), flush=True)


def link(at: Path, to: Path):
    """A junction: a folder link anybody can make, without extra rights."""
    import _winapi
    _winapi.CreateJunction(str(to), str(at))


docs = TMP / "Documents"
docs.mkdir()
toolbox.documents = lambda: docs
sem, beside, private = TMP / "Semester 5", TMP / "Semester 50", TMP / "Private"
for f in (sem / "Course", sem / "_Old versions", beside, private):
    f.mkdir(parents=True)
good = sem / "Course" / "Lecture 1, part 2 & more.pdf"
for f in (good, beside / "a.pdf", private / "a.pdf"):
    f.write_bytes(b"%PDF " + f.parent.name.encode())
link(sem / "Way out", private)
link(TMP / "Way in", sem)

server.settings["root_folder"] = str(sem)
server.settings["courses"] = {"1-1": {"code": "ENGR501", "name": "Course", "folder": "Course", "enabled": True}}
opened, revealed = [], []
server.os.startfile = opened.append
real_reveal, paths.reveal = paths.reveal, revealed.append
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
log = io.StringIO()
srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="critical"))
threading.Thread(target=srv.run, daemon=True).start()
while not srv.started:
    time.sleep(0.05)
URL, H = f"http://127.0.0.1:{port}", {"X-Token": server.TOKEN}


def get(path): return requests.get(URL + path, headers=H, timeout=30)
def post(route, **body):
    for again in (False, True):
        try:
            return requests.post(URL + "/api/" + route, json=body, headers=H, timeout=60)
        except requests.exceptions.ConnectionError as e:        # Windows drops one now and then when every suite runs at once
            if again:
                raise
            print(f"   (asked again: {route}: {type(e).__name__})")




print("1) paths")
other = "C:" if sem.drive.upper() != "C:" else "D:"
bad = {
    "..": f"{sem}\\Course\\..\\..\\Private\\a.pdf",
    ".. with /": f"{sem}/../Private/a.pdf",
    "an absolute path": str(private / "a.pdf"),
    "another drive": f"{other}\\Windows\\win.ini",
    "Windows": os.path.join(os.environ["SystemRoot"], "win.ini"),
    "a folder that starts with the same name": str(beside / "a.pdf"),
    "a link that leads out": str(sem / "Way out" / "a.pdf"),
    "a network path": r"\\127.0.0.1\nothing-here\a.pdf",
    "a device path": "\\\\?\\" + str(private / "a.pdf"),
    "a relative path": r"..\Private\a.pdf",
    "a drive without \\": f"{sem.drive}a.pdf",
    "a character no path has": str(sem) + "\\a\0.pdf",
    "nothing": "",
}
for what, p in bad.items():
    check(f"{what}: refused by the shared check", paths.inside(p, sem) is None, p)
start = time.time()
paths.inside(r"\\192.0.2.1\share\a.pdf", sem)
check("a network path isn't even asked for", time.time() - start < 0.5)
check("a file in the folder is fine, also with .. that stays inside", paths.inside(good, sem) == good and paths.inside(f"{sem}\\_Old versions\\..\\Course\\{good.name}", sem) == good)
check("other capital letters are fine", paths.inside(str(good).upper(), str(sem).lower()) == good)
check("your folder reached through a link is fine", paths.inside(TMP / "Way in" / "Course" / good.name, TMP / "Way in") == good)
check("no folder chosen: nothing is inside", paths.inside(good, "") is None and paths.inside(good) is None and paths.inside(good, Path("")) is None)
check("the folder itself, and a whole drive as the folder", paths.inside(sem, sem) == sem and paths.inside(good, good.anchor) == good)
for i, p in enumerate(bad.values()):
    if p:
        server.db.upsert_item({"content_id": f"b{i}", "course_key": "1-1", "title": f"b{i}", "status": "have", "week": "", "local_path": p})
codes = {get(f"/api/items/b{i}/{what}").status_code for i, p in enumerate(bad.values()) if p for what in ("file", "info", "thumb", "pdf")}
check("a harmful path in the database isn't shown either", codes == {403}, codes)
tricks = ("/pdfjs/%2e%2e/index.html", "/pdfjs/..%5c..%5cstore.py", "/pdfjs/C:%5cWindows%5cwin.ini", "/pdfjs/%5c%5c127.0.0.1%5cx%5cy", "/fonts/..%5cindex.html", "/fonts/C:%5cWindows%5cwin.ini", "/fonts/nothing.ttf")
check("the app's own files: only the ones in their folder", {get(p).status_code for p in tricks} == {404}, [get(p).status_code for p in tricks])
font = next(p.name for p in (server.STATIC / "fonts").iterdir() if p.suffix == ".woff2")
check("fonts and the PDF viewer still load", get(f"/fonts/{font}").status_code == 200 and get("/pdfjs/pdf.min.mjs").status_code == 200)

print("2) opening and selecting")
for what, p in bad.items():
    r = [post("open", path=p, reveal=v).status_code for v in (False, True)]
    check(f"{what}: {r}", r == [403, 403])
check("nothing was opened", not opened and not revealed)
check("your file opens, and is selected in its folder", post("open", path=str(good)).status_code == 200 and opened == [str(good)] and post("open", path=str(good), reveal=True).status_code == 200 and revealed == [good], (opened, revealed))
opened.clear()
for what, want in (("root", sem), ("old", sem / "_Old versions"), ("inbox", sem / "_Inbox"), ("exports", docs / "CMS Sync exports")):
    check(f"the {what} folder opens", post("open", special=what).status_code == 200 and opened[-1:] == [str(want)], opened)
check("a made-up name for a folder", post("open", special="windows").status_code == 403 and post("open", special="..").status_code == 403)
made = docs / "CMS Sync exports" / "ENGR501 - Export"
made.mkdir()
check("a folder in the exports the app didn't make", post("open", path=str(made)).status_code == 403)
toolbox._remember(made, ["a.txt"])
check("an export the app made opens", post("open", path=str(made)).status_code == 200 and opened[-1] == str(made))
server.settings["root_folder"] = ""
n = len(opened)
check("without a main folder there's nothing to open", [post("open", special=x).status_code for x in ("root", "old", "inbox")] + [post("open", path=str(good)).status_code] == [403] * 4 and len(opened) == n)
server.settings["root_folder"] = str(sem)
source = (ROOT / "cmssync" / "server.py").read_text(encoding="utf-8") + (ROOT / "cmssync" / "paths.py").read_text(encoding="utf-8")
check("no command line is put together from text", "shell=True" not in source and "explorer" not in source and not re.search(r"Popen\(f?[\"']", source))

print("3) choosing folders")
for what, p in (("Windows", os.environ["SystemRoot"]), ("Program Files", os.path.join(os.environ["ProgramFiles"], "X")), ("the app's data", str(TMP / "appdata" / "b")), ("not a whole path", "Backups"), ("a course folder", str(sem / "Course"))):
    r = post("settings", backup_folder=p)
    check(f"backups in {what}: refused", r.status_code == 400 and not server.settings["backup_folder"], r.text)
check("Windows as the main folder: refused", post("settings", root_folder=os.environ["SystemRoot"]).status_code == 400 and server.settings["root_folder"] == str(sem))
check("a normal backup folder is fine", post("settings", backup_folder=str(TMP / "Backups")).status_code == 200 and (TMP / "Backups").is_dir())

print("4) extreme titles")
code = """
import sys, time
sys.path.insert(0, sys.argv[1])
from cmssync import rules as R, layout as L
n = 20000
titles = ["Lecture 1" + " " * n + "x", "Lecture 1 :" + " " * n, "Sheet 1 " + "(a" * n, "Formula" + " " * n + "x", "Sheet 1 " + "- " * n, "Tutorial 2 " + "\\t" * n + "due", "(" * n, "{" * n]
for t in titles:
    R.plan({"title": t}, "X"); R.kind_of({"title": t}); R._tidy(t); R._topic_extra(t, 9); R._fill("{title} -" + " " * n + "x", {"title": t})
    try: L.clean({"preset": "custom", "custom": "{{|" * n})
    except L.LayoutError: pass
"""
start = time.time()
try:
    r = subprocess.run([sys.executable, "-c", code, str(ROOT)], capture_output=True, text=True, timeout=30)
    check(f"titles of 20000 characters and more ({time.time() - start:.1f} s)", r.returncode == 0, r.stderr[-600:])
except subprocess.TimeoutExpired:
    check("titles of 20000 characters and more", False, "still busy after 30 seconds")

print("5) custom rules that are too slow")
SLOW = "(a+)+$"
server.db.x("DELETE FROM items")
server.db.upsert_item({"content_id": "s1", "course_key": "1-1", "title": "a" * 50 + "!", "status": "pending_new", "week": "Week 1", "category": "Other"})
server.db.upsert_item({"content_id": "s2", "course_key": "1-1", "title": "Reading 7 of 9", "status": "pending_new", "week": "Week 1", "category": "Other"})
rule = {"course": "*", "match": "regex", "pattern": SLOW, "name": "Bad {seq}", "action": "save"}
fine = {"course": "*", "match": "regex", "pattern": r"Reading (\d+)( of 9)?(x)?", "name": "Text {1}", "action": "save"}
check("a normal regex rule works, with its captured parts", post("rules/test", title="reading 12", rules={"custom": [fine]}).json()["name"] == "Text 12")
check("one that isn't valid just never fits", post("rules/test", title="Sheet 1", rules={"custom": [{**fine, "pattern": "("}]}).json()["name"] == "Sheet 1")
for route, body in (("rules/test", {"title": "a" * 50 + "!"}), ("rules/preview", {}), ("rules", {})):
    start = time.time()
    waits = []
    t = threading.Thread(target=lambda: waits.append(post(route, rules={"custom": [fine, rule]}, **body)))
    t.start()
    time.sleep(0.2)
    alive = get("/api/changelog").status_code == 200 and time.time() - start
    t.join()
    r = waits[0]
    check(f"{route}: a plain message that names the rule, the app answers meanwhile ({time.time() - start:.1f} s)", r.status_code == 400 and "rule #2 takes too long" in r.json()["detail"] and alive < 1.5, r.text)
check("it wasn't saved", not server.settings["rules"].get("custom"))
check("nor through Rename", post("items/s2/rename", name="X", remember=True, rule_match="regex", rule_pattern=SLOW).status_code == 400 and not server.db.one("SELECT override_name FROM items WHERE content_id='s2'")["override_name"])
matcher._slow.clear()
server.settings["rules"] = {"custom": [rule, fine]}         # saved by an older version
start = time.time()
plans = server.syncer.plans_all()
took = time.time() - start
check(f"a slow rule from before: its files wait for you, no other rule names them ({took:.1f} s)", plans["s1"].status == plans["s2"].status == "review" and "rule #1 takes too long" in plans["s2"].reason and took < 15, plans["s1"])
pid = matcher._helper["pid"]
check("the one that hung was stopped", not pid or matcher._helper["proc"].poll() is None)
check("resetting the rules always works", post("rules", reset=True).status_code == 200 and server.syncer.plans_all()["s1"].status != "x")
check("rules work again after that", matcher.search(r"b(\d)", "ab3") == ["3"])
helper = matcher._helper["pid"]
matcher.stop()
time.sleep(1)
alive = subprocess.run(["tasklist", "/FI", f"PID eq {helper}", "/NH"], capture_output=True, text=True).stdout
check("the helper ends with the app", helper and str(helper) not in alive, alive)
real_target, matcher.shortcuts.target = matcher.shortcuts.target, lambda: (str(TMP / "nothing.exe"), "", str(TMP), "")
r = post("rules/test", title="new title", rules={"custom": [fine]})
check("the helper can't start: said in plain words", r.status_code == 400 and "can't be tried right now" in r.json()["detail"], r.text)
matcher.shortcuts.target = real_target

print("6) errors")
MARK = "zebra-4711"
SECRET = rf"C:\Users\Some One\{MARK}\Lecture 1.pdf"


def fail(*a, **k): raise ValueError(f"{MARK} at {SECRET}")
def locked(*a, **k): raise PermissionError(13, MARK, SECRET)
def refuse(*a, **k): raise LoginError("The CMS rejected your username or password.")


@contextlib.contextmanager
def swapped(where, name, by):
    was = getattr(where, name)
    setattr(where, name, by)
    try:
        yield
    finally:
        setattr(where, name, was)


sy = server.semesters.get()[2]
out, real_print = sys.stdout, sys.stdout
answers = []
sys.stdout = Log(log)
try:
    for by in (fail, locked):
        for where, name, call in (
                (server.CMSClient, "courses", lambda: post("login", username="u", password="p")),
                (sy, "action_download", lambda: post("items/s1/download")), (sy, "action_accept", lambda: post("items/s1/accept")),
                (sy, "action_ignore", lambda: post("items/s1/ignore")), (sy, "action_ignore", lambda: post("items/s1/unignore")),
                (sy, "action_rename", lambda: post("items/s1/rename", name="x")), (sy, "action_undo", lambda: post("undo/1")),
                (sy, "refresh_courses", lambda: post("courses/refresh")), (backup, "make", lambda: post("backup")), (backup, "_make", lambda: post("backup")),
                (backup, "inspect", lambda: post("backup/inspect", path="x")), (backup, "stage", lambda: post("backup/restore", path="x")),
                (server.shortcuts, "create", lambda: post("shortcut", where="desktop")), (gaps, "found", lambda: get("/api/gaps")),
                (bundle, "estimate", lambda: post("bundle", course="1-1", ask="size")), (toolbox, "clear", lambda: post("toolbox/clear")),
                (server.semesters, "change", lambda: post("semesters/1", name="x")), (server.syncer, "plans_all", lambda: post("rules/preview"))):
            with swapped(where, name, by):
                answers.append((f"{name}, {by.__name__}", call()))
        with swapped(sy, "client_factory", by):
            answers.append((f"a check, {by.__name__}", sy.run()))
        answers.append((f"its progress, {by.__name__}", get("/api/state")))
        with swapped(bundle, "_make", by):
            bundle.job.clear(); bundle.job.update(running=True, error="")
            bundle._work(server.settings, server.db, sy, "1-1", [], [], {}, TMP / "b.pdf", set(), 1, False)
            answers.append((f"a bundle, {by.__name__}", get("/api/bundle")))
    with swapped(server.CMSClient, "courses", refuse):
        said = post("login", username="u", password="p")
    odd = [requests.post(URL + "/api/rules/test", data=b"{not json " + MARK.encode(), headers=H, timeout=10), post(f"undo/{MARK}")]
finally:
    sys.stdout = out
texts = [(n, a.text if hasattr(a, "text") else str(a)) for n, a in answers]
leaks = [(n, t[:200]) for n, t in texts if re.search(rf"{MARK}|Some One|Traceback|ValueError|PermissionError|Errno", t)]
check(f"{len(texts)} failures: no exception text, class name or path in any answer", not leaks, leaks)
failed = [(n, a.status_code) for n, a in answers if hasattr(a, "status_code") and "progress" not in n and "bundle, " not in n and a.status_code < 400]
check("and every one is an error, with words the page can show", not failed and all(a.json().get("error") or a.json().get("detail") for n, a in answers if hasattr(a, "json") and a.status_code >= 400), failed)
check("our own words still get through", said.status_code == 401 and said.json()["error"] == "The CMS rejected your username or password.")
check("requests nobody can read", all(r.status_code in (422, 500) and MARK not in r.text and r.json()["error"] for r in odd), [r.text for r in odd])
text = log.getvalue()
check("the log has the whole error, without folders", MARK in text and "ValueError" in text and "Traceback" in text and "Some One" not in text and str(ROOT) not in text)
check("a program's own RuntimeError isn't shown", MARK not in plain(RuntimeError(MARK)))

matcher.stop()
print("\nALL GOOD" if ok else "\nSOME CHECKS FAILED")
sys.stdout.flush()
os._exit(0 if ok else 1)
