# SPDX-License-Identifier: GPL-3.0-or-later
"""The greeting at the top of Home. Runs on its own: no CMS, temp folders, made-up dates.

1. which line is chosen, and its words    2. the small line    3. names    4. Ramadan and Eid    5. through the app
"""
import datetime as dt
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["CMSSYNC_HOME"] = tempfile.mkdtemp()

import requests  # noqa: E402
import uvicorn  # noqa: E402

from cmssync import backup, deadlines, greeting as g, server  # noqa: E402
from cmssync.cms import parse_student_name  # noqa: E402

ok = True


def check(label, cond):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label)


def same(label, got, want):
    check(f"{label}: {got!r}" + ("" if got == want else f"  (expected {want!r})"), got == want)


s, db = server.settings, server.db
NOW = dt.datetime(2026, 12, 15, 10, 0)              # a Tuesday morning
ts = lambda d, h=12: dt.datetime.combine(NOW.date() + dt.timedelta(days=d), dt.time(h)).timestamp()
s["username"], s["last_sync"] = "sara.test", ts(0, 8)
s["courses"] = {"1-70": {"code": "STAT502", "folder": "Stat 5"}, "2-70": {"code": "CSEN407", "folder": "CO"}}
OLD = ts(-60)


def item(cid, course, title, status="have", **kw):
    kw = {"first_seen": OLD, **kw}
    db.x(f"INSERT INTO items (content_id, course_key, title, status, {','.join(kw)}) VALUES (?,?,?,?,{','.join('?' * len(kw))})", (cid, course, title, status, *kw.values()))


def due(title, day, kind="deadline", course="2-70"):
    return db.x("INSERT INTO deadlines (course_key, title, due, text, kind, source) VALUES (?,?,?,'',?,'you')", (course, title, day, kind))


def lines(now=NOW, since=ts(-1), visiting=True):
    return g.lines(s, db, deadlines.shown(db), since, visiting, [db], now)


main = lambda **kw: lines(**kw)["main"]

print("1) the line")
for n in range(4):
    item(f"m{n}", "1-70", f"Lecture {n + 1}")
for n in range(6):
    item(f"c{n}", "2-70", f"Lecture {n + 1}")
same("nothing new", main(), "You're all caught up, Sara.")
item("w", "2-70", "Sheet 9", "pending_new")
same("something still waits", main(), "Good morning, Sara")
same("afternoon", main(now=NOW.replace(hour=13)), "Good afternoon, Sara")
same("evening", main(now=NOW.replace(hour=21)), "Good evening, Sara")
same("after midnight", main(now=NOW.replace(hour=1)), "Good evening, Sara")
same("late", main(now=NOW.replace(hour=2)), "Studying late, Sara? Don't forget to sleep.")
check("until 5", "late" in main(now=NOW.replace(hour=4, minute=59)) and "morning" in main(now=NOW.replace(hour=5)))
same("Friday", main(now=dt.datetime(2026, 12, 18, 3)), "Happy Friday, Sara")
same("Saturday", main(now=dt.datetime(2026, 12, 19, 10)), "Happy Saturday, Sara")
s.sem().update(started=ts(0), number=6, name="Semester 6")
same("a new semester", main(), "Welcome to Semester 6!")
check("for three days", "Welcome" in main(now=NOW + dt.timedelta(days=2)) and "Good" in main(now=dt.datetime(2026, 12, 20, 9)))
s["greet_days"] = False
same("special days off", main(), "Good morning, Sara")
s["greet_days"] = True; s.sem().pop("started")
item("n1", "2-70", "Lecture 12", "pending_new", first_seen=ts(0, 7))
got = lines()
same("one new file", got["main"], "Welcome back, Sara — 1 new file in CO since yesterday.")
check("a click opens it", got["go"] == {"file": "n1"})
item("n2", "2-70", "Sheet 10", "pending_new", first_seen=ts(0, 7))
for n in range(3):
    item(f"n{n + 3}", "1-70", f"Sheet {n + 5}", change="new", first_seen=ts(0, 7))
got = lines()
same("several, in two courses", got["main"], "Welcome back, Sara — 5 new files since yesterday (3 in Stat 5).")
check("a click shows the new files", got["go"] == {"news": True})
db.x("UPDATE items SET status='pending_update', update_seen=? WHERE content_id='c5'", (ts(0, 7),))
same("new and updated", main(since=ts(-3)), "Welcome back, Sara — 5 new and 1 updated files since Saturday (3 in Stat 5).")
check("how long ago", "since earlier today" in main(since=NOW.timestamp() - 14000) and "since 5 December" in main(since=ts(-10)) and "in the last 7 days" in main(since=None))
db.x("UPDATE items SET studied=?, recheck=? WHERE content_id='c2'", (ts(-9), ts(-1)))
got = lines()
same("a studied file changed", got["main"], "Your lecturer updated Lecture 3 — you studied the old version.")
check("a click opens it", got["go"] == {"file": "c2"})
db.x("UPDATE items SET studied=?, recheck=? WHERE content_id='m1'", (ts(-9), ts(-2)))
same("two of them", main(), "Your lecturer updated Lecture 3 and 1 more file — you studied the old versions.")
d1 = due("Milestone 2", "2026-12-18")
check("a deadline in 3 days waits", "lecturer" in main())
db.x("UPDATE deadlines SET due='2026-12-16' WHERE id=?", (d1,))
got = lines()
same("a deadline", got["main"], "Milestone 2 is due tomorrow.")
check("with the course for its tag", got["course"] == "2-70")
check("a click goes to it", got["go"] == {"deadline": d1})
db.x("UPDATE deadlines SET due='2026-12-15T09:30' WHERE id=?", (d1,))
check("passed half an hour ago: gone", "lecturer" in main())
db.x("UPDATE deadlines SET due='2026-12-15T23:59' WHERE id=?", (d1,))
same("today", main(), "Milestone 2 is due today.")
e1 = due("Quiz 2", "2026-12-19", "exam", "1-70")
check("an exam in 4 days waits", "Milestone" in main())
db.x("UPDATE deadlines SET due='2026-12-18' WHERE id=?", (e1,))
got = lines()
same("an exam comes first", got["main"], "Sara, Stat 5 Quiz 2 is in 3 days — 6 files not studied yet.")
check("a click opens the course", got["go"] == {"course": "1-70"})
db.x("UPDATE items SET studied=? WHERE course_key='1-70'", (ts(-9),))
same("all studied", main(), "Sara, Stat 5 Quiz 2 is in 3 days — you've studied everything.")
db.x("UPDATE items SET studied=NULL WHERE course_key='1-70' AND content_id NOT IN ('m0', 'm1')")

print("2) the small line")
s["greet_recap"], s["recap_shown"] = False, ""         # its turn comes below
same("progress for the next exam", lines()["sub"], "Stat 5: 2/7 studied — 29%")
db.x("DELETE FROM deadlines")
db.x("UPDATE items SET studied=NULL, recheck=NULL")
same("nothing to say", lines()["sub"], "")
s["greet_tips"] = True
check("a tip, another one tomorrow", lines()["sub"] in g.TIPS and lines()["sub"] != lines(now=NOW + dt.timedelta(days=1))["sub"])
s["greet_tips"] = False
for back in (3, 2):
    g.add_reading(db, 60, NOW - dt.timedelta(days=back)); g.add_reading(db, 60, NOW - dt.timedelta(days=back))
g.add_reading(db, 119, NOW - dt.timedelta(days=1))
check("under 2 minutes isn't a study day", g.streak([db], NOW) == 0)
g.add_reading(db, 1, NOW - dt.timedelta(days=1))
same("three days, today not yet", lines()["sub"], "3 days in a row")
db.x("UPDATE items SET studied=? WHERE content_id='c0'", (NOW.timestamp(),)); g.ticked(db, True, NOW)
same("a tick makes today count", lines()["sub"], "4 days in a row")
db.x("UPDATE items SET studied=NULL WHERE content_id='c0'"); g.ticked(db, False, NOW)
same("taken back", lines()["sub"], "3 days in a row")
check("a day missed: it starts again", g.streak([db], NOW + dt.timedelta(days=2)) == 0)
far = due("Final", "2027-01-20", "exam", "1-70")
same("an exam far away: the streak first", lines()["sub"], "3 days in a row")
s["greet_streak"] = False
same("streak off", lines()["sub"], "Stat 5: 0/7 studied — 0%")
s["greet_streak"] = True
check("the week starts on Saturday", [g.week_start(dt.date(2026, 12, d)).day for d in (12, 15, 18, 19)] == [12, 12, 12, 19])
for cid, day in (("c0", -8), ("c1", -4), ("m0", -9), ("m1", -11)):      # 7, 11, 6, 4 December
    db.x("UPDATE items SET studied=? WHERE content_id=?", (ts(day), cid))
s["greet_recap"] = True
same("last week, only its files (5 to 11 December)", lines(visiting=False)["sub"], "Last week: 3 files studied, 2 courses")
check("loading in the tray doesn't use it up", not s["recap_shown"])
lines(); check("shown all of that day", "Last week" in lines(now=NOW.replace(hour=22))["sub"] and s["recap_shown"] == "2026-12-15")
check("not the next day", "Last week" not in lines(now=NOW + dt.timedelta(days=1))["sub"])
db.x("UPDATE items SET studied=? WHERE content_id='m2'", (ts(1),))
same("next week again", lines(now=NOW + dt.timedelta(days=7))["sub"], "Last week: 1 file studied, 1 course")
db.x("UPDATE items SET studied=NULL WHERE content_id='m2'")
s["recap_shown"] = ""; s["greet_recap"] = False
check("recap off", "Last week" not in lines()["sub"])
s["greet_recap"] = True

print("3) names")
s["display_name"] = "Sasa"
check("the name you chose", "Sasa" in main(since=ts(1)))
s["display_name"] = ""; s["cms_name"] = "Omar Ali"
check("a real name on the CMS", g.name(s) == "Omar"); s["cms_name"] = ""
same("the username", [g.auto_name({"username": u, "cms_name": ""}) for u in ("nour.adel", "sara", "42", "")], ["Nour", "Sara", "", ""])
page = (Path(__file__).parent / "sample_course_page.htm").read_text(encoding="utf-8", errors="replace")
check("the CMS's login isn't taken for a name", parse_student_name(page) == "" and parse_student_name('<span id="a_person_lbl_login">Omar  Ali</span>') == "Omar Ali")
s["username"] = "42"
check("no name at all still reads well", main(since=ts(1), now=NOW) == "Good morning"); s["username"] = "sara.test"

print("4) Hijri days")
for day, want in ((dt.date(2026, 2, 17), "Happy" if dt.date(2026, 2, 17).weekday() in (4, 5) else "Good"), (dt.date(2026, 2, 18), "Ramadan Kareem, Sara"), (dt.date(2026, 3, 19), "Ramadan Kareem, Sara"),
                  (dt.date(2026, 3, 20), "Eid Mubarak!"), (dt.date(2026, 3, 22), "Eid Mubarak!"), (dt.date(2026, 3, 23), "Good"), (dt.date(2026, 5, 26), "Good"), (dt.date(2026, 5, 27), "Eid Mubarak!"), (dt.date(2026, 5, 31), "Good")):
    got = g.lines(s, db, [], ts(9), False, [db], dt.datetime.combine(day, dt.time(10)))["main"]
    check(f"{day}: {got}", got.startswith(want))
first = lambda adj, day: (s.data.update(hijri_adjust=adj), g.lines(s, db, [], ts(9), False, [db], dt.datetime.combine(day, dt.time(10)))["main"])[1]
check("a day later: Ramadan starts on the 19th, Eid on 21 March", not first(-1, dt.date(2026, 2, 18)).startswith("Ramadan") and first(-1, dt.date(2026, 2, 19)).startswith("Ramadan")
      and first(-1, dt.date(2026, 3, 20)).startswith("Ramadan") and first(-1, dt.date(2026, 3, 21)) == "Eid Mubarak!")
check("a day earlier: the 17th", first(1, dt.date(2026, 2, 17)).startswith("Ramadan") and first(1, dt.date(2026, 3, 19)) == "Eid Mubarak!")
first(0, NOW.date())
check("far outside the calendar: no crash", g.hijri(dt.date(2150, 1, 1)) == (0, 0))

print("5) through the app")
srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=8795, log_level="warning"))
threading.Thread(target=srv.run, daemon=True).start()
while not srv.started:
    time.sleep(0.05)


def call(path, body=None):
    r = requests.request("GET" if body is None else "POST", "http://127.0.0.1:8795/api/" + path, json=body, headers={"X-Token": server.TOKEN}, timeout=10)
    return r.status_code, r.json()


st = call("state")[1]
check("Home gets it, with the automatic name", st["greeting"]["main"] and st["profile"]["auto"] == "Sara")
call("settings", {"display_name": "  Yas   S ", "greet_tips": True, "greet_days": False})
st = call("state")[1]
check("Settings > Profile is kept", st["profile"]["name"] == "Yas S" and st["profile"]["greet_tips"] and not st["profile"]["greet_days"] and st["profile"]["greet_streak"])
check("the Hijri adjustment is kept; more than a day is refused", call("settings", {"hijri_adjust": -1})[0] == 200 and call("state")[1]["profile"]["hijri_adjust"] == -1
      and call("settings", {"hijri_adjust": 2})[0] == 400 and call("settings", {"hijri_adjust": 0})[0] == 200)
today = dt.date.today().isoformat()
check("reading time adds up; nonsense is refused", call("reading", {"seconds": 15})[0] == 200 and call("reading", {"seconds": 15})[0] == 200 and call("reading", {"seconds": 9999})[0] == 400
      and db.one("SELECT read FROM study_days WHERE day=?", (today,))["read"] == 30)
call("items/c3/studied", {"on": True})
check("a tick counts today", db.one("SELECT ticked FROM study_days WHERE day=?", (today,))["ticked"] == 1)
check("the days are in the backup, showing the recap isn't a change", "study_days" in backup.TABLES and "recap_shown" in backup.CHANGES_ANYWAY)
s.sem()["archived"] = True
check("an archived semester has no greeting", call("state")[1]["greeting"] is None)
s.sem()["archived"] = False
real, g._main = g._main, lambda *a: 1 / 0
check("if it ever fails, the page still loads", call("state")[1]["greeting"] is None and call("state")[0] == 200)
g._main = real

print("\nALL GOOD" if ok else "\nSOME CHECKS FAILED")
sys.stdout.flush()
os._exit(0 if ok else 1)
