# SPDX-License-Identifier: GPL-3.0-or-later
"""The AI toolbox: course material in the form an AI can take.

From the student's point of view: pick a course and weeks or an exam, and get any of four things in one folder (outside
your course folders): a zip with everything, a few PDFs that fit an AI's limits, the same as plain text, or a flat
folder of copies to select all at once. Each says what's in it, by type and week, so the AI knows too. Formula sheets
and past exams come first. Your files are only read, and nothing is sent anywhere: you upload it yourself.
"""
from __future__ import annotations

import collections
import ctypes
import datetime as dt
import io
import json
import math
import os
import re
import shutil
import tempfile
import threading
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from . import bundle, deadlines
from . import rules as R
from .bundle import BundleError
from .errors import plain
from .search import tidy
from .store import app_dir

TOOLS = ("zip", "pdf", "text", "folder", "one")       # one: a single PDF for yourself (bundle.py), never recommended for an AI
MB = 1024 * 1024
# What each AI takes: one PDF (pages, MB), one text file (characters), how many files. Estimates from published limits,
# on the low side so there's room for the question and the answer. You can change the numbers in Settings.
# use: the recommended tools, best first; zip: does it take zips?
AIS = {
    "gemini_free": {"name": "Gemini (free)", "pages": 40, "mb": 20, "chars": 60_000, "files": 10, "use": ["text"], "zip": "Gemini doesn't accept zip files",
                    "why": "The free plan reads little at a time (32k context) and text takes the least room. Give it one or two parts per chat."},
    "gemini_plus": {"name": "Gemini (Google AI Plus)", "pages": 150, "mb": 40, "chars": 250_000, "files": 10, "use": ["pdf", "text"], "zip": "Gemini doesn't accept zip files",
                    "why": "PDFs keep the pictures and diagrams. Much more fits as text, when a course is too long for its 128k context."},
    "gemini_pro": {"name": "Gemini (Google AI Pro / Ultra / AI Studio)", "pages": 900, "mb": 80, "chars": 1_500_000, "files": 10, "use": ["pdf"], "zip": "Gemini doesn't accept zip files",
                   "why": "It reads whole PDFs, pictures included, and there's room for a lot (1M context)."},
    "chatgpt_free": {"name": "ChatGPT (free)", "pages": 200, "mb": 50, "chars": 400_000, "files": 3, "use": ["text"], "zip": "ChatGPT often can't open zip files",
                     "why": "Free users can upload only 3 files a day, and text fits the most into them."},
    "chatgpt_paid": {"name": "ChatGPT (paid)", "pages": 300, "mb": 100, "chars": 1_000_000, "files": 10, "use": ["pdf", "text"], "zip": "ChatGPT often can't open zip files",
                     "why": "PDFs keep the pictures and diagrams. The text version fits more, when a course is very long."},
    "claude": {"name": "Claude", "pages": 100, "mb": 30, "chars": 400_000, "files": 20, "use": ["zip", "pdf"], "zip": "",
               "why": "It unpacks the zip and reads the files in it. If your Claude chat can't open zips, use the PDF parts."},
    "notebooklm": {"name": "NotebookLM", "pages": 500, "mb": 100, "chars": 2_500_000, "files": 50, "use": ["folder"], "zip": "NotebookLM doesn't accept zip files",
                   "why": "With separate files its answers name the file they come from. With more than 50, the smallest of a week are merged."},
}
CUSTOM = {"pages": 50, "mb": 20, "chars": 60_000, "files": 10}
RANGES = {"pages": (5, 5000), "mb": (1, 500), "chars": (5000, 10_000_000), "files": (1, 300)}
GUESS = 20                  # pages of an Office file that doesn't say how long it is, about: for the estimate only
TEXT_PAGE = 350             # characters on a slide or page, about (as in real course files), until Search has read the file
PROMPTS = ["Summarise each lecture in bullet points, week by week.",
           "Make 10 exam-style questions with full solutions, in the style of the past exams.",
           "Explain every formula, defining what each symbol means before using it.",
           "Quiz me one question at a time and wait for my answer before giving feedback.",
           "List the topics most likely to come in the exam and what to revise for each."]


# ---------------------------------------------------------------- what it's called

def is_reference(f: dict) -> bool:
    return f["kind"] == "exam"


def label(f: dict) -> str:
    """The type, as the AI reads it."""
    name = "Formula sheet" if f["formula"] else "Past exam" if f["kind"] == "exam" else bundle.KINDS[f["kind"]]
    return name + (" solution" if f["solution"] else "")


def when(f: dict) -> str:
    return f"Week {f['n']}" if f["n"] > 0 else "No week"


def in_order(listed: list[dict]) -> list[dict]:
    """Formula sheets, then past exams, then week by week as in the exam bundle."""
    return sorted(listed, key=lambda f: 0 if f["formula"] else 1 if is_reference(f) else 2)


def _title(f: dict) -> str:
    return R.safe_name(f["title"])[:70].strip(" .")


def copy_name(f: dict, ext: str) -> str:
    """"W03 - Lecture - Gears.pdf": sorts by week, and says what it is."""
    front = "00" if is_reference(f) else f"W{f['n']:02d}" if f["n"] > 0 else "No week"
    return f"{front} - {label(f)} - {_title(f)}{ext}"


# ---------------------------------------------------------------- where it goes

def documents() -> Path:
    """Your Documents folder, also when OneDrive moved it."""
    if os.name == "nt":
        try:
            buf, who = ctypes.c_wchar_p(), (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID("fdd39ad0-238f-46af-adb4-6c85480369c7").bytes_le)
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(who), 0, None, ctypes.byref(buf)) == 0:  # type: ignore[attr-defined]
                found = Path(buf.value)
                ctypes.windll.ole32.CoTaskMemFree(buf)  # type: ignore[attr-defined]
                return found
        except (OSError, AttributeError, TypeError):
            pass
    return Path.home() / "Documents"


def folder(s, key: str = "") -> Path:
    """Where exports go: the folder from Settings. key: of this course, so the one you chose for it on the Export page, or chose last."""
    to = s["export_to"] or {}
    mine = (to.get("courses", {}).get(key) or to.get("last")) if key else ""
    return Path(mine or s["exports_folder"]) if mine or s["exports_folder"] else documents() / "CMS Sync exports"


def save_to(s, key: str, path=None) -> Path:
    """"Change…" on the Export page: for this course, and for the others where you didn't choose one. No path: back to the one in Settings."""
    to = s["export_to"] or {}
    courses = {k: v for k, v in to.get("courses", {}).items() if k != key}
    if path:
        path = check_folder(s, path)
        writable(Path(path))
        s["export_to"] = {"last": path, "courses": {**courses, key: path}}
    else:
        s["export_to"] = {"last": "", "courses": courses}
    return folder(s, key)


def writable(d: Path):
    """Can files be made there? Tried with an empty one, that's gone again at once."""
    try:
        d.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=d):
            pass
    except OSError:
        raise BundleError(f"CMS Sync can't save files in {d}. Is the drive there, and are you allowed to write in it? Choose another folder.")


def check_folder(s, text) -> str:
    """A folder you typed or picked. Not inside a semester's folder: the copies there would look like course files."""
    f = str(text or "").strip().strip('"')
    if not f:
        return ""
    if not os.path.isabs(f):
        raise BundleError("Type the whole path, like D:\\Exports, or use Browse.")
    f = os.path.normpath(f)
    for sem in s.data["semesters"].values():
        root = sem.get("root_folder")
        if root and (os.path.normcase(f) + os.sep).startswith(os.path.normcase(os.path.normpath(root)).rstrip(os.sep) + os.sep):
            raise BundleError("That's inside a semester's folder. Choose one outside it, so the copies aren't taken for course files.")
    from . import firstrun                          # it uses this module too
    p = firstrun._norm(f)
    for sem in s.data["semesters"].values():        # also through a link
        if sem.get("root_folder") and firstrun._in(p, sem["root_folder"]):
            raise BundleError("That's inside a semester's folder. Choose one outside it, so the copies aren't taken for course files.")
    if firstrun.system_folder(p):
        raise BundleError("That folder belongs to Windows or to other programs. Choose one of your own.")
    if firstrun._in(p, app_dir()):
        raise BundleError("CMS Sync keeps its own data there. Choose another folder.")
    return f


def _made() -> list[dict]:
    """The exports the app made: [{path, files: [names in it]}]. Only these can be replaced or cleared."""
    try:
        return json.loads((app_dir() / "exports.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _remember(path: Path, names: list[str] | None):
    rest = [x for x in _made() if os.path.normcase(x["path"]) != os.path.normcase(str(path))]
    if names:
        rest.append({"path": str(path), "files": names})
    tmp = app_dir() / "exports.json.tmp"
    tmp.write_text(json.dumps(rest, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(app_dir() / "exports.json")


def target(s, sy, key: str, what: str, both: bool = False) -> tuple[Path, bool]:
    """(the folder of this export, whether something with that name is there). both: keep that, and take the next free number."""
    what = R.safe_name(str(what or "").strip()) if re.search(r"\w", str(what or "")) else "Export"
    name = R.safe_name(f"{sy.course_label(key)} - {what[:40]}")[:80].strip(" .")
    i = 1
    while True:
        p = folder(s, key) / (f"{name} ({i})" if i > 1 else name)
        if len(str(p)) > 180:
            raise BundleError("That folder's path is too long for Windows. Choose a shorter one.")
        if not p.exists() or p.is_dir() and not any(p.iterdir()):
            return p, False
        if p.is_dir() and not both:
            return p, True
        i += 1


def pdf_name(text) -> str:
    """The name you typed for the one PDF, as a file name; "" for the automatic one."""
    name = re.sub(r"\.pdf$", "", str(text or "").strip(), flags=re.I)
    return R.safe_name(name)[:80].strip(" .") if re.search(r"\w", name) else ""


def _trash(path: str):
    """To the Recycle Bin or not at all."""
    from send2trash import send2trash
    send2trash(path)


def _remove(x: dict) -> bool:
    """The files of one export, to the Recycle Bin. Anything else you put in its folder stays."""
    path = Path(x["path"])
    for name in x["files"]:
        if (path / name).is_file():
            try:
                _trash(str(path / name))
            except Exception:
                pass                                # open in another program, or no Recycle Bin there: it stays
    for d in sorted({(path / name).parent for name in x["files"]} | {path}, key=lambda d: -len(d.parts)):
        try:
            d.rmdir()                               # Windows refuses when something is still in it
        except OSError:
            pass
    left = [name for name in x["files"] if (path / name).is_file()]
    _remember(path, left)
    return not left


def old() -> dict:
    n = size = 0
    for x in _made():
        sizes = [(Path(x["path"]) / name).stat().st_size for name in x["files"] if (Path(x["path"]) / name).is_file()]
        n, size = n + bool(sizes), size + sum(sizes)
    return {"exports": n, "size": size}


def clear() -> dict:
    if bundle.job["running"]:
        raise BundleError("Something is being made. Try again when it's done.")
    done = [_remove(x) for x in _made()]
    return {"cleared": sum(done), "left": len(done) - sum(done)}


# ---------------------------------------------------------------- what you chose last time

def choices(s, key: str, new: dict | None = None, reset: bool = False) -> dict:
    """The toolbox's choices for one course; new: remember these."""
    mine = dict(s["toolbox"] or {})
    if reset:
        mine.pop(key, None)
        s["toolbox"] = mine
    elif new is not None:
        keep = {k: new[k] for k in ("exam", "from", "to", "none", "kinds", "ai", "pages", "mb", "chars", "files", "per", "notes", "marked", "tools", "one") if k in new}
        if len(json.dumps(keep)) > 2000:
            raise BundleError("Those choices can't be saved.")
        if new.get("ai") == "custom":
            s["ai_custom"] = _checked({k: new.get(k, v) for k, v in CUSTOM.items()})
        mine[key] = keep
        s["toolbox"] = mine
    return mine.get(key) or {}


def prompts(s) -> list[str]:
    return PROMPTS if s["ai_prompts"] is None else s["ai_prompts"]


def clean_prompts(new) -> list[str] | None:
    """None: back to the ones that come with the app."""
    if new is None:
        return None
    if not isinstance(new, list) or not all(isinstance(x, str) for x in new):
        raise BundleError("Those prompts can't be saved.")
    return [x.strip()[:2000] for x in new if x.strip()][:40]


# ---------------------------------------------------------------- into parts

def ais(s) -> dict:
    """What each AI takes, with your own numbers from Settings."""
    return {k: {**x, **(s["ai_limits"] or {}).get(k, {})} for k, x in AIS.items()}


def _checked(x) -> dict:
    ok = isinstance(x, dict) and all(isinstance(x.get(k), (int, float)) and not isinstance(x[k], bool) and a <= x[k] <= b for k, (a, b) in RANGES.items())
    if not ok:
        raise BundleError("A PDF part can have 5 to 5000 pages and 1 to 500 MB, a text part 5,000 to 10,000,000 characters, and 1 to 300 files.")
    return {k: x[k] if k == "mb" else int(x[k]) for k in RANGES}


def custom(s) -> dict:
    """Your own limits, for a course where you didn't set any yet."""
    return {**CUSTOM, **(s["ai_custom"] or {})}


def clean_limits(new) -> dict:
    """Your numbers from Settings; None: back to the ones that come with the app."""
    if new is None:
        return {}
    if not isinstance(new, dict) or not set(new) <= set(AIS):
        raise BundleError("Those limits can't be saved.")
    new = {k: _checked(x) for k, x in new.items()}
    return {k: x for k, x in new.items() if any(x[n] != AIS[k][n] for n in RANGES)}


def limits(s, b: dict) -> dict:
    """The limits of the AI you chose: {ai, name, pages, size, chars, files}; custom: your numbers in b."""
    key = b.get("ai")
    if key not in AIS and key != "custom":
        raise BundleError("Choose which AI you'll use.")
    x = _checked({k: b.get(k, v) for k, v in CUSTOM.items()} if key == "custom" else ais(s)[key])
    return {"ai": key, "name": "Your limit" if key == "custom" else AIS[key]["name"], "pages": x["pages"], "size": int(x["mb"] * MB), "chars": x["chars"], "files": x["files"]}


def pack(units: list[dict], pages: int, size: int) -> list[list[dict]]:
    """Units {f, pages, size} into parts, in order, each with its index page(s) under the limits. A unit is never
    cut here: `cut` does that before, only for a file that's over a limit by itself."""
    parts: list[list[dict]] = []
    for u in units:
        if parts:
            more = parts[-1] + [u]
            if len(_index_sheets(_index("", "", 1, 1, more))) + sum(x["pages"] for x in more) <= pages and sum(x["size"] for x in more) <= size:
                parts[-1] = more
                continue
        parts.append([u])
    return parts


def _cut_guess(f: dict, n: int, size: float, pages: int, most: int) -> list[dict]:
    """For the estimate: how many pieces a file that's too big alone would make."""
    k = max(1, math.ceil(n / (pages - 1)), math.ceil(size / most))
    k = min(k, max(1, n))
    return [{"f": f, "pages": n // k + (i < n % k), "size": size / k, "a": 0, "of": 0} for i in range(k)]


FINE = {"copy": lambda f: True, "text": lambda f: f["path"].lower().endswith(".docx")}      # Word text can be read without Office


def _picked(listed: list[dict], ids, how: str) -> tuple[list[dict], list[tuple[dict, str]]]:
    """how: copy, pdf or text."""
    return bundle.choose(in_order(listed), ids, fine=FINE.get(how))


def estimate(listed: list[dict], ids, tools, lim: dict, per: int = 1, known: dict | None = None, marked: bool = False) -> dict:
    """What each of the chosen tools would make. PDFs can get a bit shorter: empty pages are left out.
    known: characters in the files that Search has read."""
    pages, room, chars, most = lim["pages"], _room(lim["size"]), lim["chars"], lim["files"]

    def words(f): return (known or {}).get(f["id"], _length(f) * TEXT_PAGE)
    use, left = _picked(listed, ids, "copy")
    out: dict = {"copy": None, "pdf": None, "text": None, "folder": None, "one": bundle.estimate(listed, ids, per, marked) if "one" in tools else None,
                 "all": {"files": len(use), "pages": sum(f["pages"] or 0 if f["why"] else _length(f) for f in use), "chars": sum(0 if f["why"] else words(f) for f in use)}}
    if {"zip", "folder"} & set(tools):
        out["copy"] = {"files": len(use), "size": sum(f["size"] for f in use), "left": _left(left)}
    if "folder" in tools:
        merged = merge_plan(use, lim) if lim["ai"] == "notebooklm" else []
        n = len(use) - sum(map(len, merged)) + len(merged) + 1
        out["folder"] = {"files": n, "merged": sum(map(len, merged)), "into": len(merged), "over": n > most}
    if "pdf" in tools:
        use, left = _picked(listed, ids, "pdf")
        units = []
        for f in use:
            n = _length(f)
            n = math.ceil(n / per) if n and _slides(f) else n
            units += _cut_guess(f, n, f["size"], pages, room)
        parts = pack(units, pages, room)
        total = sum(u["pages"] for u in units) + sum(len(_index_sheets(_index("", "", 1, 1, p))) for p in parts)
        out["pdf"] = {"files": len(use), "pages": total, "size": sum(f["size"] for f in use), "unknown": sum(f["pages"] is None for f in use),
                      "left": _left(left), **_fits(units, len(parts), most, lambda some: len(pack(some, pages, room)), _length)}
    if "text" in tools:
        use, left = _picked(listed, ids, "text")

        def length(f): return words(f) + 14 * _length(f) + 150      # page numbers, header, index
        def count(some): return _text_guess([length(u["f"]) for u in some], chars)
        units = [{"f": f} for f in use]
        out["text"] = {"files": len(use), "pages": sum(_length(f) for f in use), "chars": sum(length(f) for f in use), "left": _left(left),
                       **_fits(units, count(units), most, count, length)}
    return out


def merge_plan(use: list[dict], lim: dict, bad=()) -> list[list[dict]]:
    """Which files to merge so the upload folder, with its index, has no more files than the AI takes: always the
    smallest ones, never of two different weeks, and formula sheets and past exams only if nothing else is left."""
    need, groups = len(use) + 1 - lim["files"], {}
    for f in sorted(use, key=lambda f: f["size"]):
        if not f["why"] and f["id"] not in bad:
            groups.setdefault((is_reference(f), f["n"]), {"rest": [], "made": []})["rest"].append(f)

    def fits(some): return sum(_length(f) for f in some) < lim["pages"] and sum(f["size"] for f in some) <= _room(lim["size"])
    while need > 0:
        best = None
        for key, g in groups.items():
            if g["made"] and g["rest"] and fits(g["made"][-1] + g["rest"][:1]):
                take = 1
            elif len(g["rest"]) > 1 and fits(g["rest"][:2]):
                take = 2
            else:
                continue
            cost = (key[0], sum(f["size"] for f in g["rest"][:take]))
            if best is None or cost < best[0]:
                best = cost, g, take
        if not best:
            break                                   # the rest is too big, or can't be a PDF
        _, g, take = best
        if take == 2:
            g["made"].append([])
        g["made"][-1] += g["rest"][:take]
        del g["rest"][:take]
        need -= 1
    order = {f["id"]: i for i, f in enumerate(use)}
    return sorted((sorted(m, key=lambda f: order[f["id"]]) for g in groups.values() for m in g["made"]), key=lambda m: order[m[0]["id"]])


def _text_guess(sizes: list[int], most: int) -> int:
    parts = at = 0
    for n in sizes:
        if not parts or at + n > most:
            parts, at = parts + 1, 200
        while at + n > most:                        # too long for one part by itself
            parts, n = parts + 1, n - (most - at)
            at = 200
        at += n
    return parts


def _fits(units: list[dict], parts: int, most: int, count, length) -> dict:
    """The number of parts and, if that's too many, what could be left out."""
    if parts <= most:
        return {"parts": parts, "over": False, "kinds": [], "weeks": None}
    files = {u["f"]["id"]: u["f"] for u in units}.values()
    return {"parts": parts, "over": True, "kinds": _kinds(files, length), "weeks": _weeks_that_fit(units, most, count)}


def _room(size: int) -> int:
    return int(size * 0.97)         # the index page and what merging adds


def _slides(f: dict) -> bool:
    return f["kind"] == "lecture" and not f["solution"]


def _left(left: list) -> list[dict]:
    return [{"title": f["title"], "why": why} for f, why in left]


def _kinds(use, length) -> list[dict]:
    kinds: dict = {}
    for f in use:
        k = "solution" if f["solution"] else "formula" if f["formula"] else f["kind"]
        kinds[k] = kinds.get(k, 0) + length(f)
    return [{"kind": k, "n": n} for k, n in sorted(kinds.items(), key=lambda x: -x[1])]


def _weeks_that_fit(units: list[dict], most: int, count) -> dict | None:
    """The last weeks that do fit."""
    ns = sorted({u["f"]["n"] for u in units if u["f"]["n"] > 0})
    for n in ns[1:]:
        if count([u for u in units if u["f"]["n"] >= n]) <= most:
            return {"from": n, "to": ns[-1]}
    return None


def _length(f: dict) -> int:
    return GUESS if f["pages"] is None else f["pages"]


# ---------------------------------------------------------------- reading the pages

_END = re.compile(r"(thanks?( you)?( for .{0,40})?|(any )?questions)\W*(any )?(questions)?\W*", re.I)


_NUMBER = re.compile(r"(page|slide|p\.?)?\s*\d+\s*((of|/|-)\s*\d+)?", re.I)        # a page number alone


def read(pdf: bytes) -> list[dict]:
    """Each page: {text, image: nothing to read but something to see, empty}. A line that's on most pages (the
    course's name, the page number) doesn't count as text."""
    pages = []
    for page in bundle._read(pdf).pages:
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        lines = [t for x in text.splitlines() if (t := tidy(x))]
        try:
            seen = _drawn(page)
        except Exception:
            seen = True                             # can't tell: keep the page
        pages.append((lines, seen))

    often = collections.Counter(x for lines, _ in pages for x in set(lines))
    written = sum(bool(lines) for lines, _ in pages)
    head = {x for x, n in often.items() if written > 3 and n > 0.6 * written}
    out = []
    for lines, seen in pages:
        own = " ".join(x for x in lines if x not in head and not _NUMBER.fullmatch(x))
        nothing = len(re.sub(r"\W", "", own)) < 3 and "=" not in own
        out.append({"text": "\n".join(lines), "image": nothing and seen, "empty": not seen and (nothing or bool(_END.fullmatch(own)))})
    if all(p["empty"] for p in out):                # the same few words on every page: that is what the file says
        for p in out:
            p["empty"] = len(re.sub(r"\W", "", p["text"])) < 3
    return out


def _drawn(page) -> bool:
    """Is there a picture or a drawing on the page? A line and a box or two are only decoration."""
    if page.get("/Annots") and any(a.get_object().get("/Subtype") not in ("/Link", "/Popup") for a in page["/Annots"].get_object()):
        return True
    body = page.get_contents()
    data = body.get_data() if body is not None else b""
    if re.search(rb"(?<![\w/])(Do|EI|sh)\b", data):
        return True
    return len(re.findall(rb"(?<=[\d.\s])(?:l|c|v|y|re)(?=\s)", re.sub(rb"\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f\s]*>", b"", data))) > 12


# ---------------------------------------------------------------- the index

def _index(about: str, note: str, part: int, of: int, units: list[dict]) -> list[tuple]:
    """The first page of a part, as lines (size, bold, text)."""
    out = [(16, True, about), *([(11, True, f"Part {part} of {of}")] if of else [])]
    if note:
        out.append((10, False, note))
    out.append((10, False, "Files in this part: title | type | week | pages in this part"))
    return out + [(10, False, f"{i}. {_line(u)}") for i, u in enumerate(units, 1)]


def _line(u: dict) -> str:
    f = u["f"]
    cut = f" (its pages {u['a'] + 1}-{u['a'] + u['pages']} of {u['of']})" if u.get("of") else ""
    a, b = u.get("at", 1), u.get("at", 1) + u["pages"] - 1
    return f"{f['title']}{cut} | {label(f)} | {when(f)} | {f'page {a}' if a == b else f'pages {a}-{b}'}"


def _wrap(text: str, size: float, bold: bool) -> list[str]:
    room, out = bundle.RIGHT - bundle.LEFT, [""]
    for word in text.split():
        word = bundle._cut(word, size, room, bold)
        if out[-1] and bundle._wide(f"{out[-1]} {word}", size, bold) > room - (12 if len(out) > 1 else 0):
            out.append("")
        out[-1] = f"{out[-1]} {word}".strip()
    return out


def _index_sheets(lines: list[tuple]) -> list[list]:
    sheets, y = [[]], bundle.TOP
    for size, bold, text in lines:
        rows = _wrap(text, size, bold)
        if y - len(rows) * size * 1.35 - 5 < bundle.BOTTOM:
            sheets.append([])
            y = bundle.TOP
        for i, row in enumerate(rows):
            y -= size * 1.35
            sheets[-1].append((y, size, bold, row, 12 if i else 0))
        y -= 5
    return sheets


def _part_pdf(units: list[dict], about: str, note: str, part: int, of: int) -> bytes:
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject
    w = PdfWriter()
    front = len(_index_sheets(_index(about, note, part, of, units)))
    for _ in range(front):
        w.add_blank_page(bundle.W, bundle.H)
    for u in units:
        u["at"] = len(w.pages) + 1
        bundle._append(w, u["data"])
    sheets, fonts = _index_sheets(_index(about, note, part, of, units)), bundle.fonts(w)
    for n in range(front):                          # the page numbers are known now; "page 12" for "page 1" could need a line more
        s = DecodedStreamObject()
        s.set_data(b"".join(bundle._show(t, bundle.LEFT + indent, y, size, bold) for y, size, bold, t, indent in (sheets[n] if n < len(sheets) else [])))
        w.pages[n][NameObject("/Contents")] = w._add_object(s)
        w.pages[n][NameObject("/Resources")] = fonts
    w.add_outline_item("Index", 0)
    for u in units:
        w.add_outline_item(u["f"]["title"], u["at"] - 1)
    w.add_metadata({"/Title": f"{about} - part {part} of {of}" if of else about})
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


# ---------------------------------------------------------------- the text version

def docx_text(path: Path) -> str:
    """The text of a Word file, read straight from it: paragraphs, table rows, and "[picture]" where one is."""
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(path) as z:
            if z.getinfo("word/document.xml").file_size > 50 * MB:
                raise BundleError("the Word file is too big to read")
            root = ET.fromstring(z.read("word/document.xml"))
    except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError) as e:
        raise BundleError("the Word file can't be read") from e

    def inside(el) -> str:
        out = []
        for x in el:
            name = x.tag.rsplit("}", 1)[-1]
            if name == "t":
                out.append(x.text or "")
            elif name in ("tab", "br", "cr"):
                out.append("\t" if name == "tab" else "\n")
            elif name in ("drawing", "pict", "object"):
                boxed = inside(x).strip()                   # a text box, or a picture
                out.append(boxed or "[picture]")
            elif name == "tr":
                out.append(" | ".join(" ".join(inside(c).split()) for c in x.findall(w + "tc")) + "\n")
            elif name not in ("Fallback", "pPr", "rPr", "del", "instrText"):      # Fallback: the same again for old versions of Word
                out.append(inside(x) + ("\n" if name == "p" else ""))
        return "".join(out)
    lines = [" ".join(x.split()) for x in inside(root).splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _spread(text: str, room: int) -> list[str]:
    """A text longer than a part, in pieces that end at a line."""
    out = [""]
    for line in text.splitlines(keepends=True):
        while line:
            if len(out[-1]) + len(line) > room and out[-1]:
                out.append("")
            out[-1] += line[:room]
            line = line[room:]
    return [x.strip("\n") for x in out]


def _body(u: dict) -> str:
    f = u["f"]
    return f"\n--- File: {f['title']} ({when(f)}, {label(f)}) ---\n\n" + "\n\n".join(t for _, t in u["chunks"]) + "\n"


def _text_index(about: str, note: str, part: int, of: int, units: list[dict]) -> str:
    out = [f"# {about}"] + ([f"Part {part} of {of}"] if of > 1 else []) + [""] + ([note, ""] if note else [])
    out += ["Files in this part: title | type | week | pages of the file" if of > 1 else "Files: title | type | week | pages of the file", ""]
    for i, u in enumerate(units, 1):
        f, ns = u["f"], [n for n, _ in u["chunks"] if n]
        pages = "text only" if not ns else f"page {ns[0]}" if ns[0] == ns[-1] else f"pages {ns[0]}-{ns[-1]}"
        out.append(f"{i}. {f['title']} | {label(f)} | {when(f)} | {pages}" + (f" (piece {u['piece']} of {u['pieces']})" if u.get("pieces", 1) > 1 else ""))
    return "\n".join(out) + "\n"


def text_parts(units: list[dict], chars: int, about: str, note: str) -> list[str]:
    """Units {f, chunks: [(page or None, text)]} as text files of at most `chars` characters, each with its index.
    Only a file that is too long by itself is cut, between two pages if it can be."""
    def head(some): return len(_text_index(about, note, 100, 100, some))
    cut = []
    for u in units:
        if head([u]) + len(_body(u)) <= chars:
            cut.append(u)
            continue
        room = chars - head([u]) - len(_body({**u, "chunks": []})) - 40
        pieces: list[list] = [[]]
        for n, text in u["chunks"]:
            for t in _spread(text, room) if len(text) > room else [text]:
                if pieces[-1] and sum(len(x) + 2 for _, x in pieces[-1]) + len(t) > room:
                    pieces.append([])
                pieces[-1].append((n, t))
        cut += [{"f": u["f"], "chunks": c, "piece": i, "pieces": len(pieces)} for i, c in enumerate(pieces, 1)]
    parts: list[list[dict]] = []
    size = 0
    for u in cut:
        n = len(_body(u))
        if parts and head(parts[-1] + [u]) + size + n <= chars:
            parts[-1].append(u)
            size += n
        else:
            parts.append([u])
            size = n
    return [_text_index(about, note if i == 1 else "", i, len(parts), p) + "".join(_body(u) for u in p) for i, p in enumerate(parts, 1)]


# ---------------------------------------------------------------- making it

def start(s, db, sy, key: str, b: dict) -> dict:
    """b: {ids, tools, ai (custom: + pages, mb, chars, files), per, notes: files to put in with your notes, marked: only the pages you wrote on (one PDF), name: your own for the one PDF, what: the exam or weeks,
    and if that name is there already: overwrite, or both}"""
    tools = [t for t in TOOLS if t in (b.get("tools") or [])]
    if not tools:
        raise BundleError("Choose at least one thing to make.")
    lim, per = limits(s, b), b.get("per", 1)
    if per not in bundle.PER_PAGE:
        raise BundleError("Choose 1, 2, 4 or 6 slides per page.")
    listed, ids = bundle.files(s, db, key), b.get("ids") or []
    if not _picked(listed, ids, "copy")[0]:
        raise BundleError("None of these files are on your PC.")
    check_folder(s, folder(s, key))                 # a semester's folder may have been chosen around it since
    writable(folder(s, key))
    mine = pdf_name(b.get("name")) if "one" in tools else ""
    label = sy.course_label(key)
    alone = mine[len(label):].strip(" -_") if mine.lower().startswith(label.lower()) else mine      # "Course - " is put in front again
    dest, exists = target(s, sy, key, alone if mine and tools == ["one"] else b.get("what"), bool(b.get("both")))      # only that PDF: its folder is called the same
    if exists and not b.get("overwrite"):
        return {"ok": False, "exists": dest.name}
    if b.get("ask"):
        return {"ok": True}
    bundle.begin(dest.name, len(listed))
    plan = {"tools": tools, **lim, "per": per, "marked": bool(b.get("marked")), "noted": set(b.get("notes") or []), "dest": dest, "replace": exists, "pdf_name": mine}
    threading.Thread(target=_work, args=(s, db, sy, key, listed, ids, plan), daemon=True).start()
    return {"ok": True}


def _work(s, db, sy, key: str, listed: list[dict], ids, plan: dict):
    job, dest = bundle.job, plan["dest"]
    work = dest.with_name(dest.name + ".part")
    try:
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        _make(s, db, sy, key, listed, ids, plan, work)
        names = [str(p.relative_to(work)) for p in sorted(work.rglob("*")) if p.is_file()]
        if bundle._cancel.is_set():
            job["cancelled"] = True
            return
        if not names:
            raise BundleError("Nothing could be made from these files.")
        job["step"] = "Saving…"
        ours = os.path.normcase(str(dest)) in {os.path.normcase(x["path"]) for x in _made()}
        if plan["replace"] and not all(_remove(x) for x in _made() if os.path.normcase(x["path"]) == os.path.normcase(str(dest))):
            raise PermissionError
        _remember(dest, names)
        for name in names:
            to = dest / name
            to.parent.mkdir(parents=True, exist_ok=True)
            if plan["replace"] and not ours and to.is_file():       # you said Replace: only what has the same name
                try:
                    _trash(str(to))
                except Exception:
                    raise PermissionError
            while to.exists():                      # something of yours has that name
                to = to.with_name(f"{to.stem} (new){to.suffix}")
            os.replace(work / name, to)
            names[names.index(name)] = str(to.relative_to(dest))
        _remember(dest, names)
        job.update(path=str(dest), made=names)
    except BundleError as e:
        job["error"] = e.text
    except PermissionError:
        job["error"] = "A file with the same name can't be replaced: it's open in another program, or that drive has no Recycle Bin. Close it, or choose Keep both."
    except MemoryError:
        job["error"] = "That's too much at once. Choose fewer weeks or types."
    except Exception as e:
        job["error"] = f"It couldn't be made: {plain(e)}"
    finally:
        shutil.rmtree(work, ignore_errors=True)
        bundle.clear_notes()
        job["running"] = False


def _make(s, db, sy, key: str, listed: list[dict], ids, plan: dict, work: Path):
    job, tools, name = bundle.job, plan["tools"], plan["dest"].name
    course = s["courses"].get(key, {}).get("name") or sy.course_label(key)
    what = name[len(sy.course_label(key)) + 3:]
    copies, no_copy = _picked(listed, ids, "copy") if {"zip", "folder"} & set(tools) else ([], [])
    use, left = _picked(listed, ids, "text" if "text" in tools else "pdf") if {"pdf", "text"} & set(tools) else ([], [])
    if "pdf" in tools:
        left = _picked(listed, ids, "pdf")[1]
    refs = [f for f in copies or use if is_reference(f)]
    note = reference_note(refs)
    job.update(total=len(copies) + 2 * len(use), refs={"formula": any(f["formula"] for f in refs), "exams": any(not f["formula"] for f in refs)}, course=course, what=what)
    if use:
        job["skipped"] += _left(left)
        _parts(s, db, use, plan, work, name, f"{course} - {what}", note)
    elif {"pdf", "text"} & set(tools):
        job["warnings"].append("None of these files could be made into PDF parts or text.")
        job["skipped"] += _left(left)
    if "one" in tools and not bundle._cancel.is_set():
        _one(s, db, sy, key, listed, ids, plan, work, plan["pdf_name"] or name)
    if copies and not bundle._cancel.is_set():
        _copies(s, db, sy, key, copies, no_copy, plan, work, name, f"{course} - {what}", note)


def _one(s, db, sy, key: str, listed: list[dict], ids, plan: dict, work: Path, name: str):
    """Everything chosen in one PDF with a contents page and bookmarks: the exam bundle, saved with the exports."""
    job = bundle.job
    use, left = bundle.choose(listed, ids, plan["per"], plan["marked"])
    if not use:
        job["warnings"].append("None of these files can go into one PDF.")
        job["skipped"] += _left(left)
        return
    job["total"] += len(use)
    before = job["skipped"]
    data, pages = bundle._make(s, db, sy, key, use, left, {x["n"]: x["label"] for x in bundle.weeks(listed)}, name, plan["noted"], plan["per"], plan["marked"])
    job["skipped"] = before + [x for x in job["skipped"] if x not in before]
    if data is not None:
        _put(work / f"{name}.pdf", data)
        job.update(pages=pages, big=pages > bundle.MANY_PAGES or len(data) > bundle.BIG)


def reference_note(refs: list[dict]) -> str:
    what = [t for t, on in (("the formula sheet", any(f["formula"] for f in refs)), ("the past exams", any(not f["formula"] for f in refs))) if on]
    return f"Reference material, listed first: {' and '.join(what)}." if what else ""


def _parts(s, db, use: list[dict], plan: dict, work: Path, name: str, about: str, note: str):
    """The PDF parts and the text version. Each file is read once for both."""
    job, pdf, text = bundle.job, "pdf" in plan["tools"], "text" in plan["tools"]
    units: list[dict] = []
    read_: list[dict] = []                          # {f, seen: its pages} or {f, chunks}
    for f in use:
        if bundle._cancel.is_set():
            return
        job["step"] = f["title"]
        try:
            if f["why"]:
                raise BundleError(f["why"])
            data, seen, keep = _open(s, db, f, plan)
            if pdf:
                units += _units(f, data, keep, plan)
            job["pages_left_out"] += len(seen) - len(keep)
            read_.append({"f": f, "seen": seen})
        except Exception as e:
            why = e.text if isinstance(e, BundleError) else "damaged, or not a normal PDF"
            print(f"[toolbox] {f['title']}: {type(e).__name__}: {e}")
            words = ""
            if text and FINE["text"](f):
                try:
                    words = docx_text(_here(s, db, f)) or "[nothing to read in this file]"
                    read_.append({"f": f, "chunks": [(None, words)]})
                except BundleError as e2:
                    why = str(e2)
            if not words or pdf and not f["why"]:   # a Word file without Office is on the list already
                job["skipped"].append({"title": f["title"], "why": why + (" (its text is in the text version)" if _wordy(words) else "")})
        job["done"] += 1
    where = _pdfs(units, plan, work, name, about, note) if units else {}
    if text and read_ and not bundle._cancel.is_set():
        _texts(read_, where, plan, work, name, about, note)
    job["files"] = max(len({u["f"]["id"] for u in units}) if job["parts"] else 0, len(read_) if job["text_parts"] else 0)
    job["done"] += len(use)


def _open(s, db, f: dict, plan: dict) -> tuple[bytes, list[dict], list[int]]:
    """(the file as a PDF, what's on its pages, the pages that aren't empty)."""
    data, _ = bundle._content(s, db, f, plan["noted"], False)
    seen = read(data)
    keep = [n for n, p in enumerate(seen) if not p["empty"]]
    if not keep:
        raise BundleError("all its pages are empty")
    return data, seen, keep


def _here(s, db, f: dict) -> Path:
    row = db.one("SELECT local_path FROM items WHERE content_id=?", (f["id"],))
    p = bundle._here(s, row and row["local_path"])
    if p is None:
        raise BundleError("not on your PC any more")
    return p


def _too_many(what: str, n: int, plan: dict):
    who = "your limit is" if plan["ai"] == "custom" else f"{plan['name']} takes at most"
    bundle.job["warnings"].append(f"The {what} made: that's {n} files, and {who} {plan['files']}. Choose fewer weeks or types.")


def _pdfs(units: list[dict], plan: dict, work: Path, name: str, about: str, note: str) -> dict:
    """Writes the PDF parts. {(file, page of the file): (part, page in the part)}"""
    job, pages, room = bundle.job, plan["pages"], _room(plan["size"])
    while True:
        packed = pack(units, pages, room)
        if len(packed) > plan["files"]:
            _too_many("PDF parts weren't", len(packed), plan)
            return {}
        job["step"] = "Making the PDF parts…"
        done = []
        for i, part in enumerate(packed, 1):
            if bundle._cancel.is_set():
                return {}
            done.append(_part_pdf(part, about, note if i == 1 else "", i, len(packed)))
        if all(len(d) <= plan["size"] or len(p) == 1 for d, p in zip(done, packed)):
            break
        room = int(room * 0.9)                      # merging made one a bit bigger than its files
    where = {}
    for i, (part, data) in enumerate(zip(packed, done), 1):
        _put(work / "PDF parts" / f"{name} - part {i} of {len(packed)}.pdf", data)
        for u in part:
            where.update({(u["f"]["id"], n): (i, u["at"] + k) for k, group in enumerate(u["from"]) for n in group})
        if len(data) > plan["size"]:
            job["warnings"].append(f"Part {i} is {len(data) / MB:.0f} MB, over the limit: one page of “{part[0]['f']['title']}” alone is that big.")
    job["parts"] = len(packed)
    return where


def _wordy(text: str) -> bool:
    """Is there anything to read, apart from the marks for pictures?"""
    return bool(re.sub(r"\[(picture|nothing to read in this file|page \d+: image only[^\]]*)\]|\s", "", text))


def _texts(read_: list[dict], where: dict, plan: dict, work: Path, name: str, about: str, note: str):
    """Writes the text version: its own parts, by characters, with the page numbers of the files themselves."""
    job, units = bundle.job, []
    job["step"] = "Making the text version…"
    for r in read_:
        f, chunks = r["f"], r.get("chunks") or []
        for n, p in enumerate(r.get("seen", [])):
            if p["image"]:
                part, page = where.get((f["id"], n), (0, 0))
                chunks.append((n + 1, f"[page {n + 1}: image only, see " + (f"page {page} of PDF part {part}]" if part else "this page in the file]")))
            elif not p["empty"]:
                chunks.append((n + 1, f"[page {n + 1}]\n{p['text']}"))
        if not _wordy("".join(t for _, t in chunks)):
            job["notext"].append(f["title"])
        units.append({"f": f, "chunks": chunks})
    parts = text_parts(units, plan["chars"], about, note)
    if len(parts) > plan["files"]:
        return _too_many("text version wasn't", len(parts), plan)
    for i, t in enumerate(parts, 1):
        _put(work / "Text version" / (f"{name} - part {i} of {len(parts)}.md" if len(parts) > 1 else f"{name}.md"), t.encode("utf-8"))
    job.update(text_parts=len(parts), text_chars=sum(map(len, parts)))


def _put(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _units(f: dict, data: bytes, keep: list[int], plan: dict) -> list[dict]:
    """The pages to keep, as one unit; cut into several only if the file is over a limit by itself.
    from: which pages of the file are on each page."""
    from pypdf import PdfWriter
    pages, room = plan["pages"], _room(plan["size"])
    per = plan["per"] if _slides(f) else 1
    groups = [keep[i:i + per] for i in range(0, len(keep), per)]
    if per > 1:
        data, keep = bundle.several(data, per, keep), list(range(len(groups)))

    def take(a: int, b: int) -> bytes:
        w, out = PdfWriter(), io.BytesIO()
        bundle._append(w, data, keep[a:b])
        w.write(out)
        return out.getvalue()
    total, at, units = len(keep), 0, []
    whole = take(0, total)
    if total <= pages - 1 and len(whole) <= room:
        return [{"f": f, "pages": total, "size": len(whole), "data": whole, "from": groups}]
    while at < total:
        n = min(pages - 1, total - at)
        piece = take(at, at + n)
        while len(piece) > room and n > 1:
            n = max(1, min(n - 1, int(n * room / len(piece))))
            piece = take(at, at + n)
        units.append({"f": f, "pages": n, "size": len(piece), "data": piece, "from": groups[at:at + n], "a": at, "of": total})
        at += n
    return units


def _merge(s, db, use: list[dict], plan: dict) -> list[tuple[list[dict], list[dict]]]:
    """For an upload folder with too many files: [(files, their pages as units)], each to become one PDF."""
    bundle.job["step"] = "Choosing small files to merge…"
    bad, ready = set(), {}
    whole = {**plan, "per": 1}
    while True:
        groups = merge_plan(use, plan, bad)
        for f in [f for g in groups for f in g if f["id"] not in ready]:
            if bundle._cancel.is_set():
                return []
            bundle.job["step"] = f["title"]
            try:
                data, _, keep = _open(s, db, f, plan)
                ready[f["id"]] = _units(f, data, keep, whole)
            except Exception as e:                  # it stays a file of its own, and another one is merged
                print(f"[toolbox] not merged: {f['title']}: {type(e).__name__}: {e}")
                bad.add(f["id"])
        if not any(f["id"] in bad for g in groups for f in g):
            return [(g, [u for f in g for u in ready[f["id"]]]) for g in groups]


def _merged_name(group: list[dict]) -> str:
    f = group[0]
    front = "00" if is_reference(f) else f"W{f['n']:02d}" if f["n"] > 0 else "No week"
    names = [_title(x) for x in group]
    n = len(names)
    while n > 1 and len(" + ".join(names[:n])) > 90:
        n -= 1
    return f"{front} - Merged - {' + '.join(names[:n])[:90].strip()}{f' + {len(names) - n} more' if n < len(names) else ''}.pdf"


def _copies(s, db, sy, key: str, use: list[dict], left: list, plan: dict, work: Path, name: str, about: str, note: str):
    """The zip and the flat folder: the files themselves, as they are."""
    job, rows, bad = bundle.job, [], _left(left)
    names: set = set()
    in_folder = "folder" in plan["tools"]
    merged = _merge(s, db, use, plan) if in_folder and plan["ai"] == "notebooklm" else []
    into = {f["id"]: g for g, _ in merged for f in g}

    def free(call) -> str:
        n, called = 2, call("")
        while called.lower() in names:
            called, n = call(f" ({n})"), n + 1
        names.add(called.lower())
        return called
    z = zipfile.ZipFile(work / f"{name}.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=6) if "zip" in plan["tools"] else None
    try:
        for f in use:
            if bundle._cancel.is_set():
                return
            job["step"] = f"Copying {f['title']}"
            try:
                p, data, ext = _original(s, db, f, plan["noted"])
                body = p.read_bytes() if data is None else data
            except (OSError, BundleError) as e:
                bad.append({"title": f["title"], "why": e.text if isinstance(e, BundleError) else "open in another program, or gone"})
                continue
            called = free(lambda more: copy_name({**f, "title": _title(f) + more}, ext))
            inside = f"{'00 - Reference' if is_reference(f) else _plural(f)}/{called}"
            if z:
                z.writestr(zipfile.ZipInfo.from_file(p, inside) if data is None else inside, body, zipfile.ZIP_DEFLATED)
            if in_folder and f["id"] not in into:
                _put(work / "Upload folder" / called, body)
            rows.append({"f": f, "name": called, "inside": inside, "from": str(p.relative_to(Path(s["root_folder"]).resolve()))})
            job["done"] += 1
        if not rows:
            raise BundleError("None of these files could be copied.")
        if z:
            z.writestr("INDEX.md", _zip_index(s, db, key, about, note, rows, bad))
    finally:
        if z:
            z.close()
    if in_folder:
        for group, units in merged:
            if bundle._cancel.is_set():
                return
            called = free(lambda more: _merged_name(group)[:-4] + more + ".pdf")
            _put(work / "Upload folder" / called, _part_pdf(units, f"{about} - {'Reference' if is_reference(group[0]) else when(group[0])}", "", 1, 0))
            for r in rows:
                if into.get(r["f"]["id"]) is group:
                    mine = [u for u in units if u["f"]["id"] == r["f"]["id"]]
                    a, b = mine[0]["at"], mine[-1]["at"] + mine[-1]["pages"] - 1
                    r["name"] = f"{called}, {f'page {a}' if a == b else f'pages {a}-{b}'}"
        _put(work / "Upload folder" / "_index.txt", _folder_index(about, note, rows, bad).encode("utf-8-sig"))
        job["upload"] = len(rows) - len(into) + len(merged) + 1
        job["merged"] = [len(into), len(merged)]
        if job["upload"] > plan["files"]:
            job["warnings"].append(f"The upload folder has {job['upload']} files with its index, more than the {plan['files']} "
                                   + ("you set." if plan["ai"] == "custom" else f"{plan['name']} takes."))
    job["files"] = max(job["files"], len(rows))
    known = {(x["title"], x["why"]) for x in job["skipped"]}
    job["skipped"] += [x for x in bad if (x["title"], x["why"]) not in known]


def _plural(f: dict) -> str:
    return label(f) + "s" if f["solution"] or f["kind"] not in ("project", "other") else bundle.PLURAL[f["kind"]]


def _original(s, db, f: dict, noted: set) -> tuple[Path, bytes | None, str]:
    """(where it is, None or the PDF with your notes that takes its place, its ending)."""
    p = _here(s, db, f)
    if f["id"] in noted and not f["why"]:
        before = len(bundle.job["plain"])
        data, _ = bundle._content(s, db, f, noted, False)
        if len(bundle.job["plain"]) == before:
            return p, data, " (with my notes).pdf"
        bundle.job["plain"] = sorted(set(bundle.job["plain"]))
    return p, None, p.suffix


def _cell(x) -> str:
    return str(x).replace("|", "\\|")


def _zip_index(s, db, key: str, about: str, note: str, rows: list[dict], bad: list[dict]) -> str:
    out = [f"# {about}", "", f"{s.sem_name()}, exported {dt.date.today().isoformat()}. {bundle._plural(len(rows), 'file')}.", ""] + ([note, ""] if note else [])
    out += ["| File | Type | Week | Title on the CMS | Pages | Original location |", "|---|---|---|---|---|---|"]
    out += [f"| {_cell(r['inside'])} | {label(r['f'])} | {when(r['f'])} | {_cell(r['f']['title'])} | {r['f']['pages'] or ''} | {_cell(r['from'])} |" for r in rows]
    days = [d for d in deadlines.shown(db) if d["course_key"] == key and d["due"]]
    for head, kind in (("Exam dates", "exam"), ("Deadlines", "deadline")):
        if mine := [d for d in days if d["kind"] == kind]:
            out += ["", f"## {head}", ""] + [f"- {d['due'].replace('T', ' ')}: {d['title']}" for d in mine]
    if bad:
        out += ["", "## Not included", ""] + [f"- {x['title']}: {x['why']}" for x in bad]
    return "\n".join(out) + "\n"


def _folder_index(about: str, note: str, rows: list[dict], bad: list[dict]) -> str:
    out = [about, ""] + ([note, ""] if note else []) + ["File | Title | Type | Week | Original location", ""]
    out += [f"{r['name']} | {r['f']['title']} | {label(r['f'])} | {when(r['f'])} | {r['from']}" for r in rows]
    if bad:
        out += ["", "Not included:"] + [f"{x['title']}: {x['why']}" for x in bad]
    return "\r\n".join(out) + "\r\n"
