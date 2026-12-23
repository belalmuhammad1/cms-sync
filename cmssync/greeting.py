# SPDX-License-Identifier: GPL-3.0-or-later
"""The greeting at the top of Home: one line, and at most one small line under it.

The first of these that applies is the line: an exam within 3 days, a deadline within 2 days, a studied file
that was updated, new files since your last visit, a special day, late at night, and otherwise the time of day.
Everything comes from what the app already knows; nothing is asked on the internet.
"""
from __future__ import annotations

import datetime as dt
import re

EXAM_DAYS, DEADLINE_DAYS = 3, 2
EXAM_SOON = 14              # days: from here on the small line shows that course's progress before the streak
NEW_SEMESTER_DAYS = 3       # how long "Welcome to Semester 6!" stays
READ_ENOUGH = 120           # seconds in the viewer that make a day count for the streak

TIPS = (
    "Close the slides and write down what you remember. That's where learning happens.",
    "Do one problem before you read its solution.",
    "Study in 25-minute blocks with 5-minute breaks.",
    "Start with the topic you like least. The rest feels easier.",
    "Look at yesterday's notes for five minutes before you start something new.",
    "Explain it out loud, as if to a friend who missed the lecture.",
    "Put your phone in another room for the next half hour.",
    "Mix problem types: exams don't tell you which chapter a question is from.",
    "Write a one-page summary per lecture. You'll thank yourself before the final.",
    "Redo the sheet problems you got wrong, without looking.",
    "Sleep is part of studying: that's when things settle.",
    "Stuck for 15 minutes? Write down the exact question and ask someone.",
    "Solve an old quiz with a timer.",
    "Small and daily beats long and once a week.",
)


def auto_name(s) -> str:
    """The name on the CMS page if it shows a real one, else the first part of the username."""
    first = re.match(r"[^\W\d_]*", s["username"] or "")[0]
    return (s["cms_name"] or "").split(" ")[0] or first.capitalize()


def name(s) -> str:
    return (s["display_name"] or "").strip() or auto_name(s)


def _with(text: str, who: str) -> str:
    return f"{text}, {who}" if who else text


def _first(text: str) -> str:
    return text[:1].upper() + text[1:]


def _n(n: int, one: str) -> str:
    return f"{n} {one}{'' if n == 1 else 's'}"


def _in_days(n: int) -> str:
    return "today" if n == 0 else "tomorrow" if n == 1 else f"in {n} days"


def _upcoming(rows: list[dict], kind: str, now: dt.datetime) -> list[tuple[int, dict]]:
    """[(days left, entry)], nearest first, without what has passed (the page's isPast)."""
    out = []
    for r in rows:
        if r["kind"] != kind or not r["due"]:
            continue
        due = dt.datetime.fromisoformat(r["due"])
        days = (due.date() - now.date()).days
        if days >= 0 and not ("T" in r["due"] and due < now):
            out.append((days, r))
    return sorted(out, key=lambda x: x[1]["due"])


def hijri(day: dt.date) -> tuple[int, int]:
    """(month, day) in the Umm al-Qura calendar. A country that waits for the moon can be a day off: see hijri_adjust."""
    try:
        from hijridate import Gregorian
        h = Gregorian(day.year, day.month, day.day).to_hijri()
        return h.month, h.day
    except Exception:           # outside its years (1924-2077), or not installed
        return 0, 0


def _special(s, who: str, now: dt.datetime) -> str:
    started = s.sem().get("started")
    if started and 0 <= (now.date() - dt.date.fromtimestamp(started)).days < NEW_SEMESTER_DAYS:
        return f"Welcome to {s.sem_name()}!"
    month, day = hijri(now.date() + dt.timedelta(days=s["hijri_adjust"]))
    if (month == 10 and day <= 3) or (month == 12 and 10 <= day <= 13):
        return "Eid Mubarak!"
    if month == 9:
        return _with("Ramadan Kareem", who)
    if now.weekday() in (4, 5):
        return _with("Happy Friday" if now.weekday() == 4 else "Happy Saturday", who)
    return ""


def _since(since: float | None, badge_days: int, now: dt.datetime) -> str:
    if not since:
        return f"in the last {badge_days} days"
    then = dt.datetime.fromtimestamp(since)
    days = (now.date() - then.date()).days
    if days <= 0:
        return "since earlier today"
    if days == 1:
        return "since yesterday"
    return f"since {then:%A}" if days < 7 else f"since {then.day} {then:%B}"


def _news(items: list[dict], since: float | None, badge_days: int, now: dt.datetime) -> tuple[list, list]:
    """(new, updated) since your last visit: the same files as Home's list (newsSince in index.html)."""
    t = since or now.timestamp() - badge_days * 86400
    new, updated = [], []
    for i in items:
        if i["status"] == "pending_update":
            changed = (i["update_seen"] or 0) > t
        else:
            changed = i["change"] == "updated" and (i["changed_at"] or 0) > t
        if changed:
            updated.append(i)
        elif (i["first_seen"] or 0) > t and not (i["status"] == "have" and i["change"] != "new"):
            new.append(i)
    return new, updated


# ---------------------------------------------------------------- days you studied

def add_reading(db, seconds: float, now: dt.datetime | None = None):
    db.x("INSERT INTO study_days (day, read) VALUES (?, ?) ON CONFLICT(day) DO UPDATE SET read = read + excluded.read",
         ((now or dt.datetime.now()).date().isoformat(), seconds))


def ticked(db, on: bool, now: dt.datetime | None = None):
    """A file was ticked as studied. Taking today's only tick back takes the day back too."""
    today = (now or dt.datetime.now()).date()
    if not on:
        start = dt.datetime.combine(today, dt.time()).timestamp()
        on = bool(db.one("SELECT 1 FROM items WHERE studied >= ?", (start,)))
    db.x("INSERT INTO study_days (day, ticked) VALUES (?, ?) ON CONFLICT(day) DO UPDATE SET ticked = excluded.ticked",
         (today.isoformat(), int(on)))


def streak(dbs: list, now: dt.datetime) -> int:
    """Days in a row, up to today; today doesn't break it while it's still going on."""
    days = set()
    for db in dbs:
        days |= {r["day"] for r in db.q("SELECT day FROM study_days WHERE ticked = 1 OR read >= ?", (READ_ENOUGH,))}
        days |= {dt.date.fromtimestamp(r["studied"]).isoformat() for r in db.q("SELECT studied FROM items WHERE studied IS NOT NULL")}
    d = now.date()
    if d.isoformat() not in days:
        d -= dt.timedelta(days=1)
    n = 0
    while d.isoformat() in days:
        n, d = n + 1, d - dt.timedelta(days=1)
    return n


def week_start(day: dt.date) -> dt.date:
    """The Saturday this study week began."""
    return day - dt.timedelta(days=(day.weekday() + 2) % 7)


def _recap(s, items: list[dict], now: dt.datetime, visiting: bool) -> str:
    """Last week in one line, on the first day of the week that you open the app."""
    today, start = now.date(), week_start(now.date())
    shown = s["recap_shown"] or ""
    if shown >= start.isoformat() and shown != today.isoformat():
        return ""
    a, b = (dt.datetime.combine(d, dt.time()).timestamp() for d in (start - dt.timedelta(days=7), start))
    done = [i for i in items if i["studied"] and a <= i["studied"] < b]
    if not done:
        return ""
    if visiting and shown != today.isoformat():     # not when the page only loads in the tray
        s["recap_shown"] = today.isoformat()
    return f"Last week: {_n(len(done), 'file')} studied, {_n(len({i['course_key'] for i in done}), 'course')}"


# ---------------------------------------------------------------- the two lines

def lines(s, db, deadlines: list[dict], since: float | None, visiting: bool, dbs: list, now: dt.datetime | None = None) -> dict | None:
    """{main, sub, go, maybe course}: go says where a click leads (course, deadline, file or news), or None;
    course is the one whose tag stands next to the line."""
    if s.sem()["archived"] or not s["username"]:
        return None
    now = now or dt.datetime.now()
    who, courses = name(s), s["courses"]
    label = lambda key: (courses.get(key) or {}).get("folder") or (courses.get(key) or {}).get("code") or ""
    items = [i for i in db.q("SELECT content_id, course_key, title, status, change, changed_at, first_seen, update_seen, studied, recheck FROM items ORDER BY first_seen DESC, content_id DESC")
             if i["status"] != "ignored"]
    of = lambda key: [i for i in items if i["course_key"] == key]
    exams, due = _upcoming(deadlines, "exam", now), _upcoming(deadlines, "deadline", now)
    return {**_main(s, who, label, items, of, exams, due, since, now),
            "sub": _sub(s, label, items, of, exams, visiting, dbs, now)}


def _main(s, who, label, items, of, exams, due, since, now) -> dict:
    if exams and exams[0][0] <= EXAM_DAYS:
        days, e = exams[0]
        what = f"{label(e['course_key'])} {e['title']}".strip()
        mine = of(e["course_key"])
        left = sum(not i["studied"] for i in mine)
        rest = f" — {_n(left, 'file')} not studied yet." if left else " — you've studied everything." if mine else "."
        return {"main": _first(f"{who}, {what}" if who else what) + f" is {_in_days(days)}{rest}", "go": {"course": e["course_key"]}}
    if due and due[0][0] <= DEADLINE_DAYS:
        days, d = due[0]
        return {"main": _first(d["title"]) + f" is due {_in_days(days)}.", "course": d["course_key"], "go": {"deadline": d["id"]}}
    again = sorted((i for i in items if i["studied"] and i["recheck"]), key=lambda i: -i["recheck"])
    if again:
        more = len(again) - 1
        text = (f"Your lecturer updated {again[0]['title']} and {_n(more, 'more file')} — you studied the old versions." if more
                else f"Your lecturer updated {again[0]['title']} — you studied the old version.")
        return {"main": text, "go": {"file": again[0]["content_id"]}}
    new, updated = _news(items, since, s["badge_days"], now)
    news = new + updated
    if news:
        counts = " and ".join(([f"{len(new)} new"] if new else []) + ([f"{len(updated)} updated"] if updated else []))
        what = f"{counts} file{'' if len(news) == 1 else 's'}"
        per: dict = {}
        for i in news:
            per[i["course_key"]] = per.get(i["course_key"], 0) + 1
        top = max(per, key=per.get)
        where = label(top)
        when = _since(since, s["badge_days"], now)
        text = f"{what} in {where} {when}" if len(per) == 1 and where else f"{what} {when}" + (f" ({per[top]} in {where})" if where else "")
        return {"main": f"{_with('Welcome back', who)} — {text}.", "go": {"file": news[0]["content_id"]} if len(news) == 1 else {"news": True}}
    if s["greet_days"] and (special := _special(s, who, now)):
        return {"main": special, "go": None}
    if 2 <= now.hour < 5:
        return {"main": f"{_with('Studying late', who)}? Don't forget to sleep.", "go": None}
    if s["last_sync"] and items and all(i["status"] == "have" for i in items):
        return {"main": _with("You're all caught up", who) + ".", "go": None}
    part = "morning" if 5 <= now.hour < 12 else "afternoon" if 12 <= now.hour < 18 else "evening"
    return {"main": _with(f"Good {part}", who), "go": None}


def _sub(s, label, items, of, exams, visiting, dbs, now) -> str:
    if s["greet_recap"] and (recap := _recap(s, items, now, visiting)):
        return recap
    progress = ""
    if exams:
        key = exams[0][1]["course_key"]
        mine = of(key)
        done = sum(bool(i["studied"]) for i in mine)
        if mine and label(key):
            progress = f"{label(key)}: {done}/{len(mine)} studied — {int(100 * done / len(mine) + 0.5)}%"
        if progress and exams[0][0] <= EXAM_SOON:
            return progress
    if s["greet_streak"] and (n := streak(dbs, now)) >= 2:
        return f"{n} days in a row"
    return progress or (TIPS[now.date().toordinal() % len(TIPS)] if s["greet_tips"] else "")
