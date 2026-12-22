# SPDX-License-Identifier: GPL-3.0-or-later
"""Which file is the solution of which.

From the student's point of view: Files shows a link on "Sheet 5" and "Sheet 5 Solution", and the viewer can open
them side by side. Found by title inside one course; you can pair two other files, or undo a pair, and that's remembered.
"""
from __future__ import annotations

import re

from . import rules as R

_WORDS = {"sheet": "sheet", "problem set": "sheet", "exercise": "sheet", "assignment": "assignment", "assign": "assignment",
          "tutorial": "tutorial", "tut": "tutorial", "lab": "lab", "quiz": "quiz", "midterm": "midterm", "final": "final"}
_NUMBERED = re.compile(r"\b(problem set|sheet|exercise|assignment|assign|tutorial|tut|lab|quiz|midterm|final)(?: (\d+))?\b")

_EXTRA = re.compile(r"\b(extra|additional|bonus|supplementary|more)\b", re.I)


def base(title: str) -> str:
    """The title without its solution words and punctuation: "Sheet 07 (Solution)" -> "sheet 7"."""
    t = R._SOL_TAG_RE.sub(" ", R.clean_title(title))
    t = re.sub(r"\bwith\s+(?=sol)|\banswers?\b", " ", R._SOLUTION_RE.sub(" ", re.sub(r"\bwith\s+sol\w*", " ", t, flags=re.I)), flags=re.I)
    t = re.sub(r"(?<=[a-z])(?=\d)", " ", t.lower().replace("mid-term", "midterm"))      # "quiz2" -> "quiz 2"
    return " ".join(re.sub(r"\b0+(?=\d)", "", re.sub(r"[^\w]+", " ", t)).split())


def _number(base: str, anywhere: bool) -> tuple | None:
    m = _NUMBERED.search(base) if anywhere else _NUMBERED.match(base)
    if not m or (not m[2] and m[1] not in ("midterm", "final")):
        return None
    return _WORDS[m[1]], m[2] or ""


def found(items: list[dict]) -> set[tuple[str, str]]:
    """Pairs by title, as (question, solution). A question can have more than one solution (part 1, part 2)."""
    courses: dict = {}
    for i in items:
        courses.setdefault(i["course_key"], ([], []))[R.is_solution(i["title"] or "")].append(i)
    out = set()
    for questions, solutions in courses.values():
        same, numbered = {}, {}
        for q in questions:
            b = base(q["title"] or "")
            same.setdefault(b, []).append(q)
            if n := _number(b, False):
                numbered.setdefault(n, []).append(q)
        for s in solutions:
            b = base(s["title"] or "")
            hits = (b and same.get(b)) or numbered.get(_number(b, True)) or []
            if len(hits) > 1:                   # two of that name: the one from the same week
                hits = [q for q in hits if q["week"] == s["week"]]
            if len(hits) > 1:                   # "Sheet 9 - Fuel Cycles" and "Sheet 9 - Extra Problems": the main one
                hits = [q for q in hits if not _EXTRA.search(q["title"])]
            if len(hits) == 1:
                out.add((hits[0]["content_id"], s["content_id"]))
    return out


def partners(db) -> dict[str, list[str]]:
    """{file: the files it's paired with}: the ones you paired first."""
    auto = found(db.q("SELECT content_id, course_key, title, week FROM items WHERE status<>'ignored' ORDER BY title, content_id"))
    yours = {(r["a"], r["b"]): r["paired"] for r in db.q("SELECT * FROM pairs ORDER BY rowid DESC")}
    out: dict = {}
    for a, b in [k for k, on in yours.items() if on] + sorted(auto):
        if yours.get((min(a, b), max(a, b)), 1) and b not in out.get(a, []):
            out.setdefault(a, []).append(b)
            out.setdefault(b, []).append(a)
    return out


def pair(db, a: str, b: str, on: bool):
    """You paired two files, or undid a pair."""
    db.x("INSERT OR REPLACE INTO pairs (a, b, paired) VALUES (?,?,?)", (min(a, b), max(a, b), int(on)))
