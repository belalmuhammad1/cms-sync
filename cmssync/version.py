# SPDX-License-Identifier: GPL-3.0-or-later
"""The app's version, and what changed in each one (read from CHANGELOG.md, so it's written once)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

VERSION = "1.1.0-beta.1"           # raise it at each rebuild, with a new entry at the top of CHANGELOG.md
FILE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "CHANGELOG.md"


def number(version: str) -> tuple:
    """To compare: 1.1.0-beta.1 comes after 1.0.1 and before 1.1.0."""
    main, _, test = (version or "").partition("-")
    n = [int(x) for x in re.findall(r"\d+", main)]
    return (*(n + [0, 0, 0])[:3], *((0, *(int(x) for x in re.findall(r"\d+", test))) if test else (1,))) if n else ()


def changes() -> list[dict]:
    """[{version, name, date, groups: [{title, items}]}], newest first."""
    out: list[dict] = []
    try:
        lines = FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        if m := re.match(r"## (\d+(?:\.\d+)*(?:-[a-z]+\.\d+)?)(?: — ([^(]+?))?(?: \((.+)\))?\s*$", line):
            out.append({"version": m[1], "name": m[2] or "", "date": m[3] or "", "groups": []})
        elif out and line.startswith("### "):
            out[-1]["groups"].append({"title": line[4:].strip(), "items": []})
        elif out and line.startswith("- "):
            if not out[-1]["groups"]:
                out[-1]["groups"].append({"title": "", "items": []})
            out[-1]["groups"][-1]["items"].append(line[2:].strip())
    return out


def unseen(seen: str) -> list[str]:
    """The versions that came after the one the student last read about."""
    return [c["version"] for c in changes() if number(seen) < number(c["version"]) <= number(VERSION)]
