# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end test of "which CMS files do I already have, and what will new ones be called".

Courses, titles, contents and sizes are invented, but the titles are built like real CMS titles. Runs on its own: a pretend CMS client, no server.

1. files no rule understands ("Gearbox Problem", "Lecture Slides: ...") are found under your own names
2. two CMS files never get the same name (Sheet 9 set, Lecture 14 Part 1/2, Assignment 2 - Problem 6)
3. "Assignment 2 - Problem 6" is never treated as a newer version of your Assignment 2.pdf
4. the same file uploaded twice counts as "Have it"
5. your naming exceptions: Engines & Power sheets, Telescopes lectures numbered by posting order
6. new files go in the subfolder where you keep their kind (Assignments/, Project/Milestone N/)
7. an update you haven't taken stays "Update waiting" on the next check; a file you saved after the
   upload (different size, same name) is yours, not an update
8. with Auto on, nothing you have is replaced or moved
9. a title with no type word is sorted by its CMS category; a name clash needs review instead
"""
import hashlib
import os
import time
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TMP = Path(tempfile.mkdtemp())
os.environ["CMSSYNC_HOME"] = str(TMP / "appdata")

from cmssync import rules as R  # noqa: E402
from cmssync.cms import Course  # noqa: E402
from cmssync.store import Settings, DB  # noqa: E402
from cmssync.sync import Syncer  # noqa: E402

ok = True


def check(label, cond):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label)


# ---------------------------------------------------------------- the pretend CMS
BASE = "http://cms.test"
SAME = {}                       # url -> url whose content it repeats (a file uploaded twice)


def data(url: str) -> bytes:
    url = SAME.get(url, url)
    h = hashlib.sha256(url.encode()).digest()
    return (url.encode() * 4000)[: 3000 + int.from_bytes(h[:3], "big") % 200000]


# code -> (cms id, name, folder, {week: [(title, category, ext, upload time)]}); the first item listed
# per week comes first on the page, like the real CMS (newest week on top)
COURSES = {
    "ENGR501": ("202", "Engine & Power", "Engines & Power", {
        9: [("Sheet 9 - Fuel Cycles", "Exercise", ".pdf", "2026-12-01T10_00_00"),
            ("Sheet 9 - Extra Problems", "Supplementary notes", ".pdf", "2026-12-01T10_01_00"),
            ("Sheet 9 - Solution", "Tutorial notes", ".pdf", "2026-12-02T10_00_00"),
            ("Sheet 9 - Solution (Supplementary Notes - part1)", "Supplementary notes", ".pdf", "2026-12-02T10_01_00"),
            ("Sheet 9 - Solution (Supplementary Notes - part2)", "Supplementary notes", ".pdf", "2026-12-02T10_02_00")],
        8: [("Lab 8 Slides", "Supplementary notes", ".pdf", "2026-11-20T10_00_00"),
            ("Gearbox Problem", "Supplementary notes", ".pdf", "2026-11-20T11_00_00"),
            ("Tutorial Notes - Belt Drive", "Tutorial notes", ".pdf", "2026-11-21T10_00_00")],
        1: [("Sheet 1: Revision on Unit Conversion", "Exercise", ".pdf", "2026-09-14T10_00_00"),
            ("Sheet 1 - Solution", "Tutorial notes", ".pdf", "2026-09-20T10_00_00")]}),
    "ASTR503": ("203", "Telescopes", "Telescopes", {
        11: [("Lecture Slides: Introduction to Comets (2)", "Lecture slides", ".ppt", "2026-12-01T13_25_25")],
        10: [("Lecture Slides: Introduction to Comets", "Lecture slides", ".ppt", "2026-12-01T16_08_43"),
             ("Milestone 2", "Project", ".pdf", "2026-11-25T10_00_04")],
        5: [("Milestone 1 Description deadline is 21/10", "Assignment", ".pdf", "2026-10-08T22_42_09"),
            ("Tutorial 4.1", "Tutorial notes", ".pptx", "2026-10-13T14_47_34")],
        2: [("Lecture Slides: Planet Names (1)", "Lecture slides", ".ppt", "2026-09-14T14_09_16"),
            ("Milestone 0", "Assignment", ".pdf", "2026-09-21T12_42_40")],
        1: [("Lecture Slides: Course Outline and Introduction", "Lecture slides", ".ppt", "2026-09-14T14_08_36")]}),
    "STAT502": ("201", "Statistics V", "Stat 5", {
        12: [("Assignment 2 - Problem 6", "Assignment", ".pdf", "2026-12-05T10_00_00"),
             ("Lecture 14: Part 2", "Lecture slides", ".pdf", "2026-12-04T10_00_00"),
             ("Lecture 14: Part 1", "Lecture slides", ".pdf", "2026-12-03T10_00_00"),
             ("Assignment 2", "Assignment", ".pdf", "2026-11-29T10_00_00")]}),
    "ARTS502": ("405", "Colour Theory", "Col Theory", {
        12: [("Final exam formula sheet", "Supplementary notes", ".pdf", "2026-12-06T10_00_00"),
             ("Formula Sheet of Final Exam", "Other", ".pdf", "2026-12-01T10_00_00"),
             ("Tutorial 4 slides", "Tutorial notes", ".pptx", "2026-12-01T11_00_00")]}),
    "CSEN407": ("61", "Compiler Optimization and Program Analysis", "CO", {
        6: [("Assignment 3", "Assignment", ".pdf", "2026-12-01T10_00_00"),
            ("Tutorial 5", "Tutorial notes", ".pptx", "2026-12-02T10_00_00")],
        3: [("Assignment 1", "Assignment", ".pdf", "2026-10-01T10_00_00"),
            ("Assignment 2", "Assignment", ".pdf", "2026-10-20T10_00_00")]}),
}
URL = {}                        # (code, title) -> url


def page(code: str) -> str:
    cms_id, name, _f, weeks = COURSES[code]
    html = f'<html><body><span id="ctl_LabelCourseName">(|{code}|) {name} ({cms_id})</span>'
    n = 0
    for w, items in weeks.items():
        cards = ""
        for title, cat, ext, ts in items:
            n += 1
            cid = f"{cms_id}{n:03d}"
            url = f"{BASE}/Uploads/70/{cms_id}/1/GUC_{cid}_{ts}{ext}"
            URL[(code, title)] = url
            cards += (f'<div class="card-body"><div id="content{cid}"><strong>{n} - {title}</strong> ({cat})</div>'
                      f'<div>desc</div><div><a class="btn contentbtn" data-contentid="{cid}" data-seen="no" '
                      f'href="{url}">Download Content</a></div></div>')
        html += f'<div class="card mb-5 weeksdata"><p>Week {w}: topic</p>{cards}</div>'
    return html + "</body></html>"


for c in COURSES:
    page(c)
SAME[URL[("ARTS502", "Final exam formula sheet")]] = URL[("ARTS502", "Formula Sheet of Final Exam")]
sizes = {u: len(data(u)) for u in URL.values() if u not in SAME}
assert len(set(sizes.values())) == len(sizes), "made-up sizes must differ"

downloads = []


class FakeClient:
    base = BASE

    def courses(self):
        return [Course(v[0], "1", k) for k, v in COURSES.items()]

    def course_page(self, course):
        return page(course.code)

    def head_size(self, url):
        return len(data(url))

    def download(self, url, dest):
        downloads.append(url)
        Path(dest).write_bytes(data(url))


# ---------------------------------------------------------------- the student's folder
root = TMP / "Semester 5"


def have(code, rel, title=None, content=None):
    p = root / COURSES[code][2] / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(content if content is not None else data(URL[(code, title)]))


have("ENGR501", "Sheet 1 - Revision on Unit Conversion.pdf", "Sheet 1: Revision on Unit Conversion")
have("ENGR501", "Sheet 1 - Solution.pdf", "Sheet 1 - Solution")
have("ENGR501", "Gearbox Problem.pdf", "Gearbox Problem")
have("ENGR501", "Tutorial Notes - Belt Drive.pdf", "Tutorial Notes - Belt Drive")
have("ASTR503", "Lecture 0 - Course Outline and Introduction.ppt", "Lecture Slides: Course Outline and Introduction")
have("ASTR503", "Lecture 1 - Planet Names (1).ppt", "Lecture Slides: Planet Names (1)")
have("ASTR503", "Project/Milestone 0/Milestone 0.pdf", "Milestone 0")
have("ASTR503", "Project/Milestone 1/Milestone 1 Description deadline is 21_10.pdf",
     "Milestone 1 Description deadline is 21/10")
have("STAT502", "Assignment 2.pdf", "Assignment 2")
have("ARTS502", "Final Exam Formula Sheet.pdf", "Formula Sheet of Final Exam")
have("CSEN407", "Assignments/Assignment 1.pdf", "Assignment 1")
have("CSEN407", "Assignments/Assignment 2.pdf", "Assignment 2")
have("CSEN407", "Tutorial 5.pptx", content=b"the version from before the re-upload" * 99)
os.utime(root / "CO" / "Tutorial 5.pptx", (time.mktime((2026, 10, 21, 17, 9, 0, 0, 0, -1)),) * 2)
have("ARTS502", "Tutorial 4.pptx", content=b"slides you opened and saved in PowerPoint" * 99)   # mtime: now


def snapshot():
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


before = snapshot()

s = Settings()
s["username"], s["root_folder"], s["base_url"] = "student.test", str(root), BASE
s["courses"] = {f"{v[0]}-1": {"code": k, "name": v[1], "folder": v[2], "folder_mode": "manual", "enabled": True,
                              "auto": False, "cms_id": v[0], "season_id": "1"} for k, v in COURSES.items()}
s["rules"] = {
    "course_overrides": {"ENGR501": {"sheet": {"name": "Sheet {n} - {topic}", "solution": "Sheet {n} - Solution"}}},
    "custom": [{"course": "ASTR503", "match": "regex", "pattern": r"^Lecture Slides\s*:\s*(.+)$", "action": "save",
                "name": "Lecture {seq} - {1}", "folder": "", "start": 0}],
}
db = DB()
sy = Syncer(s, db)
sy.client_factory = FakeClient


def item(code, title):
    return db.one("SELECT * FROM items WHERE url=?", (URL[(code, title)],))


def planned(code, title):
    r = item(code, title)
    return ((r["plan_folder"] + "/") if r["plan_folder"] else "") + r["plan_name"] + r["ext"]


# ---------------------------------------------------------------- names, without any CMS
print("0) names")
for title, want in [("Tutorial 4.1", "Tutorial 4.1"), ("Tutorial 4 slides", "Tutorial 4"),
                    ("Tutorial 7 - slides", "Tutorial 7"), ("Lab 8 Slides", "Lab 8"),
                    ("Tutorial 9 (double stars 2)", "Tutorial 9"),
                    ("Milestone 1 Description deadline is 21/10", "Milestone 1 Description")]:
    got = R.plan({"title": title, "category": "", "week": ""}, "X").name
    check(f"'{title}' -> '{want}' (got '{got}')", got == want)

# ---------------------------------------------------------------- 1st check, Auto off everywhere
print("1) first check, Auto off")
res = sy.run()
check(f"check finished without errors ({res})", "error" not in res and res.get("errors") == 0)
check("nothing downloaded, nothing on disk changed", not downloads and snapshot() == before)
for code, title in [("ENGR501", "Gearbox Problem"), ("ENGR501", "Tutorial Notes - Belt Drive"),
                    ("ASTR503", "Lecture Slides: Course Outline and Introduction"),
                    ("ASTR503", "Lecture Slides: Planet Names (1)"),
                    ("STAT502", "Assignment 2"), ("ARTS502", "Final exam formula sheet"),
                    ("ARTS502", "Formula Sheet of Final Exam"), ("CSEN407", "Assignment 1")]:
    r = item(code, title)
    check(f"Have it: {code} '{title}' ({r['status']})", r["status"] == "have")
p6 = item("STAT502", "Assignment 2 - Problem 6")
check(f"'Assignment 2 - Problem 6' is new, not an update of Assignment 2.pdf ({p6['status']})",
      p6["status"] == "pending_new" and not p6["local_path"])
t5 = item("CSEN407", "Tutorial 5")
check(f"CO Tutorial 5 re-upload: Update waiting ({t5['status']})", t5["status"] == "pending_update")
t4 = item("ARTS502", "Tutorial 4 slides")
check(f"Col Theory Tutorial 4 you saved after the upload: Have it ({t4['status']})", t4["status"] == "have")

names = {
    ("ENGR501", "Sheet 9 - Fuel Cycles"): "Sheet 9 - Fuel Cycles.pdf",
    ("ENGR501", "Sheet 9 - Extra Problems"): "Sheet 9 - Extra Problems.pdf",
    ("ENGR501", "Sheet 9 - Solution"): "Sheet 9 - Solution.pdf",
    ("ENGR501", "Sheet 9 - Solution (Supplementary Notes - part1)"): "Sheet 9 - Solution (Supplementary Notes - part1).pdf",
    ("ENGR501", "Lab 8 Slides"): "Lab/Lab 8.pdf",
    ("ASTR503", "Lecture Slides: Introduction to Comets"): "Lecture 2 - Introduction to Comets.ppt",
    ("ASTR503", "Lecture Slides: Introduction to Comets (2)"): "Lecture 3 - Introduction to Comets (2).ppt",
    ("ASTR503", "Milestone 2"): "Project/Milestone 2/Milestone 2 Description.pdf",
    ("STAT502", "Assignment 2 - Problem 6"): "Assignment 2 - Problem 6.pdf",
    ("STAT502", "Lecture 14: Part 1"): "Lecture 14 - Part 1.pdf",
    ("STAT502", "Lecture 14: Part 2"): "Lecture 14 - Part 2.pdf",
    ("CSEN407", "Assignment 3"): "Assignments/Assignment 3.pdf",
}
for (code, title), want in names.items():
    got = planned(code, title)
    check(f"{code} '{title}' -> {want}" + ("" if got == want else f"  (got {got})"), got == want)
c501 = [planned("ENGR501", t) for t, *_ in COURSES["ENGR501"][3][9]]
check("the five Sheet 9 files get five different names", len(set(c501)) == 5)

# ---------------------------------------------------------------- 2nd check: nothing flips
print("2) second check, Auto still off")
res = sy.run()
check("still no downloads, disk unchanged", not downloads and snapshot() == before)
check("CO Tutorial 5 is still 'Update waiting'", item("CSEN407", "Tutorial 5")["status"] == "pending_update")
check("Assignment 2 still Have it", item("STAT502", "Assignment 2")["status"] == "have")

# ---------------------------------------------------------------- Auto on for Stat 5 and Telescopes
print("3) Auto on for Stat 5 and Telescopes")
cs = dict(s["courses"])
for k, c in cs.items():
    if c["code"] in ("STAT502", "ASTR503"):
        cs[k] = {**c, "auto": True}
s["courses"] = cs
res = sy.run()
after = snapshot()
check("every file you had is still there, unchanged", all(after.get(k) == v for k, v in before.items()))
check("no '_Old versions' made (nothing was treated as an update)", not (root / "_Old versions").exists())
new = sorted(set(after) - set(before))
print("      new files:", *new, sep="\n        ")
want_new = {"Stat 5\\Assignment 2 - Problem 6.pdf", "Stat 5\\Lecture 14 - Part 1.pdf", "Stat 5\\Lecture 14 - Part 2.pdf",
            "Telescopes\\Lecture 2 - Introduction to Comets.ppt", "Telescopes\\Lecture 3 - Introduction to Comets (2).ppt",
            "Telescopes\\Project\\Milestone 2\\Milestone 2 Description.pdf", "Telescopes\\Tutorial 4.1.pptx"}
want_new = {w.replace("\\", os.sep) for w in want_new}
check("exactly the expected new files", set(new) == want_new)
check("the downloaded Problem 6 file is the Problem 6 content",
      (root / "Stat 5" / "Assignment 2 - Problem 6.pdf").read_bytes() == data(URL[("STAT502", "Assignment 2 - Problem 6")]))

# ---------------------------------------------------------------- no type word: the CMS category decides
print("4) CMS category fallback")
for title, cat, want in [
        ("Sample Exam Problems", "Exam", "ok /Sample Exam Problems"), ("bonus", "Project", "ok Project/bonus"),
        ("Lecture Notes", "Lecture notes", "ok /Lecture Notes - Week 11"),
        ("Valve Extra Problems", "Tutorial notes", "ok /Valve Extra Problems"),
        ("Millimetre Graph Paper", "Other", "ok /Millimetre Graph Paper"),
        ("Formula Sheet 1", "Exam", "ok /Formula Sheet 1"), ("Formulae Sheet_2", "Other", "ok /Formula Sheet 2"),
        ("Quiz 2 Formula Sheet", "Other", "ok /Formula Sheet - Quiz 2"),
        ("Formula Sheet", "Other", "ok /Formula Sheet"),
        ("Lecture 7", "Lecture slides", "ok /Lecture 7"), ("Something odd", "", "review /Something odd")]:
    p = R.plan({"title": title, "category": cat, "week": "Week 11: x"}, "X")
    got = f"{p.status} {p.folder}/{p.name}"
    check(f"'{title}' ({cat or 'no category'}) -> {want}" + ("" if got == want else f"  (got {got})"), got == want)
key501 = item("ENGR501", "Gearbox Problem")["course_key"]


def plan2(*rows):
    base = {"course_key": key501, "ext": ".pdf", "category": "Other", "week": "Week 1", "status": "pending_new", "local_path": None}
    return [p.status for p in sy.plan_course(key501, [{**base, "content_id": str(i), **r} for i, r in enumerate(rows)]).values()]


check("two new files with one name: both need review", plan2({"title": "Extra"}, {"title": "Extra"}) == ["review", "review"])
check("different type of file: no clash", plan2({"title": "Extra"}, {"title": "Extra", "ext": ".docx"}) == ["ok", "ok"])
check("the one you have keeps its name, the new one needs review",
      plan2({"title": "Extra", "status": "have", "local_path": "x"}, {"title": "Extra"}) == ["ok", "review"])
(root / "Engines & Power" / "My own notes.pdf").write_bytes(b"mine")
check("a file of yours already has the name: needs review", plan2({"title": "My own notes"}) == ["review"])

db.conn.close()
shutil.rmtree(TMP, ignore_errors=True)
print("\nALL GOOD" if ok else "\nSOME CHECKS FAILED")
sys.exit(0 if ok else 1)
