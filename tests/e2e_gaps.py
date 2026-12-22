# SPDX-License-Identifier: GPL-3.0-or-later
"""Possible gaps in a course: numbers, solutions, weeks, and hiding them. Runs on its own: no CMS, a temp folder."""
import os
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

from cmssync import backup, gaps, pairs, server  # noqa: E402
from cmssync.store import DB  # noqa: E402

ok = True


def check(label, cond, more=""):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label + ("" if cond else f"   {more}"))


def rows(*titles):
    """A title, or (title, week, category, status)."""
    out = []
    for n, t in enumerate(titles):
        t = (t,) if isinstance(t, str) else t
        title, week, cat, status = (*t, *("", "", "have")[len(t) - 1:])
        out.append({"content_id": str(n), "course_key": "1-70", "title": title, "week": week, "category": cat, "status": status})
    return out


def texts(*titles, partners=None):
    r = rows(*titles)
    if partners is None:
        partners = {}
        for a, b in pairs.found(r):
            partners.setdefault(a, []).append(b)
            partners.setdefault(b, []).append(a)
    return [g["text"] for g in gaps.find(r, partners)]


def expect(label, want, *titles, **k):
    got = texts(*titles, **k)
    check(label, got == want, got)


def many(word, *ns):
    return [f"{word} {n}" for n in ns]


print("1) numbers in a series")
expect("Sheet 1-5 and 7", ["Sheet 6 missing?"], *many("Sheet", 1, 2, 3, 4, 5, 7))
expect("nothing missing, any order, one number twice", [], *many("Sheet", 3, 1, 2, 2))
expect("the first ones", ["Lecture 1 missing?"], *many("Lecture", 2, 3, 4))
expect("a series that starts later isn't filled from 1", ["Lecture 9 missing?"], *many("Lecture", 7, 8, 10))
expect("every type by itself, with the word the course uses", ["Lecture 2 missing?", "Tutorial 2 missing?", "Problem set 2 missing?", "Assignment 2 missing?"],
       *many("Lec", 1, 3), *many("Tut", 1, 3), *many("Problem Set", 1, 3), *many("Assignment", 1, 3))
expect("two in one file: &, comma, range", [], "Lectures 1 & 2", "Lecture 3-5", "Lecture 6, 7", "Lecture 8 and 9", "Lecture 10")
expect("a topic after the number isn't a range", ["Lecture 4 missing?"], *many("Lecture", 1, 2), "Lecture 3 - 5 ways to cool a CPU", "Lecture 5")
expect("parts, letters, zeros, decimals", [], "Sheet 01", "Sheet 2 (Part A)", "Sheet 2 (Part B)", "Sheet 3a", "Sheet 4.1", "Sheet 5: Gears")
expect("one file, or numbers that aren't one by one: no guess", [], "Sheet 7", *many("Lecture", 1, 9, 20), "Assignment 2025", "Assignment 1")
expect("quizzes and exams aren't a series", [], *many("Quiz", 1, 3), "Midterm 1", "Midterm 3")
expect("a file you ignore is there", [], ("Sheet 1",), ("Sheet 2", "", "", "ignored"), ("Sheet 3",))
expect("the number elsewhere in the title counts if the CMS says it's that type", ["Lecture 4 missing?"],
       ("Lecture 1",), ("Lecture 2",), ("Physics Lecture 3", "", "Lecture slides"), ("Notes for Lecture 4", "", "Other"), ("Lecture 5",))
expect("Lab 2 can be called Lab Manual 2", [], "Lab 1", "Lab Manual 2", "Lab 3")

print("2) solutions")
S13 = ["Sheet 1", "Sheet 1 Solution", "Sheet 2", "Sheet 3"]
expect("no solution once the next one is out; not for the newest", ["Sheet 2: no solution yet?"], *S13)
expect("the next one's solution is out too", ["Sheet 2: no solution yet?"], *S13, "Sheet 3 Solution")
expect("tutorials too", ["Tutorial 1: no solution yet?"], "Tutorial 1", "Tutorial 2", "Tutorial 2 - Sol.")
expect("a course that never publishes them", [], *many("Sheet", 1, 2, 3))
expect("inside the file, two in one, or the number after the word", [], "Sheet 1 with solutions", "Sheet 2", "Sheet 3", "Solution of Sheets 2 & 3", "Sheet 4", "Sheet 5", "Sheet 4 (Solution)")
expect("a sheet in two parts, one solution", [], "Sheet 1 Part A", "Sheet 1 Part B", "Sheet 1 Solution", "Sheet 2")
expect("only the solution is there", ["Sheet 2 missing? Only its solution is here."], "Sheet 1", "Sheet 1 Solution", "Sheet 2 Solution", "Sheet 3")
expect("a pair you made yourself", [], *S13[:3], "Worked answers", "Sheet 3", partners={"2": ["3"], "3": ["2"]})
expect("not for a file you ignore", [], *S13[:2], ("Sheet 2", "", "", "ignored"), "Sheet 3")
expect("lectures and assignments don't need one", [], "Lecture 1", "Lecture 1 Solution", "Lecture 2", "Lecture 3", "Assignment 1", "Assignment 1 Solution", "Assignment 2", "Assignment 3")

print("3) weeks without a lecture")


def wk(*weeks):
    return [(t, f"Week {n}") for n, ts in weeks for t in ts]


L = "Lecture"
expect("a week with a sheet but no lecture", ["No lecture in week 2?"], *wk((1, [L]), (2, ["Sheet 1"]), (3, [L]), (4, [L])))
expect("also by the CMS category", ["No lecture in week 2?"], ("Gears", "Week 1", "Lecture slides"), ("Fun", "Week 2", "Tutorial"), ("Belts", "Week 3", "Lecture slides"))
expect("not the first or the last weeks, nor one with only a solution or an exam", [], *wk((1, ["Sheet 1"]), (2, [L]), (3, ["Sheet 1 Solution"]), (4, ["Midterm"]), (5, [L]), (6, ["Sheet 2"])))
expect("Lecture 1, then 2: nothing was skipped", [], *wk((1, ["Lecture 1"]), (2, ["Sheet 1"]), (3, ["Lecture 2"])))
expect("Lecture 1, then 3: said once, by its number", ["Lecture 2 missing?"], *wk((1, ["Lecture 1"]), (2, ["Sheet 1"]), (3, ["Lecture 3"])))
expect("weeks named by their date", ["No lecture in week 2?"], (L, "Week: 2025-10-04"), ("Sheet 1", "Week: 2025-10-11"), (L, "Week: 2025-10-18"))
expect("a course where most weeks have none", [], *wk((1, [L]), (2, ["Sheet 1"]), (3, ["Sheet 2"]), (4, ["Sheet 3"]), (5, [L])))
expect("files without a week", [], L, "Sheet 1", L)

print("4) the notes and \"Not a gap\"")
db, s = server.db, server.settings
for n, (course, title) in enumerate([("1-70", f"Sheet {i}") for i in (1, 2, 4, 6)] + [("2-70", "Lecture 1"), ("2-70", "Lecture 3")]):
    db.x("INSERT INTO items (content_id,course_key,title,week,category,ext,status) VALUES (?,?,?,'','','.pdf','have')", (str(n), course, title))
s["courses"] = {k: {"name": k, "color": "#111", "enabled": True} for k in ("1-70", "2-70")}
srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, log_level="error"))
threading.Thread(target=srv.run, daemon=True).start()
while not srv.started:
    time.sleep(0.05)
URL, H = f"http://127.0.0.1:{srv.servers[0].sockets[0].getsockname()[1]}/api/gaps", {"X-Token": server.TOKEN}


def get():
    return requests.get(URL, headers=H, timeout=10).json()


def shown(course, what="gaps"):
    return [g["text"] for g in get().get(course, {}).get(what, [])]


def post(key, hidden=True):
    return requests.post(URL, json={"key": key, "hidden": hidden}, headers=H, timeout=10).status_code


check("each course has its own", shown("1-70") == ["Sheet 3 missing?", "Sheet 5 missing?"] and shown("2-70") == ["Lecture 2 missing?"])
key = get()["1-70"]["gaps"][0]["key"]
check("Not a gap: hidden, the others stay", post(key) == 200 and shown("1-70") == ["Sheet 5 missing?"] and shown("1-70", "hidden") == ["Sheet 3 missing?"] and shown("2-70") == ["Lecture 2 missing?"])
db.x("INSERT INTO items (content_id,course_key,title,week,category,ext,status) VALUES ('9','1-70','Sheet 8','','','.pdf','have')")
check("for good: also when new files come", shown("1-70") == ["Sheet 5 missing?", "Sheet 7 missing?"])
check("and after a restart", [r["key"] for r in DB(db.path).q("SELECT key FROM gaps_hidden")] == [key])
check("bring it back", post(key, False) == 200 and shown("1-70")[0] == "Sheet 3 missing?" and shown("1-70", "hidden") == [])
db.x("UPDATE items SET title='Sheet 3' WHERE content_id='9'")
check("the file arrives: the note goes by itself", "Sheet 3 missing?" not in shown("1-70"))
check("only a gap that's in the list", post("1-70|series|sheet|99") == 400 and post(None) == 400)
check("what you hid is in the backup", "gaps_hidden" in backup.TABLES)
s["courses"] = {**s["courses"], "2-70": {**s["courses"]["2-70"], "enabled": False}}
check("not for a course that isn't checked", "2-70" not in get())
s.sem()["archived"] = True
check("nor for an archived semester", get() == {})
s.sem()["archived"] = False

srv.should_exit = True
print("\nALL GOOD" if ok else "\nSOMETHING FAILED")
sys.exit(0 if ok else 1)
