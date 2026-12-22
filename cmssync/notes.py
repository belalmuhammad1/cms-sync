# SPDX-License-Identifier: GPL-3.0-or-later
"""Your highlights, text notes and drawings on PDFs.

From the student's point of view: you write on a PDF in the app and it's saved as you go, but the PDF
itself never changes (that would look like a different file to the app). Your notes are kept in the
app's database, for exactly the version of the file you wrote them on. "Export annotated copy" makes a
new PDF next to the original with your notes printed into it.
"""
from __future__ import annotations

import io
import json
import os
import time
from pathlib import Path

SUFFIX = " (annotated)"


def load(db, cid: str, sha: str) -> dict:
    """{"0": [notes of page 1], ...}"""
    r = db.one("SELECT data FROM annotations WHERE content_id=? AND sha256=?", (cid, sha))
    return json.loads(r["data"]) if r else {}


def _store(db, cid: str, sha: str, pages: dict):
    pages = {k: v for k, v in pages.items() if v}
    if not pages:
        db.x("DELETE FROM annotations WHERE content_id=? AND sha256=?", (cid, sha))
        return
    db.x("""INSERT INTO annotations (content_id,sha256,data,count,updated) VALUES (?,?,?,?,?)
            ON CONFLICT(content_id,sha256) DO UPDATE SET data=excluded.data, count=excluded.count, updated=excluded.updated""",
         (cid, sha, json.dumps(pages, separators=(",", ":")), sum(map(len, pages.values())), time.time()))


def save(db, cid: str, sha: str, pages: dict):
    """Replace the notes of the pages given; the other pages keep theirs."""
    with db._lock:
        _store(db, cid, sha, {**load(db, cid, sha), **pages})


def older(db, cid: str, sha: str) -> dict | None:
    """Notes made on another version of this file that you haven't decided about yet."""
    return db.one("SELECT sha256, count, updated FROM annotations WHERE content_id=? AND sha256<>? AND carried=0 "
                  "ORDER BY updated DESC", (cid, sha))


def carry(db, cid: str, old: str, new: str, n_pages: int) -> dict:
    """"Keep notes on the new version": copy them page by page. The old version keeps its own."""
    with db._lock:
        pages, src, kept, lost = load(db, cid, new), load(db, cid, old), 0, 0
        for k, notes in src.items():
            if int(k) < n_pages:
                pages[k] = pages.get(k, []) + notes
                kept += len(notes)
            else:
                lost += len(notes)
        _store(db, cid, new, pages)
        settle(db, cid, old)
    return {"kept": kept, "lost": lost}


def settle(db, cid: str, old: str):
    db.x("UPDATE annotations SET carried=1 WHERE content_id=? AND sha256=?", (cid, old))


# ---------------------------------------------------------------- the exported copy

def is_export(db, path: str) -> bool:
    return db.one("SELECT 1 FROM exports WHERE path=?", (os.path.normcase(path),)) is not None


def export_path(db, original: Path) -> tuple[Path, bool]:
    """Where the copy goes, and whether an older export of ours is there. A file with that name that
    isn't ours (a CMS file, or your own) is never touched: the copy gets a number."""
    i = 1
    while True:
        p = original.with_name(f"{original.stem}{SUFFIX}{f' ({i})' if i > 1 else ''}.pdf")
        if not p.exists():
            return p, False
        owner = db.one("SELECT 1 FROM items WHERE local_path=?", (str(p),))
        if is_export(db, str(p)) and not owner:
            return p, True
        i += 1


def look(w, note, name: str) -> tuple | None:
    """How a PDF comment is drawn: (the picture, the command that puts it on the page as `name`)."""
    from pypdf.generic import NameObject, RectangleObject, StreamObject
    form = note["/AP"].get_object().get("/N") if note.get("/AP") else None
    if form is not None and not isinstance(form.get_object(), StreamObject):        # a tick box: how it is now
        form = form.get_object().get(note.get("/AS", "/Off"))
    if form is None or not isinstance(form.get_object(), StreamObject):
        return None
    f = form.get_object()
    bbox, m = [float(x) for x in f["/BBox"]], [float(x) for x in f.get("/Matrix", (1, 0, 0, 1, 0, 0))]
    xs = [m[0] * x + m[2] * y + m[4] for x in bbox[::2] for y in bbox[1::2]]
    ys = [m[1] * x + m[3] * y + m[5] for x in bbox[::2] for y in bbox[1::2]]
    r = RectangleObject([float(x) for x in note["/Rect"]])
    width, height = max(xs) - min(xs), max(ys) - min(ys)
    if not width or not height:
        return None
    sx, sy = float(r.width) / width, float(r.height) / height
    f[NameObject("/Type")], f[NameObject("/Subtype")] = NameObject("/XObject"), NameObject("/Form")
    return (form if hasattr(form, "idnum") else getattr(f, "indirect_reference", None) or w._add_object(f),
            f"q {sx:.5f} 0 0 {sy:.5f} {float(r.left) - min(xs) * sx:.4f} {float(r.bottom) - min(ys) * sy:.4f} cm {name} Do Q")


def flatten(original: bytes, annotated: bytes) -> bytes:
    """pdf.js adds the notes as PDF comments; draw those into the page so every program shows and prints
    them the same. Links and comments that were already in the file stay as they are."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject

    def refs(page):
        a = page.get("/Annots")
        a = a.get_object() if a is not None else None
        return [getattr(x, "indirect_reference", None) or x for x in (a or [])]

    old, new = PdfReader(io.BytesIO(original)), PdfReader(io.BytesIO(annotated))
    if len(old.pages) != len(new.pages):
        raise ValueError("page count changed")
    before = [{(r.idnum, r.generation) for r in refs(p) if hasattr(r, "idnum")} for p in old.pages]
    ours = [[n for n, r in enumerate(refs(p)) if not hasattr(r, "idnum") or (r.idnum, r.generation) not in had]
            for p, had in zip(new.pages, before)]
    w = PdfWriter(clone_from=new)
    for page, mine in zip(w.pages, ours):
        if not mine:
            continue
        annots, draw, forms = page["/Annots"].get_object(), [], {}
        for n in mine:
            name = f"/CMSSyncNote{len(forms)}"
            if got := look(w, annots[n].get_object(), name):
                forms[name] = got[0]
                draw.append(got[1])
        res = page.get("/Resources")            # may be shared by all pages: give this one its own
        res = DictionaryObject(res.get_object()) if res is not None else DictionaryObject()
        xo = DictionaryObject(res["/XObject"].get_object()) if "/XObject" in res else DictionaryObject()
        for name, ref in forms.items():
            xo[NameObject(name)] = getattr(ref, "indirect_reference", None) or ref
        res[NameObject("/XObject")] = xo
        page[NameObject("/Resources")] = res

        def stream(text):
            s = DecodedStreamObject()
            s.set_data(text.encode("ascii"))
            return w._add_object(s)
        old_content = page.get("/Contents")
        body = [] if old_content is None else page.raw_get("/Contents")
        if old_content is not None:
            got = old_content.get_object()
            body = list(got) if isinstance(got, ArrayObject) else [body]
        page[NameObject("/Contents")] = ArrayObject([stream("q\n"), *body, stream("\nQ\n" + "\n".join(draw) + "\n")])
        keep = ArrayObject([a for n, a in enumerate(annots) if n not in mine])
        if keep:
            page[NameObject("/Annots")] = keep
        else:
            del page["/Annots"]
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def export(db, original: Path, target: Path, source_pdf: bytes, annotated: bytes, sha256) -> bool:
    """Write the copy. Returns False if the notes had to stay normal PDF comments (a PDF pypdf can't rebuild)."""
    data, flat = drawn(original.name, source_pdf, annotated)
    publish(db, target, data, sha256)
    return flat


def drawn(name: str, source_pdf: bytes, annotated: bytes) -> tuple[bytes, bool]:
    """The PDF with your notes, and whether they're part of its pages now."""
    try:
        return flatten(source_pdf, annotated), True
    except Exception as e:
        print(f"[notes] {name}: not flattened ({type(e).__name__}: {e})")
        return annotated, False


def publish(db, target: Path, data: bytes, sha256):
    """Write a PDF the app made into your folder, known as ours: it's never taken for a course file."""
    tmp = target.with_name(target.name + ".part")          # .part: never fingerprinted
    try:
        tmp.write_bytes(data)
        # known as an export before it appears, so a check running now can't take it for a course file
        db.x("INSERT OR REPLACE INTO exports (path,sha256,made) VALUES (?,?,?)",
             (os.path.normcase(str(target)), sha256(tmp), time.time()))
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
