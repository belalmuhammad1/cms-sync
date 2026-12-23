# SPDX-License-Identifier: GPL-3.0-or-later
"""What a check found, in one sentence.

From the student's point of view: "2 new in Intro to Robotics, 1 updated in Signals Basics (Lecture 3:
now 32 pages, was 28)", the same words in the app and in the Windows pop-up. Clicking it shows those files.
"""
from __future__ import annotations

import os


def _pages(path: str) -> int:
    try:
        if not path.lower().endswith(".pdf") or os.path.getsize(path) > 100_000_000:
            return 0
        from pypdf import PdfReader
        return len(PdfReader(path).pages)
    except Exception:           # damaged, locked or gone: then it's simply not mentioned
        return 0


def collect(db, since: float, run_id: str) -> list[dict]:
    """The files that are new or changed on the CMS since `since` (when the check began), waiting or downloaded."""
    out = []
    for r in db.q("SELECT content_id,course_key,title,status,change,changed_at,first_seen,update_seen FROM items "
                  "WHERE status<>'ignored' AND (first_seen>=? OR update_seen>=? OR changed_at>=?) ORDER BY course_key, title", (since,) * 3):
        updated = (r["update_seen"] or 0) >= since if r["status"] == "pending_update" else \
            r["change"] == "updated" and (r["changed_at"] or 0) >= since
        if not updated and not ((r["first_seen"] or 0) >= since and not (r["status"] == "have" and r["change"] != "new")):
            continue
        out.append({"id": r["content_id"], "course": r["course_key"], "title": r["title"], "kind": "updated" if updated else "new", "note": ""})
    ups = [f for f in out if f["kind"] == "updated"]
    for f in ups if len(ups) <= 5 else []:         # more aren't named in the sentence
        a = db.one("SELECT path, old_path FROM activity WHERE run_id=? AND content_id=? AND action='replaced'", (run_id, f["id"]))
        now, was = (_pages(a["path"]), _pages(a["old_path"])) if a else (0, 0)
        if now and was and now != was:
            f["note"] = f"now {now} page{'s' if now != 1 else ''}, was {was}"
    return out


def counts(found: list[dict]) -> str:
    n = {k: sum(f["kind"] == k for f in found) for k in ("new", "updated")}
    return ", ".join(f"{n[k]} {k}" for k in n if n[k])


def say(found: list[dict], names: dict[str, str], review: int = 0, errors: int = 0) -> str:
    """names: {course key: what the student calls the course}"""
    by: dict[str, list[dict]] = {}
    for f in found:
        by.setdefault(f["course"], []).append(f)
    parts = []
    for key, files in sorted(by.items(), key=lambda x: -len(x[1]))[:3]:
        text = f"{counts(files).replace(', ', ' and ')} in {names.get(key) or key}"
        if len(files) == 1 or any(f["note"] for f in files) and len(files) <= 3:
            some = files if len(files) == 1 else [f for f in files if f["note"]]
            text += " (" + "; ".join(f["title"][:60] + (": " + f["note"] if f["note"] else "") for f in some) + ")"
        parts.append(text)
    if len(by) > 3:
        parts.append(f"{sum(len(v) for v in by.values()) - sum(len(v) for v in sorted(by.values(), key=len)[-3:])} more in other courses")
    text = ", ".join(parts) or "Nothing new on the CMS"
    if review:
        text += f". {review} need{'s' if review == 1 else ''} review"
    if errors:
        text += f". {errors} couldn't be downloaded"
    return text
