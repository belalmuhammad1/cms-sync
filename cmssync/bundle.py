# SPDX-License-Identifier: GPL-3.0-or-later
"""The exam bundle: one PDF with the files you need for an exam.

From the student's point of view: pick a course, the weeks and the kinds of files, see how many pages that makes, and
get one PDF in order (week, then type) that starts with a clickable table of contents. To keep it short: several slides
on a page, or only the pages you wrote on. Your files are only read. Word and PowerPoint files are put in as PDFs when
Office can make them; whatever can't be put in is listed at the end of the contents page.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import math
import os
import re
import shutil
import threading
import time
from pathlib import Path

from . import layout, notes, office, pairs
from . import rules as R
from .errors import Said, plain
from .store import app_dir
from .sync import BUNDLE_DIR, OLD_DIR, sha256_file

KINDS = {"lecture": "Lecture", "tutorial": "Tutorial", "sheet": "Sheet", "assignment": "Assignment", "lab": "Lab",
         "exam": "Exam", "project": "Project", "other": "Other"}       # in this order within a week
PLURAL = {k: v + "s" for k, v in KINDS.items()} | {"exam": "Quizzes and exams", "project": "Project", "other": "Other"}
NOT_HERE = "not downloaded yet"
UNMARKED = "you wrote nothing on it"
PER_PAGE = (1, 2, 4, 6)
MANY_PAGES, BIG = 500, 100 * 1024 * 1024        # above this the dialog suggests making more than one
_NEWER = re.compile(r"[\[(]\s*(updated|new|edited|final version)\s*[\])]", re.I)

job = {"running": False, "name": "", "step": "", "done": 0, "total": 0, "error": "", "path": "", "files": 0, "pages": 0,
       "big": False, "skipped": [], "plain": [], "cancelled": False}       # the AI toolbox uses it too: one at a time
_cancel = threading.Event()
_start = threading.Lock()


class BundleError(Said, ValueError):
    """The bundle can't be made; the text is shown to the student."""


# ---------------------------------------------------------------- what there is

def _here(s, path: str | None) -> Path | None:
    """The file, if it's on this laptop and inside the main folder."""
    if not path or not s["root_folder"]:
        return None
    root, p = Path(s["root_folder"]).resolve(), Path(path).resolve()
    if root not in p.parents or not p.is_file() or p.relative_to(root).parts[0] == OLD_DIR:
        return None
    return p


_counted: dict = {}         # (path, size, time) -> (pages, why it can't be used)


def _pages(pdf: Path) -> tuple[int | None, str]:
    st = pdf.stat()
    key = (str(pdf), st.st_size, st.st_mtime_ns)
    if key not in _counted:
        from pypdf import PdfReader
        try:
            r = PdfReader(pdf)
            if r.is_encrypted and not r.decrypt(""):
                _counted[key] = None, "it has a password"
            else:
                _counted[key] = (len(r.pages), "") if len(r.pages) else (None, "it has no pages")
        except Exception:
            _counted[key] = None, "damaged, or not a normal PDF"
    return _counted[key]


def _length(p: Path) -> tuple[int | None, str]:
    """(pages, ""), (None, why not), or (None, "") for an Office file that doesn't say how long it is."""
    if p.suffix.lower() == ".pdf":
        return _pages(p)
    done = office.cached_pdf(p)
    return _pages(done) if done.is_file() else (office.count(p)[0], "")


def _sha(db, p: Path) -> str:
    st = p.stat()
    r = db.one("SELECT * FROM local_files WHERE path=?", (str(p),))
    return r["sha256"] if r and r["size"] == st.st_size and abs(r["mtime"] - st.st_mtime) < 0.001 else sha256_file(p)


def _marked(db, cid: str, sha: str) -> list[int]:
    """The pages (from 0) of this version of the file that you wrote on."""
    return sorted(int(n) for n, own in notes.load(db, cid, sha).items() if own)


def _why_not(p: Path | None) -> str:
    if p is None:
        return NOT_HERE
    if p.suffix.lower() == ".pdf":
        return ""
    if not office.is_office(p):
        return f"{p.suffix[1:].upper() or 'this kind of'} files can't be put in a PDF"
    return "" if office.cached_pdf(p).is_file() or office.can_convert(p) else "needs Microsoft Office"


def _natural(text: str) -> list:
    return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.findall(r"\d+|\D+", text.lower())]


def files(s, db, key: str) -> list[dict]:
    """Every file of a course, in the order of the bundle. why: the reason it can't be in it, or ""."""
    rows = db.q("SELECT content_id, course_key, title, category, week, upload_ts, local_path, status FROM items "
                "WHERE course_key=? AND status<>'ignored'", (key,))
    weeks, out, seen = R.week_order(rows), [], set()
    for r in rows:
        p = _here(s, r["local_path"])
        if p and os.path.normcase(p) in seen:       # listed twice on the CMS, one file on your laptop
            continue
        seen.add(os.path.normcase(p) if p else r["content_id"])
        kind, title, why, pages = R.kind_of(r), " ".join((r["title"] or "").split()), _why_not(p), None
        if not why:
            pages, why = _length(p)
        sha = _sha(db, p) if p else ""
        out.append({"id": r["content_id"], "title": title, "kind": kind, "solution": R.is_solution(title), "formula": R.is_formula(title), "old": False, "n": weeks[r["content_id"]],
                    "week": " ".join((r["week"] or "").split()), "uploaded": (r["upload_ts"] or "")[:10], "why": why,
                    "size": p.stat().st_size if p else 0, "path": str(p or ""), "sha": sha, "pages": pages,
                    "marked": _marked(db, r["content_id"], sha) if sha else [], "update": r["status"] == "pending_update"})
    newest: dict = {}                               # "Sheet 5" and "Sheet 5 [Updated]" are both on the CMS: only the updated one
    for f in out:
        if _NEWER.search(f["title"]) and not f["why"]:
            k = (f["kind"], R.clean_title(f["title"]).lower())
            newest[k] = max(newest.get(k, f), f, key=lambda x: x["uploaded"])
    for f in out:
        new = newest.get((f["kind"], R.clean_title(f["title"]).lower()))
        if new and new is not f and not f["why"] and f["uploaded"] <= new["uploaded"]:
            f["old"] = True
            f["why"] = f"older version of “{new['title']}”"
    kinds = list(KINDS)
    out.sort(key=lambda f: (f["n"] <= 0, f["n"], kinds.index(f["kind"]), _natural(pairs.base(f["title"])), f["solution"], f["id"]))
    return out


def weeks(listed: list[dict]) -> list[dict]:
    """[{n, label}] in order; n -1: files the CMS shows without a week."""
    names: dict = {}
    for f in listed:
        names.setdefault(f["n"], set()).add(f["week"])
    return [{"n": n, "label": _week_label(n, names[n])} for n in sorted(names, key=lambda n: (n < 0, n))]


def _week_label(n: int, names: set) -> str:
    if n < 0:
        return "No week"
    return next(iter(names)) if len(names) == 1 and not R.week_date(next(iter(names))) else f"Week {n}"


def upto(listed: list[dict], due: str) -> int | None:
    """The last week an exam on this day covers: the last one with files put up by then. Files kept from another
    year say nothing about this one. None: can't tell."""
    day, best = dt.date.fromisoformat(due[:10]), None
    for f in listed:
        when = R.week_date(f["week"])
        if when is None:
            try:
                when = dt.date.fromisoformat(f["uploaded"])
            except ValueError:
                continue
        if f["n"] > 0 and dt.timedelta(0) <= day - when <= dt.timedelta(days=200):
            best = max(best or 0, f["n"])
    return best


# ---------------------------------------------------------------- what goes in, and how long it gets

def choose(listed: list[dict], ids, per: int = 1, marked: bool = False, fine=None) -> tuple[list[dict], list[tuple[dict, str]]]:
    """(the files that go in, each with "out": its number of pages there; the ones left out, with the reason).
    The same file twice goes in once: the one you wrote on, else the first. fine(f): it can go in although it can't be a
    PDF, for a copy or for its text."""
    wanted, keep, use, left = set(ids), {}, [], []

    def no(f): return "" if fine and f["path"] and not f["old"] and fine(f) else f["why"]
    for f in listed:
        if f["id"] in wanted and not no(f) and (f["sha"] not in keep or f["marked"] and not keep[f["sha"]]["marked"]):
            keep[f["sha"]] = f
    for f in listed:
        if f["id"] not in wanted:
            continue
        why = no(f)
        if not why and keep[f["sha"]] is not f:
            why = f"the same file as “{keep[f['sha']]['title']}”"
        if not why and marked and not f["marked"]:
            why = UNMARKED
        if why:
            left.append((f, why))
            continue
        n = len(f["marked"]) if marked else f["pages"]
        use.append({**f, "out": math.ceil(n / per) if n and f["kind"] == "lecture" and not f["solution"] else n})
    return use, left


def estimate(listed: list[dict], ids, per: int = 1, marked: bool = False) -> dict:
    """How long and big the bundle would get. unknown: Office files that don't say how long they are."""
    use, left = choose(listed, ids, per, marked)
    names = {x["n"]: x["label"] for x in weeks(listed)}

    def size(f):
        return f["size"] * min(1, len(f["marked"]) / f["pages"]) if marked and f["pages"] else f["size"]
    front = len(_sheets(_lines("", "", [(f, None, 0) for f in use], _said(left), names))) if use else 0
    out = {"files": len(use), "pages": front + sum(f["out"] or 0 for f in use), "size": round(sum(map(size, use))),
           "unknown": sum(f["out"] is None for f in use), "left": [{"title": f["title"], "why": why} for f, why in left if why != UNMARKED],
           "unmarked": sum(why == UNMARKED for _, why in left), "split": None}
    if out["pages"] > MANY_PAGES or out["size"] > BIG:
        kinds: dict = {}
        for f in use:
            k = "solution" if f["solution"] else f["kind"]
            kinds[k] = kinds.get(k, 0) + (f["out"] or 0)
        out["split"] = {"kinds": [{"kind": k, "pages": n} for k, n in kinds.items()], "weeks": _split([(f["n"], f["out"] or 0, size(f)) for f in use])}
    return out


def _split(rows: list[tuple]) -> list[dict]:
    """A few weeks per PDF, each under the limits: [{from, to, pages}]. Files without a week aren't in any."""
    sums: dict = {}
    for n, pages, size in rows:
        if n > 0:
            a, b = sums.get(n, (0, 0))
            sums[n] = a + pages, b + size
    out: list = []
    room = 0.0
    for n in sorted(sums):
        pages, size = sums[n]
        if not out or out[-1]["pages"] + pages > MANY_PAGES * 0.9 or room + size > BIG * 0.9:
            out.append({"from": n, "to": n, "pages": 0})
            room = 0
        out[-1].update(to=n, pages=out[-1]["pages"] + pages)
        room += size
    return out if len(out) > 1 else []


def _said(left: list) -> list:
    """What the contents page lists as not in the bundle: not the files you simply didn't write on."""
    return [x for x in left if x[1] != UNMARKED]


def folder(s, sy, key: str) -> Path:
    """<course folder>\\_Bundles; in a layout without course folders, _Bundles in the main folder."""
    return (sy.course_dir(key) if layout.course_first(layout.current(s)) else sy.root) / BUNDLE_DIR


def target(s, db, sy, key: str, name: str) -> tuple[Path, bool]:
    """Where the bundle goes, and whether an older one of ours is there. Another file with that name is never
    touched: the bundle gets a number."""
    name = re.sub(r"\.pdf$", "", str(name or "").strip(), flags=re.I)
    if not re.search(r"\w", name):
        raise BundleError("Give the bundle a name.")
    label = sy.course_label(key)
    name = R.safe_name(name)
    if not layout.course_first(layout.current(s)) and not name.lower().startswith(label.lower()):
        name = R.safe_name(f"{label} - {name}")
    d, i = folder(s, sy, key), 1
    while True:
        p = d / f"{name}{f' ({i})' if i > 1 else ''}.pdf"
        if len(str(p)) > layout.MAX_PATH:
            raise BundleError("That name is too long for Windows. Choose a shorter one.")
        if not p.exists():
            return p, False
        if notes.is_export(db, str(p)):
            return p, True
        i += 1


# ---------------------------------------------------------------- copies with your notes, made by the viewer

def _notes_dir() -> Path:
    return app_dir() / "bundle-notes"


def _notes_file(cid: str, sha: str) -> Path:
    return _notes_dir() / f"{hashlib.sha256(cid.encode()).hexdigest()[:16]}-{sha[:16]}.pdf"


def keep_notes(cid: str, sha: str, data: bytes):
    """One file with your notes in it, as the viewer drew them; kept until the bundle is made."""
    _notes_dir().mkdir(parents=True, exist_ok=True)
    _notes_file(cid, sha).write_bytes(data)


def clear_notes():
    shutil.rmtree(_notes_dir(), ignore_errors=True)


# ---------------------------------------------------------------- making it

def start(s, db, sy, key: str, ids: list[str], name: str, with_notes: list[str], overwrite: bool, per: int = 1,
          marked: bool = False) -> dict:
    """with_notes: the files you wrote on, to be put in with your notes."""
    listed = files(s, db, key)
    use, left = choose(listed, ids, per, marked)
    if not use:
        raise BundleError("None of these files can be put in a bundle.")
    dest, exists = target(s, db, sy, key, name)
    if exists and not overwrite:
        return {"ok": False, "exists": dest.name}
    begin(dest.stem, len(use))
    threading.Thread(target=_work, args=(s, db, sy, key, use, left, {x["n"]: x["label"] for x in weeks(listed)}, dest, set(with_notes), per, marked), daemon=True).start()
    return {"ok": True}


def begin(name: str, total: int):
    with _start:
        if job["running"]:
            raise BundleError("Something is already being made. Try again when it's done.")
        job.clear()
        job.update(running=True, name=name, step="Starting…", done=0, total=total, error="", path="", files=0, pages=0, big=False, skipped=[],
                   plain=[], cancelled=False, warnings=[], made=[], parts=0, text_parts=0, notext=[], text_chars=0, upload=0, merged=[0, 0], pages_left_out=0)
        _cancel.clear()


def cancel():
    _cancel.set()


def _work(s, db, sy, key: str, use: list[dict], left: list, names: dict, dest: Path, noted: set, per: int, marked: bool):
    try:
        data, pages = _make(s, db, sy, key, use, left, names, dest.stem, noted, per, marked)
        if data is None:
            job["cancelled"] = True
            return
        job["step"] = "Saving…"
        dest.parent.mkdir(parents=True, exist_ok=True)
        notes.publish(db, dest, data, sha256_file)
        job.update(path=str(dest), pages=pages, big=pages > MANY_PAGES or len(data) > BIG)
    except BundleError as e:
        job["error"] = e.text
    except PermissionError:
        job["error"] = "The older bundle is open in another program. Close it and try again."
    except MemoryError:
        job["error"] = "That's too much for one PDF. Choose fewer weeks or types."
    except Exception as e:
        job["error"] = f"The bundle couldn't be made: {plain(e)}"
    finally:
        clear_notes()
        job["running"] = False


def _make(s, db, sy, key: str, use: list[dict], left: list, names: dict, name: str, noted: set, per: int, marked: bool) -> tuple[bytes | None, int]:
    """(the PDF, its pages); (None, 0) if you cancelled."""
    from pypdf import PdfWriter
    w, parts, left = PdfWriter(), [], list(left)
    for f in use:
        if _cancel.is_set():
            return None, 0
        job["step"], before = f["title"], len(w.pages)
        try:
            data, only = _content(s, db, f, noted, marked)
            if per > 1 and f["kind"] == "lecture" and not f["solution"]:
                data, only = several(data, per, only), None
            _append(w, data, only)
            parts.append((f, w.pages[before].indirect_reference, before))
        except Exception as e:                      # this file only: the others go in
            while len(w.pages) > before:
                del w.pages[len(w.pages) - 1]
            left.append((f, e.text if isinstance(e, BundleError) else "damaged, or not a normal PDF"))
            print(f"[bundle] {f['title']}: {type(e).__name__}: {e}")
        job["done"] += 1
    if _cancel.is_set():
        return None, 0
    if not parts:
        raise BundleError("None of these files could be put in a bundle.")
    job.update(step="Table of contents…", files=len(parts),
               skipped=[{"title": f["title"], "why": why} for f, why in _said(left)])
    total = len(w.pages) + len(_sheets(_lines(name, "", parts, _said(left), names)))
    _contents(w, name, f"{sy.course_label(key)} · {s.sem_name()} · {_plural(len(parts), 'file')}, {_plural(total, 'page')} · "
              f"made on {dt.date.today():%d.%m.%Y}", parts, _said(left), names)
    w.add_metadata({"/Title": name})
    out = io.BytesIO()
    w.write(out)
    return (None, 0) if _cancel.is_set() else (out.getvalue(), len(w.pages))


def _plural(n: int, one: str) -> str:
    return f"{n} {one}{'' if n == 1 else 's'}"


def _content(s, db, f: dict, noted: set, marked: bool) -> tuple[bytes, list[int] | None]:
    """This file as a PDF, and the pages to take (None: all). Read now: it may have moved since the dialog opened."""
    row = db.one("SELECT local_path FROM items WHERE content_id=?", (f["id"],))
    p = _here(s, row and row["local_path"])
    if p is None:
        raise BundleError("not on your PC any more")
    pdf = p
    if office.is_office(p):
        for _ in range(60):                         # you're previewing another file right now
            if not office.busy() or office.cached_pdf(p).is_file() or _cancel.is_set():
                break
            time.sleep(0.5)
        try:
            pdf = office.convert(p)
        except RuntimeError as e:
            raise BundleError("Office couldn't convert it") from e
    data, sha = pdf.read_bytes(), sha256_file(p)
    only = _marked(db, f["id"], sha) if marked else None
    if marked and not only:
        raise BundleError(UNMARKED)
    if f["id"] in noted:
        try:
            data = notes.drawn(p.name, data, _notes_file(f["id"], sha).read_bytes())[0]
        except OSError:                             # the viewer couldn't draw them, or the file just changed
            job["plain"].append(f["title"])
    return data, only


def _read(data: bytes):
    from pypdf import PdfReader
    r = PdfReader(io.BytesIO(data))
    if r.is_encrypted and not r.decrypt(""):
        raise BundleError("it has a password")
    if not len(r.pages):
        raise BundleError("it has no pages")
    return r


def several(data: bytes, per: int, only: list[int] | None = None) -> bytes:
    """The PDF with `per` pages on each A4 page, in rows, with a thin line around each. Comments that are in the
    file stay visible; its links don't work any more."""
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject
    r, w = _read(data), PdfWriter()
    r._named_destinations = {}
    w.append(r, pages=[n for n in only if n < len(r.pages)] if only is not None else None, import_outline=False)
    if not len(w.pages):
        raise BundleError("it has no pages")
    shapes = []                                     # each page as a picture: (object, turn it upright, width, height)
    for page in list(w.pages):
        box = page.cropbox
        x0, y0, x1, y1 = float(box.left), float(box.bottom), float(box.right), float(box.top)
        turn, wide, high = page.rotation % 360, x1 - x0, y1 - y0
        up = {0: (1, 0, 0, 1, -x0, -y0), 90: (0, -1, 1, 0, -y0, x1), 180: (-1, 0, 0, -1, x1, y1), 270: (0, 1, -1, 0, y1, -x0)}[turn]
        if turn in (90, 270):
            wide, high = high, wide
        res = page.get("/Resources")
        res = DictionaryObject(res.get_object()) if res is not None else DictionaryObject()
        pictures = DictionaryObject(res["/XObject"].get_object()) if "/XObject" in res else DictionaryObject()
        body, draw, annots = page.get_contents(), [], page.get("/Annots")
        for i, a in enumerate((annots.get_object() or []) if annots is not None else []):
            a = a.get_object()
            if hasattr(a, "get") and a.get("/Subtype") not in ("/Link", "/Popup") and not int(a.get("/F", 0)) & 2:       # 2: hidden
                if got := notes.look(w, a, f"/CMSSyncMark{i}"):
                    pictures[NameObject(f"/CMSSyncMark{i}")] = got[0]
                    draw.append(got[1])
        if draw:
            res[NameObject("/XObject")] = pictures
        form = DecodedStreamObject()
        form.set_data(b"q\n" + (body.get_data() if body is not None else b"") + b"\nQ\n" + "\n".join(draw).encode())
        form = form.flate_encode()
        form.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"), NameObject("/Resources"): res,
                     NameObject("/BBox"): ArrayObject([FloatObject(v) for v in (x0, y0, x1, y1)])})
        if "/Group" in page:                        # how see-through things are mixed
            form[NameObject("/Group")] = page.raw_get("/Group")
        shapes.append((w._add_object(form), up, wide or 1, high or 1))
    count = len(w.pages)
    pw, ph, cols, rows = grid(per, *sorted(((s[2], s[3]) for s in shapes), key=lambda s: s[0] / s[1])[len(shapes) // 2])
    cw, ch = (pw - 2 * EDGE - (cols - 1) * GAP) / cols, (ph - 2 * EDGE - (rows - 1) * GAP) / rows
    for at in range(0, len(shapes), per):
        page, body, used = w.add_blank_page(pw, ph), [], DictionaryObject()
        for i, (form, up, wide, high) in enumerate(shapes[at:at + per]):
            k = min(cw / wide, ch / high)
            x = EDGE + (i % cols) * (cw + GAP) + (cw - wide * k) / 2
            y = ph - EDGE - (i // cols) * (ch + GAP) - ch + (ch - high * k) / 2
            used[NameObject(f"/P{i}")] = form
            body.append(f"q {k:.5f} 0 0 {k:.5f} {x:.3f} {y:.3f} cm {' '.join(f'{v:.3f}' for v in up)} cm /P{i} Do Q "
                        f"q 0.7 G 0.5 w {x:.3f} {y:.3f} {wide * k:.3f} {high * k:.3f} re S Q")
        stream = DecodedStreamObject()
        stream.set_data("\n".join(body).encode())
        page[NameObject("/Contents")] = w._add_object(stream)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): used})
    for _ in range(count):
        del w.pages[0]
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


EDGE, GAP = 24, 10          # around and between the slides


def grid(per: int, wide: float, high: float) -> tuple:
    """(page width, page height, columns, rows) that shows pages of this shape biggest."""
    options = [(pw, ph, c, per // c) for pw, ph in ((W, H), (H, W)) for c in range(1, per + 1) if per % c == 0]
    return max(options, key=lambda o: min((o[0] - 2 * EDGE - (o[2] - 1) * GAP) / o[2] / wide, (o[1] - 2 * EDGE - (o[3] - 1) * GAP) / o[3] / high))


def _append(w, data: bytes, only: list[int] | None = None):
    from pypdf.generic import ArrayObject, NameObject
    r = _read(data)
    # links to a place by its name ("page.2"): many files use the same names, so point them at the page itself
    try:
        named = r.named_destinations
    except Exception:
        named = {}
    for page in r.pages if named else ():
        annots = page.get("/Annots")
        for a in (annots.get_object() or []) if annots is not None else []:
            a = a.get_object()
            if not hasattr(a, "get"):
                continue
            action = a.get("/A")
            action = action.get_object() if action is not None else None
            holder, k = (a, "/Dest") if a.get("/Dest") is not None else (action, "/D")
            if not hasattr(holder, "get") or (holder is action and holder.get("/S") != "/GoTo"):
                continue
            to = holder.get(k)
            to = to.get_object() if to is not None else None
            if isinstance(to, (str, bytes)) and (d := named.get(to if isinstance(to, str) else to.decode("latin-1"))) is not None:
                holder[NameObject(k)] = ArrayObject(d.dest_array)
    r._named_destinations = {}
    w.append(r, pages=[n for n in only if n < len(r.pages)] if only is not None else None, import_outline=False)


# ---------------------------------------------------------------- the contents page

W, H, LEFT, RIGHT, TOP, BOTTOM = 595, 842, 56, 539, 780, 60
_WIDTHS = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, *[556] * 10, 278, 278, 584, 584, 584, 556, 1015,
           667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611,
           278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278,
           556, 500, 722, 500, 500, 500, 334, 260, 334, 584]        # Helvetica, from the space to "~"; every PDF program has this font


def _wide(text: str, size: float, bold: bool = False) -> float:
    return sum(_WIDTHS[ord(c) - 32] if 32 <= ord(c) < 127 else 600 for c in text) * size / 1000 * (1.08 if bold else 1)


def _cut(text: str, size: float, room: float, bold: bool = False) -> str:
    if _wide(text, size, bold) <= room:
        return text
    while text and _wide(text + "…", size, bold) > room:
        text = text[:-1]
    return text.rstrip() + "…"


def _show(text: str, x: float, y: float, size: float, bold: bool = False, grey: bool = False) -> bytes:
    raw = text.encode("cp1252", "replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
    return f"BT /{'B' if bold else 'R'} {size} Tf {'0.4 g' if grey else '0 g'} {x:.1f} {y:.1f} Td (".encode() + raw + b") Tj ET\n"


def fonts(w):
    """The two fonts _show uses, for a page's /Resources."""
    from pypdf.generic import DictionaryObject, NameObject

    def name(x): return NameObject("/" + x)
    return DictionaryObject({name("Font"): DictionaryObject({name(k): w._add_object(DictionaryObject({
        name("Type"): name("Font"), name("Subtype"): name("Type1"), name("BaseFont"): name(font), name("Encoding"): name("WinAnsiEncoding")}))
        for k, font in (("R", "Helvetica"), ("B", "Helvetica-Bold"))})})


def _lines(name: str, about: str, parts: list, left: list, names: dict) -> list[tuple]:
    out: list = [("title", name, None), ("about", about, None)]
    week = object()
    for f, ref, at in parts:
        if f["n"] != week:
            week = f["n"]
            out.append(("week", names[week], None))
        out.append(("file", f, (ref, at)))
    if left:
        out.append(("week", "Not in this bundle", None))
        out += [("left", f, why) for f, why in left]
    return out


_HIGH = {"title": 30, "about": 22, "week": 30, "file": 17, "left": 17}


def _sheets(lines: list[tuple]) -> list[list]:
    """The lines on pages, each with its height on the page."""
    sheets, y = [[]], TOP
    for line in lines:
        need = _HIGH[line[0]] + (17 if line[0] == "week" else 0)    # a week's name never stands alone at the bottom
        if y - need < BOTTOM:
            sheets.append([])
            y = TOP
        y -= _HIGH[line[0]]
        sheets[-1].append((y, line))
    return sheets


def _contents(w, name: str, about: str, parts: list, left: list, names: dict):
    """Put the table of contents in front, with links, and make the bookmarks: week, type, file."""
    from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, Fit, FloatObject, NameObject, NumberObject)
    sheets = _sheets(_lines(name, about, parts, left, names))

    def name_(x): return NameObject("/" + x)
    both = fonts(w)
    for n, sheet in enumerate(sheets):
        w.insert_blank_page(W, H, n)
        page, body, links = w.pages[n], b"", []
        for y, (what, x, more) in sheet:
            if what == "title":
                body += _show(_cut(x, 20, RIGHT - LEFT, True), LEFT, y, 20, True)
            elif what == "about":
                body += _show(_cut(x, 10, RIGHT - LEFT), LEFT, y + 4, 10, grey=True)
            elif what == "week":
                body += _show(_cut(x, 12, RIGHT - LEFT, True), LEFT, y, 12, True) + f"0.8 G 0.5 w {LEFT} {y - 4} m {RIGHT} {y - 4} l S\n".encode()
            elif what == "left":
                body += _show(_cut(x["title"], 10, 260), LEFT + 10, y, 10) + _show(_cut(more, 10, RIGHT - 340), 340, y, 10, grey=True)
            else:
                number, kind = str(more[1] + len(sheets) + 1), KINDS[x["kind"]] + (" solution" if x["solution"] else "")
                body += (_show(_cut(x["title"], 10, 330), LEFT + 10, y, 10) + _show(kind, 410, y, 9, grey=True)
                         + _show(number, RIGHT - _wide(number, 10), y, 10))
                links.append(w._add_object(DictionaryObject({
                    name_("Type"): name_("Annot"), name_("Subtype"): name_("Link"), name_("Border"): ArrayObject([NumberObject(0)] * 3),
                    name_("Rect"): ArrayObject([FloatObject(v) for v in (LEFT, y - 5, RIGHT, y + 12)]),
                    name_("Dest"): ArrayObject([more[0], name_("Fit")])})))
        stream = DecodedStreamObject()
        stream.set_data(body)
        page[name_("Contents")] = w._add_object(stream)
        page[name_("Resources")] = both
        page[name_("Annots")] = ArrayObject(links)
    w.add_outline_item("Contents", 0)
    week = kind = in_week = in_kind = None
    for f, _, at in parts:
        n = at + len(sheets)
        if f["n"] != week:
            week, kind = f["n"], None
            in_week = w.add_outline_item(names[week], n, bold=True, fit=Fit.fit(), is_open=False)
        if f["kind"] != kind:
            kind = f["kind"]
            in_kind = w.add_outline_item(PLURAL[kind], n, parent=in_week, fit=Fit.fit(), is_open=False)
        w.add_outline_item(f["title"], n, parent=in_kind, fit=Fit.fit())
