# SPDX-License-Identifier: GPL-3.0-or-later
"""Files that seem to be missing from a course.

From the student's point of view: a small "Possible gaps" note on the course and its Home card, like "Sheet 6 missing?",
"Sheet 4: no solution yet?" or "No lecture in week 6?". Only guesses from the titles and weeks the app already has.
"Not a gap" hides one for good.
"""
from __future__ import annotations

import re
import time
from collections import Counter

from . import pairs
from . import rules as R

_NUMS = r"\s*[-#]?\s*(\d{1,2}(?!\d)(?:\s*(?:,|&|\+|and|to|-|\u2013)\s*\d{1,2}(?![\d.]|\s*[a-z]))*)"      # "3", "3 & 4", "3-5"
SERIES = [(kind, re.compile(rf"\b({words}){_NUMS}", re.I)) for kind, words in (
    ("labmanual", r"lab\s*manuals?"), ("lab", "labs?"), ("lecture", "lectures?|lec"), ("tutorial", "tutorials?|tut"), ("sheet", r"sheets?|problem\s*sets?|exercises?"),
    ("assignment", "assignments?|assign"), ("milestone", "milestones?"))]
_WITH = re.compile(r"\bwith\s+(?:\w+\s+)?sol|\bsolved\s+(?:examples?|problems?)\b|\bincl\w*\s+sol", re.I)       # question and solution in one file
_LECTURE = re.compile(r"\s*lec(?:ture)?s?\b", re.I)            # "Lecture Notes": also without a number
_NAMES = {"lec": "lecture", "tut": "tutorial", "assign": "assignment"}
_OTHERS = ("sheet", "tutorial", "lab")          # with one of these in a week, a lecture is expected too
HIGHEST = 40                                    # "Sheet 99" isn't the 99th sheet


def numbers(item: dict) -> tuple[str, set[int], str]:
    """(series, the numbers in the title, its word): "Lectures 3 & 4" -> ("lecture", {3, 4}, "Lecture")."""
    title = R.clean_title(item["title"] or "")
    solution = R.is_solution(title)
    for kind, rx in SERIES:
        m = rx.search(title)
        if not m:
            continue
        # not at the start ("Quiz 1 on Lecture 5"): only if the CMS files it as that type, or it's a solution ("Solution of Sheet 5")
        if m.start() and not solution and R.kind_of({"title": "", "category": item["category"]}) != R._KINDS.get(kind, kind):
            continue
        out, before = set(), None
        for sign, n in re.findall(r"(,|&|\+|and|to|-|\u2013)?\s*(\d+)", m[2], re.I):
            n = int(n)
            out |= set(range(before, n + 1)) if before and sign.lower() in ("to", "-", "\u2013") and before < n <= before + 6 else {n}
            before = n
        word = re.sub(r"\s+", " ", m[1].lower())
        word = _NAMES.get(word, word.removesuffix("s"))
        return kind, {n for n in out if 0 < n <= HIGHEST}, word.capitalize()
    return "", set(), ""


def find(items: list[dict], partners: dict[str, list[str]]) -> list[dict]:
    """The possible gaps of one course: [{key, text}]. Items: content_id, title, category, week, status."""
    asked: dict = {}                            # series -> {number: files}
    solved: dict = {}                           # series -> numbers that have a solution
    words: dict = {}
    number_of = {}
    by_id = {i["content_id"]: i for i in items}
    for i in items:
        kind, ns, word = numbers(i)
        if not ns:
            continue
        number_of[i["content_id"]] = (kind, ns)
        words.setdefault(kind, Counter())[word] += 1
        title = R.clean_title(i["title"])
        only_solution = R.is_solution(title) and not _WITH.search(title)
        if R.is_solution(title):
            solved.setdefault(kind, set()).update(ns)
        if not only_solution:
            for n in ns:
                asked.setdefault(kind, {}).setdefault(n, []).append(i)
    out = []

    def gap(key: str, text: str): out.append({"key": key, "text": text})
    order = [k for k, _ in SERIES]
    for kind in sorted(asked, key=order.index):
        have, answers, name = asked[kind], solved.get(kind, set()), words[kind].most_common(1)[0][0]
        twin = asked.get({"lab": "labmanual", "labmanual": "lab"}.get(kind), {})        # "Lab 1" and "Lab Manual 2" can be one series
        low = min(have)
        missing = [n for n in range(1 if low <= 3 else low, max(have) + 1) if n not in have and n not in twin]
        if len(have) > 1 and len(missing) <= len(have):         # more holes than files: they aren't numbered one by one
            for n in missing:
                gap(f"series|{kind}|{n}", f"{name} {n} missing?" + (" Only its solution is here." if n in answers else ""))
        if kind in ("sheet", "tutorial") and answers:           # this course does publish solutions
            for n in sorted(have):
                files = [f for f in have[n] if f["status"] != "ignored"]
                paired = any(R.is_solution(by_id[p]["title"] or "") or p not in number_of for f in files for p in partners.get(f["content_id"], []) if p in by_id)
                if files and n < max(set(have) | answers) and n not in answers and not paired:
                    gap(f"solution|{kind}|{n}", f"{name} {n}: no solution yet?")
    return out + _weeks(items, number_of)


def _weeks(items: list[dict], number_of: dict) -> list[dict]:
    """Weeks with a sheet, tutorial or lab but no lecture, between weeks that have one."""
    order, weeks, raw = R.week_order(items), {}, {}
    for i in items:
        n = order[i["content_id"]]
        if n < 1 or R.is_solution(i["title"] or ""):
            continue
        weeks.setdefault(n, []).append(i)
        raw.setdefault(n, i["week"])

    def lectures(n): return [i for i in weeks[n] if R.kind_of(i) == "lecture" or _LECTURE.match(i["title"] or "")]
    with_ = [n for n in sorted(weeks) if lectures(n)]
    out = []
    for n in sorted(weeks):
        if n in with_ or not with_ or not with_[0] < n < with_[-1] or not any(R.kind_of(i) in _OTHERS for i in weeks[n]):
            continue
        before, after = lectures(max(w for w in with_ if w < n)), lectures(min(w for w in with_ if w > n))

        def nums(some): return [x for i in some for kind, ns in [number_of.get(i["content_id"], ("", ()))] if kind == "lecture" for x in ns]
        if nums(before) and nums(after):        # Lecture 5, then Lecture 6: nothing between them. 5, then 7: said by its number
            continue
        out.append({"key": f"week|{raw[n]}", "text": f"No lecture in week {n}?"})
    return out if len(out) < len(with_) else []             # most weeks have none: this course doesn't work like that


def found(s, db) -> dict[str, dict]:
    """{course: {gaps, hidden}}, for the courses that are being checked. An old semester has none: nothing will be added."""
    if s.sem()["archived"]:
        return {}
    courses: dict = {}
    for i in db.q("SELECT content_id, course_key, title, category, week, status FROM items ORDER BY course_key, content_id"):
        courses.setdefault(i["course_key"], []).append(i)
    hidden, partners, out = {r["key"] for r in db.q("SELECT key FROM gaps_hidden")}, pairs.partners(db), {}
    for key, items in courses.items():
        if key not in s["courses"] or s["courses"][key].get("enabled") is False:
            continue
        all_ = [{**g, "key": f"{key}|{g['key']}"} for g in find(items, partners)]
        if all_:
            out[key] = {"gaps": [g for g in all_ if g["key"] not in hidden], "hidden": [g for g in all_ if g["key"] in hidden]}
    return out


def hide(db, keys: list[str], on: bool):
    """ "Not a gap", or bring it back."""
    for k in keys:
        if on:
            db.x("INSERT OR IGNORE INTO gaps_hidden (key, created) VALUES (?,?)", (k, time.time()))
        else:
            db.x("DELETE FROM gaps_hidden WHERE key=?", (k,))
