# SPDX-License-Identifier: GPL-3.0-or-later
"""Search inside all files. Runs on its own: no CMS, a temp folder, small PDFs made here.

1. reading files    2. finding words    3. filters    4. changes: update, move, delete    5. a damaged index
6. several semesters    7. the background reader: slow files, and stopping when the app does
"""
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
TMP = Path(tempfile.mkdtemp())
os.environ["CMSSYNC_HOME"] = str(TMP / "appdata")

import requests  # noqa: E402
import uvicorn  # noqa: E402

from cmssync import desktop, office, search, server  # noqa: E402

ok = True


def check(label, cond):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label)


def pdf(*pages) -> bytes:
    """A PDF with these lines of text on each page."""
    objs = ["<</Type/Catalog/Pages 2 0 R>>", None, "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    kids = []
    for text in pages:
        lines = "".join(f"({ln.translate({40: r'\(', 41: r'\)', 92: chr(92) * 2})}) Tj 0 -16 Td " for ln in text.split("\n"))
        body = f"BT /F1 12 Tf 60 700 Td {lines}ET" if text else ""
        objs.append(f"<</Length {len(body)}>>stream\n{body}\nendstream")
        objs.append(f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Resources<</Font<</F1 3 0 R>>>>/Contents {len(objs)} 0 R>>")
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<</Type/Pages/Kids[{' '.join(kids)}]/Count {len(kids)}>>"
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += f"{i} 0 obj{o}endobj\n".encode("latin-1")
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{a:010} 00000 n \n".encode() for a in at)
    return out + f"trailer<</Size {len(objs) + 1}/Root 1 0 R>>\nstartxref\n{x}\n%%EOF".encode()


s, db, sems = server.settings, server.db, server.semesters
sem = sems.active
root = TMP / "Semester 6"
s["root_folder"] = str(root)
s["courses"] = {"1-70": {"code": "CSEN407", "folder": "CO", "folder_mode": "manual"}, "2-70": {"code": "ASTR503", "folder": "Telescopes", "folder_mode": "manual"}}


def put(cid, title, path, data, course="1-70", to=db, base=root, status="have"):
    p = base / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    to.x("INSERT OR REPLACE INTO items (content_id,course_key,title,week,ext,url,status,local_path,first_seen) VALUES (?,?,?,?,?,?,?,?,1)",
         (cid, course, title, "Week 3: x", p.suffix, "http://cms.test/" + cid, status, str(p)))
    return p


put("a", "Lecture 1", "CO/Lecture 1.pdf", pdf("Pipelining and hazards", "Branch prediction\nin a pipeline", "The control hazard and the data hazard"))
put("b", "Sheet 2 (Solution)", "CO/Sheet 2 Solution.pdf", pdf("Flow control with conges-\ntion windows", "<script>alert(1)</script> hazard & more"))
put("c", "Lecture 4", "Telescopes/Lecture 4.pdf", pdf("Congestion control in TCP", "Flow of control"), course="2-70")
put("d", "Scan", "CO/Scan.pdf", pdf("", ""))
put("e", "Broken", "CO/Broken.pdf", b"not a pdf at all")
deck = put("f", "Lecture 9", "Telescopes/Lecture 9.pptx", b"slides", course="2-70")
put("g", "Quiz 1", "CO/Gone.pdf", pdf("hazard"), status="missing")
before = {p: p.stat().st_mtime_ns for p in root.rglob("*")}

index = search.index_file(sem)
read = []


def update():
    read.clear()
    search.update(index, search.listed(s, db), lambda f: f and read.append(f["cid"]))


def find(q, **kw):
    return {f["cid"]: [p["page"] for p in f["pages"]] for f in search.find(s, db, server.syncer, q, **kw)["files"]}


check("nothing read yet: no results, and all of it is waiting", find("hazard") == {} and search.status(s, db)["waiting"] == 5)
update()
st = search.status(s, db)
check(f"read: {st}", st == {"done": 3, "waiting": 0, "notext": 1, "locked": 0, "failed": 1, "office": 1})
check("a word, with its pages; a missing file isn't there", find("hazard") == {"a": [1, 3], "b": [2]})
check("the start of a word is enough, and capitals don't matter", find("HAZ") == {"a": [1, 3], "b": [2]})
check("all words must be on the page", find("control hazard") == {"a": [3]})
check("words in quotes stay together", find('"flow control"') == {"b": [1]} and set(find("flow control")) == {"b", "c"})
check("a word split over two lines is found", find("congestion windows") == {"b": [1]})
check("odd input is just text", all(isinstance(find(q), dict) for q in ("", '"', '""', "C++", "NOT", "AND OR", "a-b", "x*", "(", "hazard)", "col:umn", "^", "é", "'; DROP", "\x00", "NEAR(a b)")))
check("the course and the type filter", find("control", course="2-70") == {"c": [1, 2]} and find("hazard", kind="sheet") == {"b": [2]} and find("hazard", kind="lab") == {})
r = search.find(s, db, server.syncer, "hazard")
snip = next(f for f in r["files"] if f["cid"] == "b")["pages"][0]["text"]
check(f"the snippet marks the word: {snip!r}", "\x02hazard\x03" in snip and "<script>" in snip)

# a page has room for 4; the rest on request
put("h", "Lecture 5", "CO/Lecture 5.pdf", pdf(*[f"repeated word number {n}" for n in range(1, 8)]))
update()
f = search.find(s, db, server.syncer, "repeated")["files"][0]
check("only the new file was read", read == ["h"])
check("long lists are cut, and the rest can be asked for", len(f["pages"]) == 4 and f["hits"] == 7 and find("repeated", one="h") == {"h": list(range(1, 8))})

# ---- changes
was = root / "CO/Lecture 1.pdf"
now = root / "CO/Lectures/Pipelines.pdf"
now.parent.mkdir()
os.replace(was, now)
db.update_item("a", local_path=str(now), title="Lecture 1 - Pipelines")
check("moved and renamed: still found at once, with the new name", search.find(s, db, server.syncer, "prediction")["files"][0]["name"] == "Pipelines.pdf")
update()
check("...and not read again", read == [])
now.write_bytes(pdf("Entirely new caches chapter"))
update()
check("updated: read again, the old words are gone", read == ["a"] and find("caches") == {"a": [1]} and find("prediction") == {})
(root / "CO/Lecture 5.pdf").unlink()
update()
check("deleted: gone from the results", find("repeated") == {})
office.cache_dir().mkdir(parents=True, exist_ok=True)
office.cached_pdf(deck).write_bytes(pdf("Multicast routing slides"))
update()
check("PowerPoint: found once it was previewed as PDF", read == ["f"] and find("multicast") == {"f": [1]})
office.cached_pdf(deck).unlink()
update()
check("...also when the preview was cleaned up since", find("multicast") == {"f": [1]} and search.status(s, db)["office"] == 0)
check("your folder: nothing made or changed in it", all(p.stat().st_mtime_ns == t for p, t in before.items() if p.is_file() and p not in (was, now)) and {p.name for p in root.rglob("*") if p.is_file()} <= {"Pipelines.pdf", "Sheet 2 Solution.pdf", "Lecture 4.pdf", "Scan.pdf", "Broken.pdf", "Lecture 9.pptx", "Gone.pdf"})

# ---- a damaged index
for x in ("-wal", "-shm"):
    Path(str(index) + x).unlink(missing_ok=True)
index.write_bytes(b"garbage" * 4000)
check("damaged index: no error, just no results", find("congestion") == {})
index.write_bytes(b"garbage" * 4000)
update()
check("...and it's made again", sorted(read) == ["a", "b", "c", "d", "e"] and set(find("congestion")) == {"b", "c"})

# ---- through the server, with an older semester
data = s.data
data["semesters"]["77"] = {**data["semesters"][sem], "number": 4, "name": "Semester 4", "cms": "60", "db": "cmssync-77.db", "archived": True,
                           "root_folder": str(TMP / "Semester 4"), "courses": {"9-60": {"code": "MATH301", "folder": "Math", "folder_mode": "manual"}}}
s.save()
s4, db4, _ = sems.get("77")
put("a", "Tutorial 6", "Math/Tutorial 6.pdf", pdf("Fourier and congestion"), course="9-60", to=db4, base=TMP / "Semester 4")
search.update(search.index_file("77"), search.listed(s4, db4))
web_server = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, log_level="error"))
threading.Thread(target=web_server.run, daemon=True).start()
while not web_server.started:
    time.sleep(0.05)
URL = f"http://127.0.0.1:{web_server.servers[0].sockets[0].getsockname()[1]}"
web = requests.Session()
web.headers["X-Token"] = server.TOKEN


def ask(**kw):
    r = web.get(URL + "/api/search", params=kw)
    return r.json() if r.status_code == 200 else r


r = ask(q="congestion")
check("the page asks: this semester only", r["words"] == ["congestion"] and [x["id"] for x in r["semesters"]] == [sem])
r = ask(q="congestion", everywhere=True)
check("all semesters: this one first, then the others", [(x["id"], [f["course"] for f in x["files"]]) for x in r["semesters"]][1] == ("77", ["Math"]) and r["semesters"][0]["id"] == sem)
check("all pages of one file in another semester", ask(q="fourier", one="a", sem="77")["semesters"][0]["files"][0]["title"] == "Tutorial 6")
r = web.get(URL + "/api/search/status", params={"everywhere": True}).json()
check("how far it is, per semester, with the courses to choose from", [x["name"] for x in r][1] == "Semester 4" and r[1]["done"] == 1 and r[1]["courses"] == [{"key": "9-60", "label": "Math"}])
check("not without the page's token", requests.get(URL + "/api/search?q=x").status_code == 403)

# ---- the background reader
for p in (index, search.index_file("77")):
    search._delete(p)
app = desktop.DesktopApp(server, 0, TMP / "running.json", True, False)       # made, not started
check("the app has the reader ready", isinstance(app._search, search.Watcher))
w = search.Watcher(sems)
t = time.time()
w.look()
check(f"the app reads both semesters in the background ({time.time() - t:.1f} s)", set(find("congestion")) == {"b", "c"} and search.index_file("77").exists())
runs = []
real, search.start_reader = search.start_reader, lambda *a, **k: runs.append(a[0]) or real(*a, **k)
w.look()
check("nothing changed: nothing started", runs == [])
put("k", "Lecture 6", "CO/Lecture 6.pdf", pdf("Virtual memory"))
server.syncer.progress["running"] = True
w.look()
check("not during a check or download", runs == [])
server.syncer.progress["running"] = False
w.look()
check("after a download, the new file can be found", runs == [sem] and find("virtual") == {"k": [1]})
away = root.with_name("Semester 6 away")
os.replace(root, away)
w.look()
check("folder renamed: nothing is forgotten", runs == [sem] and index.exists())
os.replace(away, root)
if os.name == "nt":
    import msvcrt
    busy = put("m", "Lecture 7", "CO/Lecture 7.pdf", pdf("Paging and segmentation"))
    with open(busy, "r+b") as f:
        size = busy.stat().st_size
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, size)
        w.look()
        n = len(runs)
        w.look()
        check("open in another program: waits, without trying all the time", search.status(s, db)["waiting"] == 1 and len(runs) == n and find("paging") == {})
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, size)
    w.LOOK_WELL = 0
    w.look()
    check("...and is read once it's closed", find("paging") == {"m": [1]} and search.status(s, db)["waiting"] == 0)
search.start_reader = real

# a file that takes forever, and an app that stops: the reader is a real second program here
slow = TMP / "slow.py"
slow.write_text(f"import sys, time\nsys.path.insert(0, {str(REPO)!r})\nfrom cmssync import search\nreal = search.read_pdf\n"
                "search.read_pdf = lambda p: time.sleep(60) if 'Lecture 6' in p else real(p)\nsys.exit(search.reader_main(sys.argv[2]))\n")
target, search.shortcuts.target = search.shortcuts.target, lambda: (sys.executable, f'"{slow}"', str(REPO), "")
search._delete(index)
p = search.start_reader(sem, search.listed(s, db), limit=5)       # not less: on a busy PC an ordinary file takes seconds
check("a file that takes too long is given up", p.wait(60) == search.TIMED_OUT and search.status(s, db)["failed"] >= 1)
p = search.start_reader(sem, search.listed(s, db), limit=30)
check("...and the others go on without it", p.wait(60) == 0 and search.status(s, db)["waiting"] == 0 and set(find("congestion")) == {"b", "c"})
search._delete(index)
parent = subprocess.run([sys.executable, "-c", f"""
import sys; sys.path.insert(0, {str(REPO)!r})
from cmssync import search, server
search.shortcuts.target = lambda: (sys.executable, {str(slow)!r}, {str(REPO)!r}, "")
print(search.start_reader({sem!r}, search.listed(server.settings, server.db)).pid, flush=True)
import time; time.sleep(1.5)
import os; os._exit(0)"""], capture_output=True, text=True, timeout=30)
pid = parent.stdout.split()[-1] if parent.stdout else "0"
time.sleep(1.5)
left = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout if os.name == "nt" else ""
check(f"the app is gone: the reader stops too (it was {pid})", pid != "0" and pid not in left)
search.shortcuts.target = target

index.touch()           # the stopped reader above may not have made it yet, on a busy PC
sems.delete("77")
check("a deleted semester's index goes too", not search.index_file("77").exists())
check("the other semester's stays", index.exists())
check("and so do its files", (TMP / "Semester 4/Math/Tutorial 6.pdf").exists())
with closing(sqlite3.connect(index)) as c:
    check("the index is sound", c.execute("PRAGMA quick_check").fetchone()[0] == "ok")

print("\nALL GOOD" if ok else "\nSOMETHING FAILED")
sys.exit(0 if ok else 1)
