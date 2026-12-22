# SPDX-License-Identifier: GPL-3.0-or-later
"""Folder layouts, and reorganizing the files you already have. Runs on its own: no CMS, a temp folder.

1. where files go in every layout    2. patterns that can't be used    3. the preview    4. moving    5. undo
6. a file that's open, an archived semester, the next semester
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TMP = Path(tempfile.mkdtemp())
os.environ["CMSSYNC_HOME"] = str(TMP / "appdata")

import requests  # noqa: E402
import uvicorn  # noqa: E402

from cmssync import layout as L, office, server  # noqa: E402
from cmssync import rules as R  # noqa: E402

ok = True


def check(label, cond):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label)


s, db, sy = server.settings, server.db, server.syncer
root = TMP / "Semester 6"
s["root_folder"] = str(root)
s["courses"] = {"1-70": {"code": "CSEN407", "folder": "CO", "folder_mode": "manual"}, "2-70": {"code": "ASTR503", "folder": "Telescopes", "folder_mode": "manual"}}
s["rules"] = {"custom": [{"course": "*", "match": "contains", "pattern": "Harmonic", "action": "save", "name": "{title}", "folder": "Extra"}]}


def item(cid, title, path=None, course="1-70", week=10, cat="", status="have", ext=".pdf", **kw):
    p = root / path if path else None
    if p:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(f"content of {cid}".encode())
    row = {"content_id": cid, "course_key": course, "title": title, "category": cat, "week": f"Week {week}: x" if week else "", "ext": ext,
           "url": f"http://cms.test/{cid}", "status": status, "local_path": str(p) if p else None, "first_seen": 1.0, **kw}
    db.x(f"INSERT INTO items ({','.join(row)}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))


item("a", "Lecture 10", "CO/Lecture 10.pdf", cat="Lecture slides")
item("b", "Sheet 9 (Solution)", "CO/my sheet nine answers.pdf", cat="Tutorial notes")            # your own name
item("c", "Milestone 1", "CO/Project/Milestone 1 Description.pdf", week=7)
item("d", "Assignment 1", "CO/Assignments/Assignment 1.pdf", week=3)                             # a subfolder you made
item("e", "Lecture 10", "Telescopes/Lecture 10.pdf", course="2-70", week=9)
item("f", "Lecture Slides: Comets", "Telescopes/Comets.pdf", course="2-70", week=0, cat="Lecture slides")
item("g", "Strange file", "_Inbox/CO/Strange file.pdf", status="review")
item("h", "Harmonic notes", "CO/Extra/Harmonic notes.pdf")
item("i", "Quiz 1", "CO/Old quiz/Quiz 1.pdf", override_name="Quiz 1", override_folder="Old quiz")       # you renamed it
item("n", "Lecture 11", status="pending_new", cat="Lecture slides", week=11)
(root / "CO" / "my notes.txt").write_text("mine")
(root / "CO" / "Lecture 10 (annotated).pdf").write_bytes(b"annotated copy")
notes_sha = "x"
db.x("INSERT INTO exports (path, sha256, made) VALUES (?,?,1)", (os.path.normcase(root / "CO" / "Lecture 10 (annotated).pdf"), notes_sha))
db.log("downloaded", "a", str(root / "CO" / "Lecture 10.pdf"), "", "Lecture 10")
sy.scan_local(); sy.replan_all()
db.x("UPDATE items SET sha256=(SELECT sha256 FROM local_files WHERE path=local_path)")      # as a check does
files = lambda: sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and "_CMS Sync backups" not in p.parts)
where = lambda cid: Path(db.one("SELECT local_path FROM items WHERE content_id=?", (cid,))["local_path"]).relative_to(root).as_posix()
lay = lambda preset, custom="", **types: L.clean({"preset": preset, "custom": custom, "types": types})
START, BYTES = files(), {p: (root / p).read_bytes() for p in files()}


def target(cid, layout):
    s["layout"] = layout
    row = db.one("SELECT * FROM items WHERE content_id=?", (cid,))
    return sy.rel_target(row, sy.plan_for(row)).replace("\\", "/")


print("1) where a file goes")
for name, layout, want in [
        ("one folder per course", lay("course"), "CO/Lecture 11.pdf"), ("course, type", lay("course_type"), "CO/Lectures/Lecture 11.pdf"),
        ("course, week", lay("course_week"), "CO/Week 11/Lecture 11.pdf"), ("type, course", lay("type_course"), "Lectures/CO/Lecture 11.pdf"),
        ("one folder", lay("flat"), "CO - Lecture 11.pdf"), ("own pattern", lay("custom", "{course}/{type}\\{week}"), "CO/Lectures/Week 11/Lecture 11.pdf"),
        ("type, course, week", lay("custom", "{type}\\{course}\\{week}"), "Lectures/CO/Week 11/Lecture 11.pdf"),
        ("own words", lay("custom", "Uni {week}\\{course}"), "Uni Week 11/CO/Lecture 11.pdf"), ("type folder renamed", lay("course_type", lecture="Slides"), "CO/Slides/Lecture 11.pdf")]:
    got = target("n", layout)
    check(f"{name}: {got}", got == want)
kinds = [R.kind_of({"title": t, "category": c}) for t, c in (("Sheet 9 (Solution)", "Tutorial notes"), ("Lab Manual 3", ""), ("Milestone 2", "Assignment"), ("Lecture Slides: Orbits", "Lecture slides"),
                                                            ("Problem Set 4", "Other"), ("Formula sheet", "Other"), ("Quiz 1", ""), ("Gearbox Problem", "Supplementary notes"))]
check(f"types: {kinds}", kinds == ["sheet", "lab", "project", "lecture", "sheet", "exam", "exam", "other"])
exams = ["Midterm Solution", "Quiz 1 Solution", "Quiz2", "Sample MIdterm", "Sample Exam Problems", "Formulae Sheet _Quiz2", "Final 2024 Solution", "Mid-term 2023", "Sample Final", "Finals 2023"]
check("exams: quizzes, midterms, finals, their solutions and formula sheets", [t for t in exams if R.kind_of({"title": t, "category": "Lecture slides"}) != "exam"] == [])
check("not exams: a final project, a plan, an example, a sheet about a quiz", [R.kind_of({"title": t, "category": "Other"}) for t in ("Final Project Description", "Quizzes & assignment Plan", "Example 3", "Sheet 4 before Quiz 2")] == ["project", "other", "other", "sheet"])
y = L.clean({"preset": "course_type", "types": {"exam": "Past exams"}}, server.SKIP_DIRS)
check("the Exams folder can be renamed like the others", L.clean({"preset": "course_type"}, server.SKIP_DIRS)["types"]["exam"] == "Exams" and L.auto_folder(y, "CO", "exam", 3).replace("\\", "/").endswith("Past exams"))
check("your rule's folder and your own rename stay your choice", target("h", lay("course_type")) == "CO/Extra/Harmonic notes.pdf" and target("i", lay("type_course")) == "Old quiz/CO/Quiz 1.pdf")
check("without a week", target("f", lay("course_week")).startswith("Telescopes/No week/"))

print("2) what can't be used")
for bad in ("D:\\x\\{course}", "\\{course}", "{course}\\{month}", "{course}\\..", "a|b\\{course}", "_Inbox\\{course}", "{course", ""):
    try:
        lay("custom", bad); check(f"refused: {bad}", False)
    except L.LayoutError as e:
        check(f"refused: {bad!r} ({e})", True)
try:
    L.clean({"preset": "type_course", "types": {"other": "_Old versions"}}, server.SKIP_DIRS); check("a type folder can't be the app's own", False)
except L.LayoutError:
    check("a type folder can't be the app's own", True)
s["layout"] = {}

print("3) the preview")
srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=8794, log_level="warning"))
threading.Thread(target=srv.run, daemon=True).start()
while not srv.started:
    time.sleep(0.05)


def call(path, body=None):
    r = requests.request("GET" if body is None else "POST", "http://127.0.0.1:8794/api/" + path, json=body, headers={"X-Token": server.TOKEN}, timeout=20)
    return r.status_code, r.json()


code, p = call("layout/preview", {"layout": {"preset": "course_type"}})
moves = {m["from"].replace("\\", "/"): m["to"].replace("\\", "/") for m in p["moves"]}
check("nothing moved, nothing saved", files() == START and s["layout"] == {})
check("lectures, sheets under your own name, assignments", moves["CO/Lecture 10.pdf"] == "CO/Lectures/Lecture 10.pdf" and moves["CO/my sheet nine answers.pdf"] == "CO/Sheets/my sheet nine answers.pdf")
check("the annotated copy goes along", moves["CO/Lecture 10 (annotated).pdf".lower() if "co/lecture 10 (annotated).pdf" in moves else "CO/Lecture 10 (annotated).pdf"].lower() == "co/lectures/lecture 10 (annotated).pdf")
check(f"what stays: {p['stay']} course files, {p['others']} of yours", p["stay"] == 5 and p["others"] == 1 and not any("Inbox" in m or "my notes" in m or "Extra" in m for m in moves))
check("without the preview you agreed to: refused", call("layout", {"layout": {"preset": "course_type"}, "reorganize": True, "sig": "old"})[0] == 409 and files() == START)
code, r = call("layout", {"layout": {"preset": "course_type"}})
check("new files only: nothing moves, the next file knows its place", code == 200 and files() == START and [i["place"] for i in call("items")[1] if i["content_id"] == "n"] == ["CO\\Lectures\\Lecture 11.pdf"])

print("4) moving")
call("layout", {"layout": {"preset": "course"}})
p = call("layout/preview", {"layout": {"preset": "type_course"}})[1]
code, r = call("layout", {"layout": {"preset": "type_course"}, "reorganize": True, "sig": p["sig"]})
check(f"{r}", code == 200 and r["moved"] == len(p["moves"]) == 9 and not r["failed"])
print("     " + "\n     ".join(files()))
check("every file is there once, with the same content", sorted(BYTES.values()) == sorted((root / f).read_bytes() for f in files()))
check("the app knows where they are", where("a") == "Lectures/CO/Lecture 10.pdf" and where("e") == "Lectures/Telescopes/Lecture 10.pdf" and all(os.path.isfile(i["local_path"]) for i in db.q("SELECT * FROM items") if i["local_path"]))
check("yours and _Inbox didn't move, emptied folders are gone", (root / "CO/my notes.txt").exists() and where("g") == "_Inbox/CO/Strange file.pdf" and not (root / "Telescopes").exists() and not (root / "CO/Project").exists())
check("a backup was made first", list((root / "_CMS Sync backups").glob("*.zip")))
check("the annotated copy is still known", db.one("SELECT path FROM exports")["path"] == os.path.normcase(root / "Lectures" / "CO" / "Lecture 10 (annotated).pdf"))
before = [dict(x) for x in db.q("SELECT content_id, status, local_path FROM items ORDER BY content_id")]
sy.scan_local(); sy.relocate_moved()
check("a look at the folder finds nothing missing or moved", before == db.q("SELECT content_id, status, local_path FROM items ORDER BY content_id"))
check("the type folders aren't taken for course folders", {c["folder"] for c in sy.assign_folders().values()} == {"CO", "Telescopes"})
check("a file you have is recognised in the new place", sy._match_existing({**db.one("SELECT * FROM items WHERE content_id='n'")}, root / "none.pdf", None) is None
      and L.in_course("Lectures/CO/x.pdf", "CO") and L.in_course("CO - x.pdf", "co") and not L.in_course("Lectures/Telescopes/CO.pdf", "CO"))
acts = call("activity")[1]
check("one entry in Activity, with its files", [a["action"] for a in acts].count("reorg") == 1 and "reorganized" not in [a["action"] for a in acts] and len(call("activity?run=" + acts[0]["run_id"])[1]) == 9)
first = acts[0]
p = call("layout/preview", {"layout": {"preset": "flat"}})[1]
call("layout", {"layout": {"preset": "flat"}, "reorganize": True, "sig": p["sig"]})
check("all in one folder, the course in the name", where("a") == "CO - Lecture 10.pdf" and where("e") == "Telescopes - Lecture 10.pdf")
check("a rename there doesn't double the course", sy.action_rename("a", "Lecture 10", "", False)["ok"] and where("a") == "CO - Lecture 10.pdf")
check("the earlier one can't be undone before this one", call(f"undo/{first['id']}", {})[0] == 200 and "after this" in call(f"undo/{first['id']}", {})[1]["error"])

print("5) undo")
call(f"undo/{call('activity')[1][0]['id']}", {}) if call("activity")[1][0]["action"] == "reorg" else None
last = next(a for a in call("activity")[1] if a["action"] == "reorg" and not a["undone"])
if last["id"] != first["id"]:
    call(f"undo/{last['id']}", {})
check("back to type, course: the layout too", where("a") == "Lectures/CO/Lecture 10.pdf" and s["layout"]["preset"] == "type_course")
db.x("UPDATE items SET override_name=NULL, override_folder=NULL WHERE content_id='a'")
check("undone", call(f"undo/{first['id']}", {})[1].get("ok"))
check("every file is back where it was", files() == START and BYTES == {f: (root / f).read_bytes() for f in files()} and s["layout"]["preset"] == "course")
check("folders that became empty are gone", not (root / "Lectures").exists())
dl = db.one("SELECT * FROM activity WHERE action='downloaded'")
check("Undo of the old download still points to the file", dl["path"] == str(root / "CO" / "Lecture 10.pdf"))

print("6) open files, the same name twice, archived, next semester")
p = call("layout/preview", {"layout": {"preset": "course_type"}})[1]
with open(root / "CO" / "Lecture 10.pdf", "rb"):
    r = call("layout", {"layout": {"preset": "course_type"}, "reorganize": True, "sig": p["sig"]})[1]
check(f"a file that's open stays, no second copy: {r['failed']}", len(r["failed"]) == 1 and where("a") == "CO/Lecture 10.pdf" and not (root / "CO/Lectures/Lecture 10.pdf").exists() and where("b") == "CO/Sheets/my sheet nine answers.pdf")
p = call("layout/preview", {"layout": {"preset": "course_type"}})[1]
check("the same layout again moves the rest", [Path(m["from"]).name for m in p["moves"]][:1] == ["Lecture 10.pdf"])
while any(a["action"] == "reorg" and not a["undone"] for a in call("activity")[1]):
    call(f"undo/{next(a for a in call('activity')[1] if a['action'] == 'reorg' and not a['undone'])['id']}", {})
check("undone again", files() == START)


def go(preset, **more):
    p = call("layout/preview", {"layout": {"preset": preset}})[1]
    return call("layout", {"layout": {"preset": preset}, "reorganize": True, "sig": p["sig"], **more})[1]


def undo_all():
    while (a := next((a for a in call("activity")[1] if a["action"] == "reorg" and not a["undone"]), None)):
        call(f"undo/{a['id']}", {})


for frm, to_, there in (("course_type", "course", "CO/Lecture 10.pdf"), ("flat", "course_type", "CO/Lectures/Lecture 10.pdf")):
    go(frm); at = where("a")
    for _ in range(2):                                  # open during the first try, and the second
        with open(root / at, "rb"):
            go(to_)
    check(f"{frm} to {to_}: left behind while it was open", where("a") == at)
    go(to_)
    check("...and moved by using the same layout again", where("a") == there)
    undo_all()
    check("...and all of it undone", files() == START)
item("p", "Tutorial 2", "CO/Tutorial 2.pptx", ext=".pptx")
office.cache_dir().mkdir(parents=True, exist_ok=True)
office.cached_pdf(root / "CO/Tutorial 2.pptx").write_bytes(b"%PDF made by Office")
go("course_type")
check("the PDF made from a PowerPoint file is still used", office.cached_pdf(root / "CO/Tutorials/Tutorial 2.pptx").is_file())
os.replace(root / "CO/Lectures/Lecture 10.pdf", root / "CO/Lectures/mine.pdf"); sy.rescan()
(root / "CO/Lectures/Lecture 10.pdf").write_bytes(b"another file with that name")
from cmssync.semesters import relink  # noqa: E402
new_root = root.with_name("Semester 5 renamed")
os.rename(root, new_root); relink(sy, str(new_root)); root = new_root
res = call(f"undo/{next(a for a in call('activity')[1] if a['action'] == 'reorg' and not a['undone'])['id']}", {})[1]
check(f"undone after the main folder was renamed: {res}", res.get("ok") and where("b") == "CO/my sheet nine answers.pdf" and s["layout"]["preset"] == "course")
check("a file you renamed since stays, and one with its old name isn't touched", "1 file" in res["note"] and where("a") == "CO/Lectures/mine.pdf" and (root / "CO/Lectures/Lecture 10.pdf").read_bytes() == b"another file with that name")
check("the PDF of the PowerPoint file came back too", office.cached_pdf(root / "CO/Tutorial 2.pptx").is_file())
(root / "CO/Lectures/Lecture 10.pdf").unlink(); os.replace(root / "CO/Lectures/mine.pdf", root / "CO/Lecture 10.pdf"); sy.rescan()
for stale in ("Q:\\Old\\CO\\x.pdf", str(TMP / "Elsewhere" / "CO" / "x.pdf")):
    db.x("INSERT OR REPLACE INTO local_files (path,size,mtime,sha256) VALUES (?,777,1,'s')", (stale,))
(TMP / "Elsewhere" / "CO").mkdir(parents=True); (TMP / "Elsewhere" / "CO" / "x.pdf").write_bytes(b"x" * 777)
check("files remembered from another folder or drive aren't taken for yours", sy._match_existing(db.one("SELECT * FROM items WHERE content_id='n'"), root / "none.pdf", 777) is None)
item("j", "Lecture 3", "CO/A/Lecture 3.pdf"); item("k", "Lecture 3 [Updated]", "CO/B/Lecture 3.pdf")
to = {m["id"]: m["to"].replace("\\", "/") for m in call("layout/preview", {"layout": {"preset": "course_type"}})[1]["moves"]}
check("two files with one name: none is replaced", {to["j"], to["k"]} == {"CO/Lectures/Lecture 3.pdf", "CO/Lectures/Lecture 3 (2).pdf"})
check("same layout as now: your own subfolders are left alone", call("layout/preview", {"layout": {"preset": "course"}})[1]["moves"] == [])
s.sem()["archived"] = True
p = call("layout/preview", {"layout": {"preset": "course_week"}})[1]
body = {"layout": {"preset": "course_week"}, "reorganize": True, "sig": p["sig"]}
now = files()
check("archived: not without your OK", call("layout", body)[0] == 409 and files() == now)
check("archived: with it", call("layout", {**body, "archived_ok": True})[1]["moved"] == len(p["moves"]) and where("c") == "CO/Week 7/Milestone 1 Description.pdf")
check("and undone, while archived", call(f"undo/{call('activity')[1][0]['id']}", {})[1].get("ok") and files() == now)
s.sem()["archived"] = False
s["layout"] = lay("course_week"); s["found_semester"] = {"cms": "71", "courses": []}
s.sem().update(cms="70", number=5, name="Semester 5")
server.semesters.start(6, "Semester 6", str(TMP / "Next"))
new = server.semesters.settings.data["semesters"][server.semesters.active]
check("the next semester starts with the same layout", new["layout"]["preset"] == "course_week" and server.settings["layout"]["preset"] == "course_week")
shutil.rmtree(root)
r = requests.post("http://127.0.0.1:8794/api/layout/preview", json={"layout": {"preset": "flat"}}, headers={"X-Token": server.TOKEN, "X-Semester": "1"}, timeout=20)
check(f"folder gone: {r.json()}", r.status_code == 409 and "rename or move" in r.text)

print("\nALL GOOD" if ok else "\nSOME CHECKS FAILED")
sys.stdout.flush()
shutil.rmtree(TMP, ignore_errors=True)
os._exit(0 if ok else 1)
