# SPDX-License-Identifier: GPL-3.0-or-later
"""Which solution belongs to which sheet. Runs on its own: no CMS, a temp folder."""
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

from cmssync import backup, pairs, server  # noqa: E402

ok = True


def check(label, cond):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label)


def made(*titles, course="1-70"):
    """Pairs among these titles: {(question, solution)}. A title may be (title, week)."""
    rows = [{"content_id": str(n), "course_key": course, "title": t if isinstance(t, str) else t[0], "week": "" if isinstance(t, str) else t[1]} for n, t in enumerate(titles)]
    name = {r["content_id"]: r["title"] for r in rows}
    return {(name[a], name[b]) for a, b in pairs.found(rows)}


check("sheet, assignment, quiz, tutorial, midterm", made("Sheet 7", "Sheet 7(Solution) [Updated]", "Assignment 2", "Assignment 2 Solutions", "Quiz 1", "Quiz1 Solution", "Tutorial 3 [Updated]", "Tutorial 3 - Sol.",
      "Midterm", "Midterm Model Answer") == {("Sheet 7", "Sheet 7(Solution) [Updated]"), ("Assignment 2", "Assignment 2 Solutions"), ("Quiz 1", "Quiz1 Solution"), ("Tutorial 3 [Updated]", "Tutorial 3 - Sol."), ("Midterm", "Midterm Model Answer")})
check("the topic may be in only one of the names", made("Sheet 8 - Gears and Couplings", "Sheet 8 Solution") == {("Sheet 8 - Gears and Couplings", "Sheet 8 Solution")})
check("other numbers and kinds aren't mixed up", made("Sheet 1", "Sheet 11 Solution", "Quiz 2", "Sheet 2 Solution", "Assignment 3", "Tutorial 3 Solution", "Lecture 4", "Sheet 4 Solution") == set())
check("a solution in two parts", len(made("Sheet 9", "Sheet 9 Solution (part 1)", "Sheet 9 Solution (part 2)")) == 2)
check("any other name that's the same without the solution word", made("Sample", "Sample Solution", "Gearbox Problem", "Solution") == {("Sample", "Sample Solution")})
check("a sheet that has its solutions inside stays alone", made("Sheet 10 with solutions") == set() and made("Lecture 3", "Lecture 3 solved examples") == set())
check("two sheets with one name: the one of the same week", pairs.found([{"content_id": c, "course_key": "1", "title": t, "week": w} for c, t, w in (("a", "Sheet 5", "Week 1"), ("b", "Sheet 5", "Week 6"), ("s", "Sheet 5 Solution", "Week 6"))]) == {("b", "s")})
check("a sheet with extra problems beside it: the solution belongs to the sheet", made("Sheet 9 - Fuel Cycles", "Sheet 9 - Extra Problems", "Sheet 9 - Solution") == {("Sheet 9 - Fuel Cycles", "Sheet 9 - Solution")})
check("two that can't be told apart: no guess", made("Sheet 9 - Part A", "Sheet 9 - Part B", "Sheet 9 - Solution") == set())

db = server.db
for cid, course, title in (("1", "1-70", "Sheet 5"), ("2", "1-70", "Sheet 5 Solution"), ("3", "2-70", "Sheet 5 Solution"), ("4", "1-70", "Notes")):
    db.x("INSERT INTO items (content_id,course_key,title,week,ext,status) VALUES (?,?,?,'','.pdf','have')", (cid, course, title))
srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, log_level="error"))
threading.Thread(target=srv.run, daemon=True).start()
while not srv.started:
    time.sleep(0.05)
URL = f"http://127.0.0.1:{srv.servers[0].sockets[0].getsockname()[1]}/api/"


def post(**b):
    return requests.post(URL + "pairs", json=b, headers={"X-Token": server.TOKEN}, timeout=10).status_code


def listed():
    return {i["content_id"]: i["pairs"] for i in requests.get(URL + "items", headers={"X-Token": server.TOKEN}, timeout=10).json()}


check("the list of files says it, for both, and never across courses", listed() == {"1": ["2"], "2": ["1"], "3": [], "4": []})
check("your own pair comes first", post(a="4", b="1") == 200 and listed() == {"1": ["4", "2"], "2": ["1"], "3": [], "4": ["1"]})
check("undo a pair the app made: it stays undone", post(a="1", b="2", on=False) == 200 and listed()["1"] == ["4"] and listed()["2"] == [])
check("undo your own", post(a="1", b="4", on=False) == 200 and listed()["1"] == [])
check("and pair them again", post(a="2", b="1") == 200 and listed()["1"] == ["2"])
check("not with itself, or with a file that isn't there", post(a="1", b="1") == 400 and post(a="1", b="99") == 400)
server.settings.sem()["archived"] = True
check("also in an archived semester", post(a="1", b="4") == 200)
check("pairs are in the backup", "pairs" in backup.TABLES)

print("\nALL GOOD" if ok else "\nSOMETHING FAILED")
sys.exit(0 if ok else 1)
