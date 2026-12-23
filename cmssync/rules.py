# SPDX-License-Identifier: GPL-3.0-or-later
"""Naming & sorting rules.

From the student's point of view: this decides "what is this file called on my
laptop, and which folder does it go in". It reads the messy CMS title
(e.g. "Sheet 7(Solution) [Updated]") and turns it into a clean name
(e.g. "Sheet 7 Solution.pdf") using the student's own rules.
"""
from __future__ import annotations

import copy
import datetime as dt
import re
from dataclasses import dataclass, asdict

from . import matcher

# Pieces a student can use inside a name pattern.
PLACEHOLDERS = {
    "{n}": "the number (Lecture 7 -> 7)",
    "{topic}": "text after ':' or ' - ' (Lecture 8: Vectors -> Vectors)",
    "{extra}": "other words after the number (Lecture 3 with examples -> with examples)",
    "{x|default}": "use 'default' when x is empty, e.g. {extra|Description}",
    "{title}": "the cleaned CMS title",
    "{exam}": "Quiz 2 / Midterm / Final (for formula sheets)",
    "{category}": "the CMS category (Lecture slides, Tutorial notes...)",
    "{week}": "the week number",
    "{seq}": "counts files this rule matched, oldest first (custom rules; 'Start counting at' sets the first)",
    "{1}, {2}...": "parts captured by a regex custom rule",
}

TYPES = ["lecture", "tutorial", "sheet", "assignment", "lab", "labmanual",
         "formula", "milestone", "exam", "project", "other"]

DEFAULT_RULES = {
    "types": {
        "lecture":    {"name": "Lecture {n} {extra}", "solution": "Lecture {n} {extra}",              "folder": ""},
        "tutorial":   {"name": "Tutorial {n} {extra}", "solution": "Tutorial {n} Solution",    "folder": ""},
        "sheet":      {"name": "Sheet {n} {extra}", "solution": "Sheet {n} Solution",       "folder": ""},
        "assignment": {"name": "Assignment {n} {extra}", "solution": "Assignment {n} Solution",  "folder": ""},
        "lab":        {"name": "Lab {n} {extra}", "solution": "Lab {n} Solution",         "folder": "Lab"},
        "labmanual":  {"name": "Lab Manual {n}", "solution": "Lab Manual {n} Solution",  "folder": "Lab"},
        "formula":    {"name": "Formula Sheet - {exam}", "solution": "Formula Sheet - {exam}", "folder": ""},
        "milestone":  {"name": "Milestone {n} {extra|Description}", "solution": "Milestone {n} Solution", "folder": "Project"},
        "exam":       {"name": "{title}",        "solution": "{title}",                  "folder": ""},
        "project":    {"name": "{title}",        "solution": "{title}",                  "folder": "Project"},
    },
    # per-course changes, keyed by course code, e.g. {"ENGR501": {"sheet": {...}}}
    "course_overrides": {},
    # ordered list, first match wins
    "custom": [],
    # CMS categories to never download, e.g. ["Other"]
    "ignore_categories": [],
    # what to do with files no rule understands: "review" (-> _Inbox) or "cms_name"
    "unknown": "review",
}

# (type, regex). Order matters. Anchored ones must be at the start of the title,
# so "Detailed Discussion of Sheet 8" is NOT treated as "Sheet 8".
_DETECT = [
    ("formula",   re.compile(r"\bformula(?:e|s)?\b", re.I), False),
    ("milestone", re.compile(r"\bmilestone\s*(\d+)", re.I), False),
    ("labmanual", re.compile(r"^lab\s*manual\s*(\d+)", re.I), True),
    ("lab",       re.compile(r"^lab\s*(\d+)", re.I), True),
    ("lecture",   re.compile(r"^(?:lecture|lec)\s*(\d+)", re.I), True),
    ("tutorial",  re.compile(r"^(?:tutorial|tut)\s*(\d+)", re.I), True),
    ("sheet",     re.compile(r"^(?:sheet|problem\s*set|exercise)\s*(\d+)", re.I), True),
    ("assignment", re.compile(r"^(?:assignment|assign)\s*(\d+)", re.I), True),
    ("exam",      re.compile(r"^(?:quiz|midterm|final)\b", re.I), True),
    ("project",   re.compile(r"^project\b", re.I), True),
]

_SOLUTION_RE = re.compile(r"\bsol(?:ution|utions|\.)?\b|\bsolved\b|model\s+answer", re.I)
_TAG_RE = re.compile(r"[\[(]\s*(updated|new|exercise|other|project|edited|final version)\s*[\])]", re.I)
_SOL_TAG_RE = re.compile(r"[\[(]\s*(?:with\s+)?solutions?\s*[\])]", re.I)
_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


@dataclass
class Plan:
    status: str        # "ok", "review" or "ignore"
    type: str
    name: str          # file name without extension
    folder: str        # subfolder inside the course folder ("" = course folder itself)
    reason: str        # which rule decided, shown in the UI
    n: str = ""        # the number in the title, if any

    def to_dict(self):
        return asdict(self)


def _squeeze(text: str) -> str:
    """Every run of spaces as one space. The patterns below count on it: with long runs they would get slow."""
    return re.sub(r"\s+", " ", text)


def clean_title(title: str) -> str:
    t = title.replace("_", " ")
    t = _TAG_RE.sub(" ", t)
    t = re.sub(r"(\w)\(", r"\1 (", t)          # "Sheet 7(Solution)" -> "Sheet 7 (Solution)"
    return _squeeze(t).strip(" -")


def safe_name(name: str) -> str:
    n = name.replace(":", " -")
    n = _INVALID.sub("-", n)
    n = re.sub(r"\s+", " ", n).strip(" .-")
    return n[:150] or "Untitled"


def is_solution(title: str) -> bool:
    return bool(_SOLUTION_RE.search(title))


_FORMULA_N_RE = re.compile(r"\bformula(?:e|s)?(?: ?sheet)? ?[-#]? ?(\d{1,2})\b", re.I)
_LECTURE_NOTES_RE = re.compile(r"lecture(?:\s*(?:notes?|slides?))?", re.I)       # the whole title, no number
CATEGORY_REASON = "CMS category"            # how the reason starts when only the category decided


def _exam_label(t: str) -> str:
    m = re.search(r"quiz\s*(\d+)", t, re.I)
    if m:
        return f"Quiz {m.group(1)}"
    for word in ("midterm", "final"):
        if re.search(word, t, re.I):
            return word.capitalize()
    return ""


def _strip_sol(text: str) -> str:
    text = _SOL_TAG_RE.sub("", text)
    text = re.sub(r"\b(?:with\s+)?sol(?:ution|utions|\.)?\b|\bsolved\b|model\s+answer", "", text, flags=re.I)
    text = re.sub(r"\(\s*\)", "", text)
    return _squeeze(text).strip(" -")


_SLIDES_RE = re.compile(r"(?:^|[ -]) ?slides?\b", re.I)
_DEADLINE_RE = re.compile(r" ?[-,(]? ?\b(?:deadline|due)\b.*$", re.I)


def _tidy(text: str) -> str:
    """Drop words that only describe the upload: 'slides', 'deadline is 21/10'."""
    text = _DEADLINE_RE.sub("", _squeeze(text))
    text = _SLIDES_RE.sub(" ", text)
    return _squeeze(text).strip(" -")


def _number(t: str, m: re.Match) -> tuple[str, int]:
    """The number a rule matched, keeping a sub-number: 'Tutorial 4.1' -> ('4.1', end)."""
    n, end = str(int(m.group(1))), m.end()
    sub = re.match(r"\.(\d+)\b", t[end:])
    if sub:
        n, end = f"{n}.{sub.group(1)}", end + sub.end()
    return n, end


def _topic_extra(t: str, num_end: int) -> tuple[str, str]:
    """Split what follows the number into (topic, extra)."""
    rest = t[num_end:]
    m = re.match(r" ?(?::|-|–) ?(.+)$", rest)
    if m:
        return _tidy(_strip_sol(m.group(1))), ""
    extra = _tidy(_strip_sol(rest))
    if len(extra) > 2 and extra[0] == "(" and extra[-1] == ")":     # "Tutorial 9 (double stars 2)": a topic in brackets
        return extra[1:-1].strip(), ""
    return "", extra


def _fill(template: str, values: dict) -> str | None:
    """Fill {placeholders}; returns None if a needed value is missing."""
    missing = False

    def rep(m):
        nonlocal missing
        key, _, default = m.group(1).partition("|")
        v = values.get(key, "") or default
        if v in ("", None):
            if key in ("n", "exam", "seq", "1", "2", "3"):
                missing = True
            return ""
        return str(v)

    out = re.sub(r"\{(\w+(?:\|[^}]*)?)\}", rep, template)
    if missing:
        return None
    out = re.sub(r" ?- ?$", "", _squeeze(out))      # "Sheet 8 - " when topic is empty
    return _squeeze(out.replace(" - - ", " - ")).strip()


def merged_rules(user_rules: dict | None) -> dict:
    r = copy.deepcopy(DEFAULT_RULES)
    if not user_rules:
        return r
    for k, v in user_rules.items():
        if k == "types" and isinstance(v, dict):
            for t, spec in v.items():
                r["types"].setdefault(t, {}).update(spec)
        else:
            r[k] = copy.deepcopy(v)
    return r


def _custom_match(rule: dict, item: dict) -> dict | None:
    pat = rule.get("pattern", "")
    if not pat:
        return None
    hay = item.get("title", "")
    kind = rule.get("match", "contains")
    if kind == "contains":
        return {} if pat.lower() in hay.lower() else None
    if kind == "exact":
        return {} if pat.strip().lower() == hay.strip().lower() else None
    if kind == "category":
        return {} if pat.strip().lower() == item.get("category", "").strip().lower() else None
    if kind == "regex":
        found = matcher.search(pat, hay)        # RuleError when it takes too long
        return None if found is None else {str(i + 1): g for i, g in enumerate(found)}
    return None


def check_custom(user_rules: dict, titles: list[str]):
    """Try the regex rules on these titles, and on some that make slow rules show themselves. RuleError names the one that's too slow."""
    for i, rule in enumerate(user_rules.get("custom") or []):
        if rule.get("match") != "regex" or not rule.get("pattern"):
            continue
        try:
            for title in (*matcher.PROBES, *titles):
                matcher.search(rule["pattern"], title)
        except matcher.TooSlow:
            raise matcher.TooSlow(f"Custom rule #{i+1} takes too long on some titles, so it can't be used. Make its regex simpler: {rule['pattern'][:80]}") from None
        except matcher.RuleError:
            raise matcher.RuleError(f"Custom rule #{i+1} can't be tried right now. Try again in a moment.") from None


def plan(item: dict, course_code: str, user_rules: dict | None = None) -> Plan:
    """Decide the name and folder for one CMS file."""
    rules = merged_rules(user_rules)
    title_raw = item.get("title", "")
    t = clean_title(title_raw)
    sol = is_solution(t)
    week_m = re.search(r"week\s*(\d+)", item.get("week", ""), re.I)
    values = {
        "title": safe_name(_SOL_TAG_RE.sub("", t).strip()),
        "category": item.get("category", ""),
        "week": week_m.group(1) if week_m else "",
        "exam": _exam_label(t),
        "n": "", "topic": "", "extra": "",
    }

    # 1) the student's custom rules, in order
    for i, rule in enumerate(rules.get("custom", [])):
        rc = rule.get("course", "*") or "*"
        if rc != "*" and rc.upper() != course_code.upper():
            continue
        try:
            groups = _custom_match(rule, item)
        except matcher.RuleError as e:          # not the next rule: that would give the file another rule's name
            return Plan("review", "custom", values["title"], "", f"Custom rule #{i+1} {e.text}: needs review")
        if groups is None:
            continue
        if rule.get("action") == "ignore":
            return Plan("ignore", "custom", values["title"], "", f"Custom rule #{i+1}: ignore")
        # let custom rules still use {n}/{topic} if the title has them
        for _, rx, _a in _DETECT:
            m = rx.search(t)
            if m and m.groups() and m.group(1) and m.group(1).isdigit():
                values["n"], end = _number(t, m)
                values["topic"], values["extra"] = _topic_extra(t, end)
                break
        if "{seq" in (rule.get("name") or ""):
            values["seq"] = str(item["_seq"][i]) if i in item.get("_seq", {}) else ""
        vals = {**values, **groups}
        name = _fill(rule.get("name") or "{title}", vals)
        if name is None:
            return Plan("review", "custom", values["title"], "", f"Custom rule #{i+1} needs a value the title doesn't have")
        return Plan("ok", "custom", safe_name(name), safe_name(rule.get("folder", "")) if rule.get("folder") else "",
                    f"Custom rule #{i+1}" + (f" ({rule['note']})" if rule.get("note") else ""), values["n"])

    # 2) ignored categories
    if item.get("category", "").strip().lower() in [c.strip().lower() for c in rules.get("ignore_categories", [])]:
        return Plan("ignore", "category", values["title"], "", f"Category '{item.get('category')}' is ignored")

    # 3) built-in type detection
    for typ, rx, _anchored in _DETECT:
        m = rx.search(t)
        if not m:
            continue
        if m.groups() and m.group(1) and m.group(1).isdigit():
            values["n"], end = _number(t, m)
            values["topic"], values["extra"] = _topic_extra(t, end)
        spec = dict(rules["types"].get(typ, {}))
        over = rules.get("course_overrides", {}).get(course_code, {}).get(typ)
        if over:
            spec.update(over)
        template = spec.get("solution" if sol else "name") or "{title}"
        name = _fill(template, values)
        formula_n = _FORMULA_N_RE.search(t) if typ == "formula" and not values["exam"] else None
        if name is None and formula_n:              # "Formula Sheet 1": a number instead of an exam
            values["n"] = str(int(formula_n.group(1)))
            name = f"Formula Sheet {values['n']}"
        if name is None:
            break
        src = f"{course_code} rule for '{typ}'" if over else f"Default rule for '{typ}'"
        return Plan("ok", typ, safe_name(name), safe_name(spec.get("folder", "")) if spec.get("folder") else "",
                    src, values["n"])

    # "Lecture Notes" without a number: the week tells it apart from the next one
    if values["week"] and _LECTURE_NOTES_RE.fullmatch(t):
        spec = {**rules["types"]["lecture"], **rules.get("course_overrides", {}).get(course_code, {}).get("lecture", {})}
        return Plan("ok", "lecture", f"{values['title']} - Week {values['week']}",
                    safe_name(spec.get("folder", "")) if spec.get("folder") else "",
                    "Default rule for 'lecture' (no number: the week is added)")

    # 4) no type word in the title: go by the CMS category and keep the title
    cat = item.get("category", "").strip()
    if cat:
        return Plan("ok", "other", values["title"], "Project" if cat.lower() == "project" else "",
                    f"{CATEGORY_REASON} '{cat}': kept the title")

    # 5) nothing understood it
    if rules.get("unknown") == "cms_name":
        stem = re.sub(r"\.[A-Za-z0-9]{1,6}$", "", item.get("cms_filename") or "") or values["title"]
        return Plan("ok", "other", safe_name(clean_title(stem)), "", "No rule matched: kept the CMS name")
    return Plan("review", "other", values["title"], "", "No rule matched: needs review")


_KINDS = {"labmanual": "lab", "milestone": "project", "formula": "exam"}
_EXAM_RE = re.compile(r"\b(?:quiz|mid-?term|exam)s?\s*\d*\b|^finals\b|\b(?:sample|past|old|mock|practice)\s+finals?\b", re.I)      # anywhere in the title: "Sample Midterm"
_CATEGORY_KINDS = (("lecture", "lecture"), ("tutorial", "tutorial"), ("exercise", "sheet"), ("sheet", "sheet"),
                   ("assignment", "assignment"), ("lab", "lab"), ("project", "project"))


def kind_of(item: dict) -> str:
    """Which type folder a file belongs in (layout.TYPES): by its title, else by its CMS category."""
    t = clean_title(item.get("title") or "")
    for typ, rx, _ in _DETECT:
        if rx.search(t):
            if typ == "exam" and re.search(r"\bprojects?\b", t, re.I):         # "Final Project Description"
                return "project"
            return _KINDS.get(typ, typ)
    if _EXAM_RE.search(t):
        return "exam"
    cat = (item.get("category") or "").lower()
    return next((k for word, k in _CATEGORY_KINDS if word in cat), "other")


def is_formula(title: str) -> bool:
    return bool(_DETECT[0][1].search(clean_title(title)))


def week_number(week: str) -> int:
    m = re.search(r"week\s*(\d+)", week or "", re.I)
    return int(m.group(1)) if m else 0


def week_date(week: str) -> dt.date | None:
    """Some courses name a week by the day it starts: "Week: 2025-11-18"."""
    m = re.match(r"week:\s*(\d{4})-(\d{1,2})-(\d{1,2})", (week or "").strip(), re.I)
    try:
        return dt.date(*map(int, m.groups())) if m else None
    except ValueError:
        return None


def week_order(items: list[dict]) -> dict:
    """{content_id: number of its week} for the files of one course, -1 without a week. Dated weeks are counted
    from the first one, as on the Files page."""
    dates = {it["content_id"]: week_date(it["week"]) for it in items}
    first = min((d for d in dates.values() if d), default=None)
    return {it["content_id"]: 1 + round((dates[it["content_id"]] - first).days / 7) if dates[it["content_id"]]
            else week_number(it["week"]) or -1 for it in items}


def sequence_numbers(items: list[dict], course_code: str, user_rules: dict | None = None) -> dict:
    """For custom rules using {seq}: number each file the rule matches, oldest week first.

    Returns {content_id: {rule_index: number}}. Items need title, week and upload_ts.
    """
    rules = merged_rules(user_rules)
    out: dict = {}
    for i, rule in enumerate(rules.get("custom", [])):
        if "{seq" not in (rule.get("name") or ""):
            continue
        rc = rule.get("course", "*") or "*"
        if rc != "*" and rc.upper() != course_code.upper():
            continue
        try:
            hits = [it for it in items if _custom_match(rule, it) is not None]
        except matcher.RuleError:               # plan() says so for each file
            continue
        hits.sort(key=lambda it: (week_number(it.get("week", "")), it.get("upload_ts") or ""))
        start = int(rule.get("start", 1) or 0)
        for k, it in enumerate(hits):
            out.setdefault(it["content_id"], {})[i] = start + k
    return out
