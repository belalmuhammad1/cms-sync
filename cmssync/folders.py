# SPDX-License-Identifier: GPL-3.0-or-later
"""Choosing each course's folder automatically.

From the student's point of view: you don't have to type folder names. For each
course the app picks, in this order:
  1. a folder name you typed yourself (never overwritten),
  2. one of your existing folders that clearly matches the course: its code
     ("CSEN407"), its name, or a short form ("CO", "Col Theory", "Stat 5"),
  3. if that's unclear, the existing folder holding the most files that are
     also on this course's CMS page (same size),
  4. otherwise a new folder named after the course.
No two courses ever share a folder. This only decides names; folders are
created later, when a file is actually downloaded.
"""
from __future__ import annotations

import re
from typing import Callable

from .rules import safe_name

CONFIDENT = 60          # name score needed to pick an existing folder by name alone
RIVAL_MARGIN = 10       # another folder this close to the best one = "ambiguous"
MIN_FILES = 2           # matching files needed to claim a folder whose name says nothing
_STOP = {"and", "of", "the", "to", "in", "for", "a", "an", "with", "on"}


def folder_mode(cfg: dict) -> str:
    """'manual' if the student typed the folder, else 'auto'.
    Older settings have no folder_mode: a folder other than the course code was typed by hand."""
    m = cfg.get("folder_mode")
    if m in ("auto", "manual"):
        return m
    f = (cfg.get("folder") or "").strip()
    return "auto" if not f or f == cfg.get("code") else "manual"


def _tokens(s: str) -> list[str]:
    s = (s or "").lower().replace("&", " and ")
    return [t for t in re.findall(r"[a-z]+|\d+", s) if t not in _STOP]


def _word_match(a: str, b: str) -> bool:
    if a == b or a.rstrip("s") == b.rstrip("s"):
        return True
    if a.isdigit() or b.isdigit():
        return False
    return (len(a) >= 3 and b.startswith(a)) or (len(b) >= 3 and a.startswith(b))


def _initials(text: str) -> str:
    return "".join(t[0] for t in _tokens(text) if not t.isdigit())


def score(folder: str, code: str, name: str) -> int:
    """How sure we are that `folder` belongs to this course (0 = not at all, 100 = certain)."""
    f = folder.lower()
    code_l = (code or "").lower()
    m = re.match(r"([a-z]+)\s*(\d+)", code_l)
    letters, digits = (m.group(1), m.group(2)) if m else ("", "")
    if code_l and re.sub(r"[^a-z0-9]", "", f) == code_l:
        return 100                                          # "CSEN407", "csen 407"
    if letters and re.search(rf"\b{letters}\s*-?\s*{digits}\b", f):
        return 95                                           # "CSEN407 - CO"
    ft, nt = _tokens(folder), _tokens(name)
    if letters and len(ft) == 2 and _word_match(ft[0], letters) and ft[1] in (digits, digits[:1]):
        return 75                                           # "Stat 5" for STAT502
    if not ft or not nt:
        return 0
    if sorted(ft) == sorted(nt):
        return 90                                           # same words, any order
    if len(ft) == 1 and len(ft[0]) >= 2 and not ft[0].isdigit():
        # "CO" = Compiler Optimization (and Program Analysis): initials of the
        # whole name, or of the part before the first "and" / ":" / " - "
        first = re.split(r"\s+(?:and|&)\s+|:|\s-\s", name, maxsplit=1)[0]
        if ft[0] in (_initials(name), _initials(first)):
            return 80
    # every folder word is (a short form of) a different word of the course name
    free = list(nt)
    for w in ft:
        hit = next((x for x in free if _word_match(w, x)), None)
        if hit is None:
            return 0
        free.remove(hit)
    coverage = (len(nt) - len(free)) / len(nt)
    return int(50 + 30 * coverage)                          # "Col Theory" = 80, "Power" of 2 words = 65


SizeMatch = Callable[[str, list[str]], dict[str, int]]


def choose(courses: dict, decide: set[str], existing: list[str],
           size_match: SizeMatch | None = None) -> dict[str, dict]:
    """Pick folders for the course keys in `decide`.

    courses:   key -> course settings (code, name, folder, folder_mode)
    existing:  names of the subfolders already in the main folder
    size_match(key, candidate_folders) -> {folder: number of matching files}
    Returns key -> {"folder", "folder_reason", "folder_how"}.
    """
    taken = {(c.get("folder") or "").lower() for k, c in courses.items() if k not in decide and c.get("folder")}
    free = [f for f in existing if f.lower() not in taken]
    out: dict[str, dict] = {}

    def give(k, folder, how, why):
        out[k] = {"folder": folder, "folder_how": how, "folder_reason": why}
        taken.add(folder.lower())

    def sc(k, f):
        c = courses[k]
        return score(f, c.get("code", ""), c.get("name", ""))

    # 1) clear name matches, best first
    pending = set(decide)
    ambiguous: dict[str, list[str]] = {}
    pairs = sorted(((sc(k, f), k, f) for k in decide for f in free), key=lambda p: (-p[0], p[1], p[2]))
    for s, k, f in pairs:
        if s < CONFIDENT:
            break
        if k not in pending or k in ambiguous or f.lower() in taken:
            continue
        rivals = [g for g in free if g != f and g.lower() not in taken and sc(k, g) >= max(CONFIDENT, s - RIVAL_MARGIN)]
        if rivals:
            ambiguous[k] = [f, *rivals]     # stays pending: step 2 looks at the files
        else:
            pending.discard(k)
            give(k, f, "name", f"Found your existing folder '{f}'")

    # 2) unclear or no match: which existing folder holds this course's files?
    #    A folder whose name already looked right needs 1 matching file; any other folder needs
    #    MIN_FILES, since one file of the same size can be a coincidence.
    if size_match and pending:
        claims: dict[str, list[tuple[bool, int, str]]] = {}
        for k in sorted(pending):
            by_name = k in ambiguous
            cands = [f for f in (ambiguous.get(k) or free) if f.lower() not in taken]
            if not cands:
                continue
            counts = size_match(k, cands)
            ranked = sorted(((n, f) for f, n in counts.items() if n >= (1 if by_name else MIN_FILES)), reverse=True)
            if ranked and (len(ranked) == 1 or ranked[0][0] > ranked[1][0]):
                claims.setdefault(ranked[0][1], []).append((by_name, ranked[0][0], k))
        for f, cl in sorted(claims.items()):
            cl.sort(reverse=True)
            if len(cl) > 1 and cl[0][:2] == cl[1][:2]:
                continue                    # two courses equally likely: don't guess
            _, n, k = cl[0]
            pending.discard(k)
            give(k, f, "files", f"Matched by files: {n} of your files in '{f}' are on this course's CMS page")

    # 3) a new folder named after the course
    existing_l = {f.lower() for f in existing}
    for k in sorted(pending):
        c = courses[k]
        code = c.get("code") or k
        base = safe_name(c["name"]) if c.get("name") else code
        name = base
        if name.lower() in taken or name.lower() in existing_l:
            name = f"{base} ({code})"
        why = "New folder from course name" if c.get("name") else "New folder from course code (name not known yet)"
        if k in ambiguous:
            why += " (couldn't tell which of " + ", ".join(f"'{f}'" for f in ambiguous[k]) + " is yours)"
        give(k, name, "new", why)
    return out
