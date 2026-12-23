# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end test of notes on PDFs, studied ticks and deadlines. Runs on its own: no CMS, temp folders.

1. notes: saved per page and per version of the file; the PDF itself never changes
2. "Export annotated copy": drawn into a new PDF; asks before replacing; never a course file
3. the CMS updated a file with notes: old version, keep on the new one, or stop asking
4. studied ticks stay after an update and a look at the folder
5. deadlines: reading dates, both places on the CMS, no date, the same one twice
6. your own deadlines and exams; a check never undoes what you changed or deleted
"""
import datetime as dt
import io
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

import requests
import uvicorn
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TMP = Path(tempfile.mkdtemp())
os.environ["CMSSYNC_HOME"] = str(TMP / "appdata")
from cmssync import deadlines, notes, server  # noqa: E402
from cmssync.sync import sha256_file  # noqa: E402

ok = True


def check(label, cond):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label)


def pdf(n, note=False):
    """n blank pages; with note=True a comment on page 1, the way pdf.js adds one."""
    w = PdfWriter()
    for _ in range(n):
        w.add_blank_page(300, 400)
    if note:
        nums = lambda *a: ArrayObject(FloatObject(x) for x in a)  # noqa: E731
        look = DecodedStreamObject()
        look.set_data(b"1 0 0 RG 0 0 m 50 20 l S")
        look.update({NameObject("/BBox"): nums(0, 0, 50, 20)})
        w.pages[0][NameObject("/Annots")] = ArrayObject([w._add_object(DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Ink"),
            NameObject("/Rect"): nums(100, 200, 150, 220),
            NameObject("/AP"): DictionaryObject({NameObject("/N"): w._add_object(look)})}))])
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


db, sy = server.db, server.syncer
root = TMP / "Semester"
folder = root / "Optics" / "Lectures"
folder.mkdir(parents=True)
server.settings["root_folder"] = str(root)
server.settings["courses"] = {"1-1": {"name": "Optics", "folder": "Optics", "enabled": True}}
f = folder / "Lecture 1, part a.pdf"
f.write_bytes(pdf(5))
db.upsert_item({"content_id": "1", "course_key": "1-1", "title": "Lecture 1", "ext": ".pdf", "status": "have", "week": "Week 1", "category": "", "description": "",
                "url": "u1", "local_path": str(f), "sha256": sha256_file(f), "size": f.stat().st_size})
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="warning"))
threading.Thread(target=srv.run, daemon=True).start()
while not srv.started:
    time.sleep(0.05)
H = {"X-Token": server.TOKEN}


def get(path):
    return requests.get(f"http://127.0.0.1:{port}/api/{path}", headers=H, timeout=20)


def post(path, body=None, data=None):
    return requests.post(f"http://127.0.0.1:{port}/api/{path}", headers=H, timeout=20,
                         **({"data": data} if data is not None else {"json": body or {}}))


def item(cid="1"):
    return next(i for i in get("items").json() if i["content_id"] == cid)


print("1) notes")
sha = sha256_file(f)
got = get("items/1/notes").json()
check("none yet", got == {"sha": sha, "pages": {}, "old": None} and item()["notes"] == 0)
post("items/1/notes", {"sha": sha, "pages": {"0": [{"value": "é"}, {"value": "b"}], "4": [{"value": "c"}]}})
post("items/1/notes", {"sha": sha, "pages": {"0": [{"value": "é"}]}})
check("only the pages sent are replaced", get("items/1/notes").json()["pages"] == {"0": [{"value": "é"}], "4": [{"value": "c"}]})
check("the list knows how many, and that you've seen the file", item()["notes"] == 2 and item()["seen_app"])
check("the PDF didn't change", sha256_file(f) == sha)
bad = [post("items/1/notes", b).status_code for b in ({}, {"sha": "x", "pages": {}}, {"sha": sha, "pages": {"a": []}},
                                                      {"sha": sha, "pages": {"0": "x"}}, {"sha": sha, "pages": {"0": ["x"]}})]
check(f"nonsense is refused ({bad})", bad == [400] * 5 and post("items/9/notes", {"sha": sha, "pages": {}}).status_code == 404)
check("not without the token", requests.get(f"http://127.0.0.1:{port}/api/items/1/notes", timeout=9).status_code == 403)

print("2) exported copy")
copy = folder / "Lecture 1, part a (annotated).pdf"
r = post(f"items/1/export?sha={sha}", data=pdf(5, note=True)).json()
page = PdfReader(copy).pages[0]
check(f"made next to the original ({r})", r["ok"] and r["flat"] and r["name"] == copy.name and sha256_file(f) == sha)
check("the note is part of the page, not a comment", "/Annots" not in page and b"/CMSSyncNote0 Do" in page.get_contents().get_data())
before = copy.read_bytes()
r = post(f"items/1/export?sha={sha}", data=pdf(5)).json()
check("a second time it asks first", r == {"ok": False, "exists": copy.name} and copy.read_bytes() == before)
r = post(f"items/1/export?sha={sha}&overwrite=true", data=pdf(5)).json()
check("yes: replaced", r["ok"] and copy.read_bytes() != before)
check("not a PDF, or another version of the file: refused",
      [post(f"items/1/export?sha={s}&overwrite=true", data=d).status_code for s, d in ((sha, b"hello"), ("0" * 64, pdf(5)))] == [400, 409])
check("no half-written files left", not list(folder.glob("*.part")))
sy.scan_local()
known = {Path(x["path"]).name for x in db.q("SELECT path FROM local_files")}
check(f"a look at the folder skips it ({sorted(known)})", f.name in known and copy.name not in known)
db.upsert_item({"content_id": "2", "course_key": "1-1", "title": "Lecture 1, part a (annotated)", "ext": ".pdf", "status": "missing",
                "url": "u2", "local_path": str(folder / "elsewhere.pdf"), "sha256": sha256_file(copy), "size": copy.stat().st_size})
sy.rescan()
check("never taken for a missing course file", item("2")["status"] == "missing")
check("nor matched by name", sy._match_existing(db.one("SELECT * FROM items WHERE content_id='2'"), copy, copy.stat().st_size) is None)
db.x("DELETE FROM items WHERE content_id='2'")
moved = folder.parent / copy.name
shutil.move(copy, moved)
sy.scan_local()
check("also after you move it", moved.name not in {Path(x["path"]).name for x in db.q("SELECT path FROM local_files")})
copy.write_bytes(b"my own file")
db.x("DELETE FROM exports")
r = post(f"items/1/export?sha={sha}", data=pdf(5)).json()
check(f"your own file with that name is left alone ({r['name']})", r["ok"] and r["name"].endswith("(2).pdf") and copy.read_bytes() == b"my own file")
copy.unlink()

print("3) updated on the CMS")
post("items/1/studied", {"on": True})
check("ticked: nothing to re-check", item()["recheck"] is None)


class Cms:
    def download(self, url, dest):
        Path(dest).write_bytes(pdf(3))


sy.apply_update(Cms(), db.one("SELECT * FROM items WHERE content_id='1'"))
new = sha256_file(f)
got = get("items/1/notes").json()
check("new version: empty, and it says the notes are on the old one", new != sha and got["sha"] == new and got["pages"] == {}
      and got["old"] == {"sha": sha, "count": 2, "file": True})
check("still listed as annotated", item()["notes"] == 2)
check("old version with its notes", len(PdfReader(io.BytesIO(get(f"items/1/file?version={sha}").content)).pages) == 5
      and get(f"items/1/notes?version={sha}").json()["pages"].keys() == {"0", "4"})
check("a version that doesn't exist: refused", get(f"items/1/file?version={'0' * 64}").status_code == 404)
post("items/1/notes", {"sha": new, "pages": {"0": [{"value": "new"}]}})
r = post("items/1/notes/carry", {"from": sha, "n_pages": 3}).json()
got = get("items/1/notes").json()
check(f"kept on the new version, page by page ({r})", r == {"kept": 1, "lost": 1} and got["pages"] == {"0": [{"value": "new"}, {"value": "é"}]})
check("asked only once; the old version keeps its own", got["old"] is None and len(get(f"items/1/notes?version={sha}").json()["pages"]) == 2)
db.x("UPDATE annotations SET carried=0")
post("items/1/notes/carry", {"from": sha, "dismiss": True})
check("'Hide this' stops asking and copies nothing", get("items/1/notes").json() == got)

print("4) studied")
check("the tick stays after an update, marked to re-check", item()["studied"] and item()["recheck"])
db.upsert_item({**db.one("SELECT * FROM items WHERE content_id='1'"), "recheck": None})
sy.rescan()
check("both stay after a look at the folder and the next check", item()["studied"] and item()["recheck"])
post("items/1/view", {"page": 2})
check("looking at the old version, or a page number, doesn't clear it", item()["recheck"])
post("items/1/view", {"opened": True})
check("opening the new version does; the tick stays", item()["recheck"] is None and item()["studied"])


class Cms2:
    pages = 4

    def download(self, url, dest):
        Path(dest).write_bytes(pdf(self.pages))


def update(pages):
    Cms2.pages = pages
    return sy.apply_update(Cms2(), db.one("SELECT * FROM items WHERE content_id='1'"))["result"]


f.write_bytes(pdf(3))
db.update_item("1", sha256=sha256_file(f))
same = f.read_bytes()
Cms2.download = lambda self, url, dest: Path(dest).write_bytes(same)
check("the same file uploaded again: no marker", update(3) == "same_content" and item()["recheck"] is None)
Cms2.download = lambda self, url, dest: Path(dest).write_bytes(pdf(self.pages))
update(4)
check("updated again: marked", item()["recheck"])
post("items/1/studied", {"on": True})
check("ticking it again clears it", item()["recheck"] is None and item()["studied"])
update(6)
last = db.one("SELECT id FROM activity WHERE action='replaced' ORDER BY id DESC")["id"]
import cmssync.sync as sync_module  # noqa: E402
sync_module._trash = os.remove       # not into your Recycle Bin
check("Undo the update: the version you studied is back, no marker",
      item()["recheck"] and sy.action_undo(last).get("ok") and item()["recheck"] is None and item()["studied"])
f.unlink()
update(7)
check("the file was gone and came back different: marked too", Path(item()["local_path"]).exists() and item()["recheck"])
post("items/1/studied", {"on": False})
update(8)
check("not ticked: an update marks nothing", item()["recheck"] is None)
check("unticked", item()["studied"] is None and post("items/9/studied", {"on": True}).status_code == 404)

print("5) reading deadlines")
near = dt.date(2026, 12, 1)
for text, want in {"Deadline: Saturday, November 21st, 2026": "2026-11-21", "Deadline: Wednesday 9/12": "2026-12-09",
                   "Due 8/12 @ 11:59 PM": "2026-12-08T23:59", "Deadline is 5 Jan at midnight": "2027-01-05T23:59",
                   "Submission date 2026-12-20 14:30": "2026-12-20T14:30", "Deadline: 31/11": None,
                   "The deadline will be announced": None, "Sheet 3/12 due 10.12.2026": "2026-12-10"}.items():
    check(f"{text!r} -> {want}", deadlines.parse_date(text, near) == want)
for today, text, want in ((dt.date(2026, 12, 22), "Deadline for milestone 1 is 22/9 at 12 midnight", "2026-09-22T23:59"),
                          (dt.date(2026, 12, 22), "Deadline: 5 Jan", "2027-01-05"), (dt.date(2027, 1, 3), "Deadline: 14/11", "2026-11-14")):
    check(f"announcement read on {today}: {text!r} -> {want}", deadlines.parse_date(text, today, ahead=False) == want)
got = deadlines.from_page('<div id="x_desc"><p>The Quiz content includes all</p><p>Deadline for milestone 1 is 22/9/2026</p><p>Deadline for the report: 3/10/2026</p></div>', "k")
check(f"'Deadline for ...' names itself ({[g['title'] for g in got]})", [g["title"] for g in got] == ["Milestone 1", "Report"])
PAGE = """<div id="x_desc"><p>Part1 submission</p><p>Deadline: Saturday, November 21st, 2026</p>
<p>Project report</p><p>Deadline: to be announced</p><p>No late submissions after the deadline</p></div>"""
db.x("UPDATE items SET title='Part 1 Submission', description='Deadline: 21/11/2026' WHERE content_id='1'")
sy.find_deadlines("1-1", PAGE)
lst = get("deadlines").json()
check(f"found once, though it's in two places; no date: text only ({[(d['title'], d['due']) for d in lst]})",
      [(d["title"], d["due"]) for d in lst] == [("Part1 submission", "2026-11-21"), ("Project report", None)]
      and "to be announced" in lst[1]["text"])

print("6) yours")
m1, rep = lst
post("deadlines", {"id": rep["id"], "title": "Report", "course_key": "1-1", "due": "2026-12-30T12:00"})
post(f"deadlines/{m1['id']}/delete")
r = post("deadlines", {"title": "Quiz 2", "course_key": "1-1", "due": "2026-12-26", "kind": "exam"}).json()
sy.find_deadlines("1-1", PAGE.replace("to be announced", "20/12/2026"))
check("what a check finds is never an exam: those are only yours", {r["kind"] for r in db.q("SELECT kind FROM deadlines WHERE source<>'you'")} == {"deadline"})
lst = get("deadlines").json()
check(f"a check keeps your change, your exam, and what you deleted deleted ({[(d['title'], d['due'], d['kind']) for d in lst]})",
      [(d["title"], d["due"], d["kind"]) for d in lst] == [("Quiz 2", "2026-12-26", "exam"), ("Report", "2026-12-30T12:00", "deadline")])
post(f"deadlines/{m1['id']}/restore")
check("Undo brings it back", "Part1 submission" in [d["title"] for d in get("deadlines").json()])
soon = dt.date.today() + dt.timedelta(12)
says = lambda *lines: [(d["title"], d["due"], d.get("kind")) for d in deadlines.from_page('<div id="x_desc">' + "".join(f"<p>{x}</p>" for x in lines) + "</div>", "k")]
on = f"{soon.day}/{soon.month}/{soon.year}"
check("an exam in an announcement: only something to confirm", says(f"Quiz 2 will be held on {on} at 9:00 am") == [("Quiz 2", soon.isoformat() + "T09:00", "maybe")]
      and says(f"The midterm is on {soon.day} {soon.strftime('%B')} {soon.year}") == [("Midterm", soon.isoformat(), "maybe")] and says(f"Final exam: {on}") == [("Final", soon.isoformat(), "maybe")])
check("not without a date, when it's over, or about grades", not says("Quiz 2 covers lectures 1-3", "Quiz 2 is worth 7.5%", "Quiz 3 was on 1/2/2020", f"Quiz 1 grades are out since {on}", "Final Project"))
check("a deadline stays a deadline", [k for *_, k in says(f"Quiz 2 report deadline: {on}")] == [None])
db_x = server.db
deadlines.save_found(db_x, "exam-test", deadlines.from_page(f'<div id="x_desc"><p>Quiz 2 will be on {on}</p></div>', "exam-test"), "page")
ask = [d for d in deadlines.maybe(db_x) if d["course_key"] == "exam-test"]
check("it isn't in the list of exams until you confirm", len(ask) == 1 and not [d for d in deadlines.shown(db_x) if d["course_key"] == "exam-test"])
db_x.x("INSERT INTO deadlines (course_key,title,due,text,kind,source,edited,created) VALUES ('exam-test','Quiz 2',?,'','exam','you',1,0)", (soon.isoformat(),))
check("kept as hidden, so version 1.0 doesn't show it as a deadline", all(r["hidden"] == 1 for r in db_x.q("SELECT hidden FROM deadlines WHERE kind='maybe'")))
check("you have it already: no question", not [d for d in deadlines.maybe(db_x) if d["course_key"] == "exam-test"])
db_x.x("DELETE FROM deadlines WHERE course_key='exam-test'")
sample = [(d["title"], d["due"]) for d in deadlines.from_page((Path(__file__).parent / "sample_course_page.htm").read_text(encoding="utf-8"), "61-70")]
check(f"the test page's announcements: {sample}", sample == [("Tiny compiler, part 1 (see the starter kit)", "2025-12-10"), ("Assignment 2 (five short puzzles)", "2025-11-16"), ("Assignment 1 (three warm-up puzzles)", "2025-10-26T23:59")])
bad = [post("deadlines", {"title": "x", "course_key": "1-1", "due": "2026-12-01", **b}).status_code
       for b in ({"title": " "}, {"course_key": "7"}, {"due": "2026-02-30"}, {"due": "soon"}, {"due": None, "kind": "exam"})]
check(f"nonsense is refused ({bad})", bad == [400] * 5)

srv.should_exit = True
print("\nALL GOOD" if ok else "\nFAILED")
sys.exit(0 if ok else 1)
