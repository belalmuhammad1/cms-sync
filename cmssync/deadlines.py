# SPDX-License-Identifier: GPL-3.0-or-later
"""Finding deadlines in what the CMS already shows: the course announcement and the files' titles and notes.

From the student's point of view: after a check, "Deadline: Wednesday 9/12" under Assignment 3 becomes
an entry on the course's page and on Home. A date the app can't read is shown as the text it found. You can add,
change and delete entries yourself; a check never undoes your changes.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re
import time

from bs4 import BeautifulSoup

ABOUT = re.compile(r"\b(dead\s?line|due|submission date|submit (?:by|before)|hand[- ]?in by)\b", re.I)
FOR = re.compile(r"\bdead\s?line (?:for|of) (?:the )?(.{3,60}?)\s*(?:\bis\b|\bwas\b|\bwill\b|\bon\b|[:=(])", re.I)   # "Deadline for milestone 1 is 22/9"
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
DATES = [       # the CMS writes day/month
    (re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b"), "ymd"),
    (re.compile(r"\b(\d{1,2})\s*[/.-]\s*(\d{1,2})(?:\s*[/.-]\s*(\d{4}|\d{2}))?\b(?!\s*%)"), "dmy"),
    (re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?:\s+of)?[\s-]+{MON}(?:[\s,-]+(\d{{4}})\b)?", re.I), "dMy"),
    (re.compile(rf"\b{MON}\s*(\d{{1,2}})(?:st|nd|rd|th)?\b(?:[\s,]+(\d{{4}})\b)?", re.I), "Mdy"),
]
EXAM = re.compile(r"\b(?:(quiz)\s*(?:no\.?\s*|#\s*)?(\d{1,2})|(mid\s?-?term)|(final)\s+exam)\b", re.I)
NOT_A_DATE = re.compile(r"\b\d{1,2}\s*-\s*\d{1,2}\b(?!\s*-\s*\d)|\b\d+\.\d+\b(?!\.\d)|\b\d+(?:\.\d+)?\s*%")      # "lectures 1-3", "2.5 marks"
OVER = re.compile(r"\b(grades?|marks?|results?|solutions?|average|compensation)\b", re.I)
TIME = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\b|\b([01]?\d|2[0-3]):([0-5]\d)\b", re.I)


def parse_date(text: str, near: dt.date, ahead: bool = True) -> str | None:
    """'Due 8/10 @ 11:59 PM' -> '2026-10-08T23:59'. No year written: the one that makes it closest to
    `near` (the day the file was put on the CMS), allowing for a deadline up to a month before it.
    ahead=False: simply the closest, for announcements that stay up all semester and have no day of their own."""
    m = ABOUT.search(text)
    for part in ([text[m.start():], text] if m else [text]):        # the date after "Deadline" comes first
        hits = []
        for rx, kind in DATES:
            for h in rx.finditer(part):
                d = _date(h.groups(), kind, near, ahead)
                if d:
                    hits.append((h.start(), -len(h.group()), d, h))
        if hits:
            _, _, d, h = min(hits, key=lambda x: x[:2])
            rest = part[:h.start()] + " " * len(h.group()) + part[h.end():]
            return d.isoformat() + _time(rest)
    return None


def _date(g, kind: str, near: dt.date, ahead: bool) -> dt.date | None:
    try:
        if kind == "ymd":
            y, mo, d = map(int, g)
        elif kind == "dmy":
            d, mo, y = int(g[0]), int(g[1]), g[2]
        elif kind == "dMy":
            d, mo, y = int(g[0]), MONTHS[g[1].lower()[:3]], g[2]
        else:
            d, mo, y = int(g[1]), MONTHS[g[0].lower()[:3]], g[2]
        if y:
            y = int(y)
            return dt.date(y + 2000 if y < 100 else y, mo, d)
        options = []
        for y in (near.year - 1, near.year, near.year + 1):
            try:
                options.append(dt.date(y, mo, d))
            except ValueError:              # 29 February
                pass
        later = [o for o in options if o >= near - dt.timedelta(days=31)] if ahead else []
        return min(later or options, key=lambda o: abs((o - near).days))
    except (ValueError, TypeError):
        return None


def _time(text: str) -> str:
    m = TIME.search(text)
    if not m:
        return "T23:59" if re.search(r"\bmidnight\b", text, re.I) else ""
    if m.group(3):
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if not 1 <= h <= 12 or mi > 59:
            return ""
        h = h % 12 + (12 if m.group(3).lower() == "p" else 0)
    else:
        h, mi = int(m.group(4)), int(m.group(5))
    return f"T{h:02d}:{mi:02d}"


def _entry(course_key: str, source_id: str, title: str, text: str, near: dt.date, ahead: bool = True) -> dict:
    text = re.sub(r"\s+", " ", text).strip()[:300]
    title = re.sub(r"\s+", " ", title).strip(" :-–.,")[:120] or "Deadline"
    key = hashlib.sha256(f"{course_key}|{source_id}|{title.lower()}".encode()).hexdigest()[:24]
    return {"key": key, "course_key": course_key, "title": title, "text": text, "due": parse_date(text, near, ahead)}


def _exam(line: str, course_key: str, today: dt.date) -> dict | None:
    """"Quiz 2 will be on Sunday 4/1" -> an exam date to confirm (kind "maybe"). It counts as one only when you say so."""
    m = EXAM.search(line)
    if not m or OVER.search(line):
        return None
    text = NOT_A_DATE.sub(" ", line[:m.start()] + " " + line[m.end():])
    due = parse_date(text, today, ahead=False)
    if not due or due[:10] < today.isoformat():
        return None
    title = f"Quiz {int(m[2])}" if m[1] else "Midterm" if m[3] else "Final"
    return {**_entry(course_key, "exam", title, line, today, ahead=False), "due": due, "kind": "maybe"}


def _day(upload_ts: str) -> dt.date:
    try:
        return dt.date.fromisoformat((upload_ts or "")[:10])
    except ValueError:
        return dt.date.today()


def from_items(rows: list[dict]) -> list[dict]:
    """Files whose title or description talks about a deadline ("Assignment 3" · "Deadline: Wednesday 9/12")."""
    out = []
    for r in rows:
        title, desc = r.get("title") or "", r.get("description") or ""
        text = desc if ABOUT.search(desc) else title if ABOUT.search(title) else ""
        if not text:
            continue
        name = title
        if text is title:       # "Milestone 1 Description deadline is 21/10" -> "Milestone 1 Description"
            name = title[:ABOUT.search(title).start()].strip(" :-–(") or title
        out.append(_entry(r["course_key"], r["content_id"], name, text, _day(r.get("upload_ts"))))
    return out


def from_page(html: str, course_key: str) -> list[dict]:
    """The announcement at the top of a course page: a heading, then "Deadline: Saturday, November 21st, 2026"."""
    box = BeautifulSoup(html, "html.parser").find("div", id=re.compile(r"_desc$"))
    if box is None:
        return []
    for br in box.find_all("br"):
        br.replace_with("\n")
    blocks = [b for b in box.find_all(["p", "li", "div", "h1", "h2", "h3", "h4", "h5", "td"])
              if not b.find(["p", "li", "div", "td"])] or [box]
    lines = [re.sub(r"[\s\xa0\ufffd]+", " ", ln).strip() for b in blocks for ln in b.get_text("").split("\n")]
    out, heading, today, used = [], "", dt.date.today(), {}
    for n, line in enumerate(lines):
        if not line:
            continue
        m = ABOUT.search(line)
        if not m:
            if len(line) <= 120 and "://" not in line and re.search(r"[^\W\d_]{3}", line) and not re.match(r"\d+\s*-", line):
                heading = line
            exam = _exam(line, course_key, today)
            if exam and exam["key"] not in {x["key"] for x in out}:
                out.append(exam)
            continue
        dated = parse_date(line, today, ahead=False)
        if not dated and not re.search(r"\b(dead\s?line|due)\b[^.]{0,40}[:=]|\bdeadline is\b", line, re.I):
            continue                        # "no late submissions after the deadline": not a deadline itself
        text = line
        if not dated and line.rstrip().endswith(":") and n + 1 < len(lines):
            text = f"{line} {lines[n + 1]}"                         # the date is on the next line
        before = line[:m.start()].strip(" :-–(*")
        what = FOR.search(line)
        title = (before if len(re.findall(r"[^\W\d_]", before)) > 3 else
                 what.group(1)[:1].upper() + what.group(1)[1:] if what else heading or "Deadline")
        used[title] = used.get(title, 0) + 1
        out.append(_entry(course_key, f"page{used[title]}", title, text, today, ahead=False))
    return out


# ---------------------------------------------------------------- the list the app keeps

def _plain(title: str) -> str:
    return re.sub(r"[\W_]+", "", title.lower())


def maybe(db) -> list[dict]:
    """Exam dates an announcement mentions, to confirm. Not the ones that are over, or that you have already. They're kept as
    hidden (1, and 2 once you said Ignore), so version 1.0 doesn't show them as deadlines."""
    mine = db.q("SELECT course_key,title,due FROM deadlines WHERE kind='exam' AND hidden=0")
    return [r for r in db.q("SELECT id,course_key,title,due,text,kind,source,hidden,edited FROM deadlines WHERE kind='maybe' AND hidden<2 ORDER BY due, id")
            if r["due"] and r["due"][:10] >= dt.date.today().isoformat()
            and not any(e["course_key"] == r["course_key"] and _plain(e["title"]).startswith(_plain(r["title"])) for e in mine)]


def shown(db) -> list[dict]:
    """The entries the app shows. The CMS often says the same thing twice (in the announcement and
    under the file): same course, same day and one title starting like the other is shown once."""
    rows = db.q("SELECT id,course_key,title,due,text,kind,source,hidden,edited FROM deadlines WHERE kind<>'maybe' "
                "ORDER BY due IS NULL, due, source='item', id")
    out, seen = [], {}
    for r in rows:
        if r["source"] != "you" and r["due"]:
            same, t = seen.setdefault((r["course_key"], r["due"][:10]), []), _plain(r["title"])
            if any(t.startswith(o) or o.startswith(t) for o in same):
                continue                    # also when you deleted the other one
            same.append(t)
        if not r["hidden"]:
            out.append(r)
    return out


def save_found(db, course_key: str, found: list[dict], kind: str):
    """Add new ones and follow changes on the CMS. Yours stay yours: an entry you edited or deleted is left alone.
    kind: 'item' or 'page', so reading one never drops what the other found."""
    now = time.time()
    for f in found:
        old = db.one("SELECT * FROM deadlines WHERE key=?", (f["key"],))
        if old is None:
            db.x("INSERT INTO deadlines (key,course_key,title,due,text,kind,source,hidden,created) VALUES (?,?,?,?,?,?,?,?,?)",
                 (f["key"], course_key, f["title"], f["due"], f["text"], f.get("kind", "deadline"), kind, int(f.get("kind") == "maybe"), now))
        elif not old["edited"] and old["text"] != f["text"]:
            db.x("UPDATE deadlines SET text=?, due=? WHERE id=?", (f["text"], f["due"], old["id"]))
        elif old["text"] != f["text"]:
            db.x("UPDATE deadlines SET text=? WHERE id=?", (f["text"], old["id"]))
    keys = {f["key"] for f in found}
    for old in db.q("SELECT id,key,due,edited FROM deadlines WHERE course_key=? AND source=?", (course_key, kind)):
        if old["key"] not in keys and not old["due"] and not old["edited"]:
            db.x("DELETE FROM deadlines WHERE id=?", (old["id"],))      # its text is gone from the CMS
