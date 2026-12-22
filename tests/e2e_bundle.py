# SPDX-License-Identifier: GPL-3.0-or-later
"""The exam bundle. Runs on its own: no CMS, a temp folder, small PDFs made here.

1. order, weeks and exams    2. what goes in: old versions, the same file twice    3. the page estimate
4. the PDF: contents, bookmarks, links    5. slides per page    6. only pages you wrote on, with your notes
7. big ones    8. where it's saved, and that it's never a course file    9. cancel, archived semester
"""
import io
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
TMP = Path(tempfile.mkdtemp())
os.environ["CMSSYNC_HOME"] = str(TMP / "appdata")

import requests  # noqa: E402
import uvicorn  # noqa: E402
from pypdf import PdfReader, PdfWriter  # noqa: E402
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject, NumberObject,  # noqa: E402
                           TextStringObject)

from cmssync import bundle, notes, office, server  # noqa: E402

ok = True


def check(label, cond):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label)


def pdf(tag, n=1, size=(400, 300), rotate=0, link=False, comment=False, password=None) -> bytes:
    """n pages that say "<tag> page 1"... link: page 1 links to "page.last" by name. comment: a note that's in the file."""
    w = PdfWriter()
    font = w._add_object(DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")}))

    def stream(text):
        s = DecodedStreamObject()
        s.set_data(text.encode())
        return s

    def annot(**kw):
        return w._add_object(DictionaryObject({NameObject("/Type"): NameObject("/Annot"), NameObject("/Rect"): ArrayObject([FloatObject(x) for x in (10, 10, 110, 40)]),
                                               **{NameObject("/" + k): v for k, v in kw.items()}}))
    for i in range(n):
        p = w.add_blank_page(*size)
        p[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F"): font})})
        p[NameObject("/Contents")] = w._add_object(stream(f"BT /F 14 Tf 20 150 Td ({tag} page {i + 1}) Tj ET"))
        if rotate:
            p.rotate(rotate)
    if link:
        w.add_named_destination("page.last", n - 1)
        w.pages[0][NameObject("/Annots")] = ArrayObject([annot(Subtype=NameObject("/Link"), A=DictionaryObject({NameObject("/S"): NameObject("/GoTo"), NameObject("/D"): TextStringObject("page.last")}))])
    if comment:
        form = stream("BT /F 10 Tf 2 5 Td (remark) Tj ET")
        form.update({NameObject("/Subtype"): NameObject("/Form"), NameObject("/BBox"): ArrayObject([NumberObject(x) for x in (0, 0, 100, 30)]), NameObject("/Resources"): w.pages[0]["/Resources"]})
        w.pages[0][NameObject("/Annots")] = ArrayObject([annot(Subtype=NameObject("/FreeText"), AP=DictionaryObject({NameObject("/N"): w._add_object(form)}))])
    if password:
        w.encrypt(password)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


s, db, sy = server.semesters.get("")
root = TMP / "Semester 6"
s["root_folder"] = str(root)
s["courses"] = {"1-70": {"code": "CSEN407", "folder": "CO", "folder_mode": "manual"}, "2-70": {"code": "ASTR503", "folder": "Telescopes", "folder_mode": "manual"}}
paths = {}


def add(cid, title, week, data, up="2026-10-01", course="1-70", ext=".pdf", status="have", folder=None):
    p = None
    if data is not None:
        p = root / (folder or ("CO" if course == "1-70" else "Telescopes")) / f"{cid}{ext}"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        paths[cid] = p
    db.x("INSERT INTO items (content_id,course_key,title,category,week,ext,status,local_path,upload_ts) VALUES (?,?,?,'',?,?,?,?,?)",
         (cid, course, title, week, ext, status, str(p) if p else None, up))


office.can_convert = lambda p: False                # as on a PC without Office
add("l10", "Lecture 10", "Week 3: Pumps", pdf("L10", 7), "2026-10-10")
add("l2", "Lecture 2", "Week 1", pdf("L2", 4, link=True), "2026-09-13")
add("s1x", "Sheet 1 Solution", "Week 1", pdf("S1X", 2, link=True), "2026-09-20")
add("s1", "Sheet 1", "Week 1", pdf("S1", 1), "2026-09-14")
add("t1", "Tutorial 1", "Week 3: Pumps", pdf("T1", 2), "2024-10-10")
add("q", "Quiz 1", "Week 5", pdf("Q", 1), "2026-11-02")
add("form", "Course Info", "", pdf("INFO", 1))
add("same", "Lecture 2 again", "Week 5", paths["l2"].read_bytes(), "2026-11-02")
add("s4", "Sheet 4", "Week 5", pdf("S4 old", 1), "2026-10-20")
add("s4n", "Sheet 4 [Updated]", "Week 5", pdf("S4 new", 1), "2026-10-28")
add("old", "Sheet 9", "Week 5", pdf("OLD", 1), "2026-10-20", folder="_Old versions/CO")
add("pw", "Sheet 6", "Week 5", pdf("PW", 1, password="x"), "2026-10-28")
add("own", "Sheet 7", "Week 5", None, "2026-10-28", status="pending_new")
add("bad", "Sheet 8", "Week 5", b"%PDF-1.4 broken", "2026-10-28")
add("ppt", "Lecture 11", "Week 5", b"not really", "2026-10-28", ext=".pptx")
add("ign", "Lecture 12", "Week 5", pdf("IGN", 1), status="ignored")

print("1) order, weeks and exams")
listed = bundle.files(s, db, "1-70")
order = [f["id"] for f in listed]
check("week, then type, a solution right after its sheet, Lecture 2 before 10, no week last", order[:5] == ["l2", "s1", "s1x", "l10", "t1"] and order[-1] == "form")
check("ignored files aren't offered", "ign" not in order)
check("the weeks", bundle.weeks(listed) == [{"n": 1, "label": "Week 1"}, {"n": 3, "label": "Week 3: Pumps"}, {"n": 5, "label": "Week 5"}, {"n": -1, "label": "No week"}])
check("an exam covers the weeks put up by then; files from another year don't count", [bundle.upto(listed, d) for d in ("2026-10-05", "2026-10-12T10:00", "2026-12-20", "2026-09-01")] == [1, 3, 5, None])
for n, (cid, w) in enumerate((("d1", "Week: 2026-09-12"), ("d3", "Week: 2026-09-26"), ("d2", "Week: 2026-09-19"))):
    add(cid, f"Lecture {n + 1}", w, pdf(cid, 1), course="2-70")
dated = bundle.files(s, db, "2-70")
check("weeks named by their date are counted from the first", [(f["id"], f["n"]) for f in dated] == [("d1", 1), ("d2", 2), ("d3", 3)] and bundle.weeks(dated)[2]["label"] == "Week 3" and bundle.upto(dated, "2026-09-21") == 2)

print("2) what goes in")
why = {f["id"]: f["why"] for f in listed}
check("nothing from _Old versions", why["old"] == bundle.NOT_HERE)
check("of a sheet and its [Updated] one only the newer", why["s4"] == "older version of “Sheet 4 [Updated]”" and not why["s4n"])
check("password, damaged, not downloaded, no Office: each with its reason", (why["pw"], why["bad"], why["own"], why["ppt"]) == ("it has a password", "damaged, or not a normal PDF", bundle.NOT_HERE, "needs Microsoft Office"))
use, left = bundle.choose(listed, order)
check("the same file twice goes in once", "l2" in [f["id"] for f in use] and ("same", "the same file as “Lecture 2”") in [(f["id"], w) for f, w in left])
check("but the second one does when you leave out the first", "same" in [f["id"] for f in bundle.choose(listed, [i for i in order if i != "l2"])[0]])
check("single files you untick stay out", {f["id"] for f in bundle.choose(listed, ["s1", "q"])[0]} == {"s1", "q"})

print("3) the page estimate")
srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, log_level="error"))
threading.Thread(target=srv.run, daemon=True).start()
while not srv.started:
    time.sleep(0.05)
URL = f"http://127.0.0.1:{srv.servers[0].sockets[0].getsockname()[1]}/api/"
HEAD = {"X-Token": server.TOKEN}


def post(path="bundle", sem="", **b):
    r = requests.post(URL + path, json=b, headers={**HEAD, "X-Semester": sem}, timeout=60)
    return r.status_code, r.json()


def make(ids, name, sem="", **b):
    code, r = post(course=b.pop("course", "1-70"), ids=ids, name=name, sem=sem, **b)
    if code != 200 or not r.get("ok"):
        return r
    while (j := requests.get(URL + "bundle", headers=HEAD, timeout=60).json())["running"]:
        time.sleep(0.05)
    return j


def words(path):
    return [" ".join(p.extract_text().split()) for p in PdfReader(path).pages]


def size(ids, **b):
    return post(course="1-70", ids=ids, ask="size", **b)[1]


good = ["l2", "s1", "s1x", "l10", "t1", "q", "form"]
e = size(good)
check("4+1+2+7+2+1+1 pages and the contents page", (e["pages"], e["files"], e["unknown"], e["split"]) == (19, 7, 0, None))
check("the size is that of the files", e["size"] == sum(paths[i].stat().st_size for i in good))
check("slides per page count for lectures only: 1+1+2+2+2+1+1 and the contents", size(good, per=4)["pages"] == 11 and size(good, per=6)["pages"] == 11 and size(good, per=2)["pages"] == 14)
check("left out files are said", {x["title"] for x in size(order)["left"]} >= {"Sheet 4", "Lecture 2 again", "Sheet 6"} and size([])["files"] == 0)
check("not another number of slides", post(course="1-70", ids=good, per=3, ask="size")[0] == 400)
for per in (1, 2, 4, 6):
    j = make(good, f"Estimate {per}", per=per)
    check(f"{per} per page: the bundle has exactly the pages it said", j["pages"] == size(good, per=per)["pages"] == len(PdfReader(j["path"]).pages))

print("4) the PDF")
j = make(order, "CO - Midterm")
r = PdfReader(j["path"])
ids = [p.indirect_reference.idnum for p in r.pages]
text = words(j["path"])
check("in _Bundles in the course folder", Path(j["path"]) == root / "CO" / "_Bundles" / "CO - Midterm.pdf")
check("the pages in order", [t for t in text[1:5]] == [f"L2 page {n}" for n in (1, 2, 3, 4)] and text[5] == "S1 page 1" and text[6] == "S1X page 1" and "S4 new page 1" in text and "S4 old page 1" not in text and text.count("L2 page 1") == 1)
check("the contents say what's in and what's not", all(x in text[0] for x in ("CO - Midterm", "20 pages", "Week 3: Pumps", "Sheet 1 Solution", "Not in this bundle", "it has a password", "needs Microsoft Office")))
links = [ids.index(a.get_object()["/Dest"][0].idnum) for a in r.pages[0]["/Annots"]]
first = [text.index(t) for t in ("L2 page 1", "S1 page 1", "S1X page 1", "L10 page 1", "T1 page 1")]
check("a click on a line opens that file", links[:5] == first and len(links) == j["files"])
lines = r.pages[0].extract_text()
check("with its page number", all(re.search(rf"^{t} \w+(?: solution)? {p + 1}$", lines, re.M) for t, p in zip(("Lecture 2", "Sheet 1", "Sheet 1 Solution", "Lecture 10", "Tutorial 1"), first)))


def tree(items):
    out = []
    for x in items:
        if isinstance(x, list):
            out[-1] += (tree(x),)
        else:
            out.append((x.title, r.get_destination_page_number(x)))
    return out


t = tree(r.outline)
check("bookmarks: week, type, file", t[0] == ("Contents", 0) and t[1] == ("Week 1", 1, [("Lectures", 1, [("Lecture 2", 1)]), ("Sheets", 5, [("Sheet 1", 5), ("Sheet 1 Solution", 6)])]) and t[2][0] == "Week 3: Pumps" and t[-1][0] == "No week")
inner = {n: ids.index((a.get_object().get("/Dest") or a.get_object()["/A"]["/D"])[0].idnum) for n, p in enumerate(r.pages) if n for a in p.get("/Annots", [])}
check("a file's own links stay inside it, also when two files use the same names", inner == {1: 4, 6: 7})

print("5) slides per page")
wide = make(["l10"], "wide", per=6)
r = PdfReader(wide["path"])
check("7 slides, 6 on a page: two pages, all slides, in order", words(wide["path"])[1:] == [" ".join(f"L10 page {n}" for n in range(1, 7)), "L10 page 7"])


def places(path, page, tag):
    """Where the text of each slide starts on the page."""
    out = []

    def see(text, cm, tm, *_):
        if tag in text:
            out.append((round(tm[4] * cm[0] + tm[5] * cm[2] + cm[4]), round(tm[4] * cm[1] + tm[5] * cm[3] + cm[5])))
    PdfReader(path).pages[page].extract_text(visitor_text=see)
    return out


page = r.pages[1]
check("wide slides: a portrait A4 page, 2 columns, 3 rows", (round(page.mediabox.width), round(page.mediabox.height)) == (595, 842) and bundle.grid(6, 400, 300)[2:] == (2, 3))
check("2 wide ones above each other; tall pages side by side on a landscape page", bundle.grid(2, 400, 300) == (595, 842, 1, 2) and bundle.grid(2, 595, 842) == (842, 595, 2, 1) and bundle.grid(4, 595, 842) == (595, 842, 2, 2))
boxes = [tuple(map(float, m)) for m in re.findall(r"([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+) re S", page.get_contents().get_data().decode())]
check("6 frames inside the page that don't overlap, same shape as the slides", len(boxes) == 6 and all(x >= 20 and y >= 20 and x + w <= 575 and y + h <= 822 and abs(w / h - 4 / 3) < 0.01 for x, y, w, h in boxes)
      and all(a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1] for n, a in enumerate(boxes) for b in boxes[:n]))
check("read left to right, top to bottom", boxes[0][0] < boxes[1][0] and boxes[0][1] == boxes[1][1] > boxes[2][1] > boxes[4][1])
turned = PdfReader(io.BytesIO(bundle.several(pdf("R", 2, (300, 400), rotate=90), 2))).pages
b = [tuple(map(float, m)) for m in re.findall(r"([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+) re S", turned[0].get_contents().get_data().decode())]
check("a turned page is put in upright", len(turned) == 1 and len(b) == 2 and all(abs(w / h - 4 / 3) < 0.01 for _, _, w, h in b))
check("a comment in the lecturer's file stays visible", "remark" in PdfReader(io.BytesIO(bundle.several(pdf("C", 2, comment=True), 2))).pages[0].extract_text())
check("sheets keep their full pages", words(make(["l10", "s1x"], "mixed", per=4)["path"])[1:3] == ["S1X page 1", "S1X page 2"])

print("6) only pages you wrote on, with your notes")
before = {k: p.read_bytes() for k, p in paths.items()}
sha = {k: server.sha256_file(p) for k, p in paths.items()}
notes.save(db, "l10", sha["l10"], {"1": [{"x": 1}], "4": [{"x": 1}], "5": []})
notes.save(db, "s1", "0" * 64, {"0": [{"x": 1}]})              # on an older version of the file
notes.save(db, "same", sha["same"], {"2": [{"x": 1}]})
e = size(good, marked=True)
check("the estimate: 2 pages of Lecture 10 and the contents", (e["pages"], e["files"], e["unmarked"]) == (3, 1, 6) and e["size"] == round(paths["l10"].stat().st_size * 2 / 7))
j = make(good, "Mine", marked=True)
check("only those pages, and the files without notes aren't listed as missing", words(j["path"])[1:] == ["L10 page 2", "L10 page 5"] and "Not in this" not in words(j["path"])[0] and j["skipped"] == [])
check("two slides a page: just those two together", words(make(good, "Mine 2", marked=True, per=2)["path"])[1:] == ["L10 page 2 L10 page 5"])
check("of the same file twice, the one you wrote on", [f["id"] for f in bundle.choose(bundle.files(s, db, "1-70"), order)[0] if f["sha"] == sha["l2"]] == ["same"])


def draw(cid, data, version=None):
    return requests.post(URL + f"bundle/notes/{cid}?sha={version or sha[cid]}", data=data, headers=HEAD, timeout=30).status_code


w = PdfWriter(clone_from=PdfReader(paths["l10"]))
note = PdfReader(io.BytesIO(pdf("N", 1, comment=True)))
w.pages[1][NameObject("/Annots")] = ArrayObject([note.pages[0]["/Annots"][0].clone(w)])
buf = io.BytesIO()
w.write(buf)
check("notes for another version of the file aren't taken", draw("l10", buf.getvalue(), "1" * 64) == 409 and draw("l10", b"no") == 400)
check("ask for the name, then send the notes", post(course="1-70", ids=["l10"], name="Notes", ask="name")[1] == {"ok": True} and draw("l10", buf.getvalue()) == 200)
j = make(["l10"], "Notes", notes=["l10"])
check("your notes are in the pages", "remark" in words(j["path"])[2] and j["plain"] == [] and not PdfReader(j["path"]).pages[2].get("/Annots"))
j = make(["l10"], "Notes 2", notes=["l10"])
check("if they can't be put in, the file is there without them and it says so", j["plain"] == ["Lecture 10"] and "remark" not in words(j["path"])[2])
check("off: no notes", "remark" not in " ".join(words(make(["l10"], "Plain")["path"])))
check("your files are never changed", all(p.read_bytes() == before[k] for k, p in paths.items()))

print("7) big ones")
many, bundle.MANY_PAGES = bundle.MANY_PAGES, 10
e = size(good)
check("over the limit: suggests one per type or a few weeks each", {x["kind"]: x["pages"] for x in e["split"]["kinds"]} == {"lecture": 11, "sheet": 1, "solution": 2, "tutorial": 2, "exam": 1, "other": 1}
      and e["split"]["weeks"] == [{"from": 1, "to": 1, "pages": 7}, {"from": 3, "to": 3, "pages": 9}, {"from": 5, "to": 5, "pages": 1}])
check("and says it again when it's made", make(good, "Big")["big"] is True)
bundle.MANY_PAGES, big, bundle.BIG = many, bundle.BIG, 1000
check("also by size", size(good)["split"] is not None)
bundle.BIG = big
check("the real limits: 500 pages, 100 MB", (many, big) == (500, 104857600) and size(good)["split"] is None)

print("8) where it's saved")
first = root / "CO" / "_Bundles" / "CO - Midterm.pdf"
stamp = first.read_bytes()
check("asks before it replaces an older bundle", make(["s1"], "CO - Midterm") == {"ok": False, "exists": "CO - Midterm.pdf"} and first.read_bytes() == stamp)
check("then does", make(["s1"], "CO - Midterm", overwrite=True)["path"] == str(first) and first.read_bytes() != stamp)
(first.parent / "Mine own.pdf").write_bytes(b"my own")
j = make(["s1"], "Mine own", overwrite=True)
check("a file of yours with that name is never replaced", Path(j["path"]).name == "Mine own (2).pdf" and (first.parent / "Mine own.pdf").read_bytes() == b"my own")
check("no name, no bundle; a strange name is made usable", post(course="1-70", ids=["s1"], name=" . ")[0] == 400 and Path(make(["s1"], "..\\..\\a:b?.pdf")["path"]).parent == first.parent)
sy.rescan()
shutil.copy(first, root / "CO" / "moved.pdf")
sy.rescan()
known = {Path(x["path"]).name for x in db.q("SELECT path FROM local_files")}
check("a bundle is never taken for a course file, also when you move it", "l2.pdf" in known and not known & {"CO - Midterm.pdf", "moved.pdf", "Mine own.pdf"})
with open(first, "rb"):
    j = make(["s1"], "CO - Midterm", overwrite=True)
check("open in another program: says so, nothing is left behind", (os.name != "nt" or "open in another program" in j["error"]) and not list(first.parent.glob("*.part")))
s["layout"] = {"preset": "type_course"}
check("without course folders: in the main folder, with the course in the name", Path(make(["s1"], "Midterm")["path"]) == root / "_Bundles" / "CO - Midterm.pdf")
s["layout"] = {}

print("9) cancel, archived semester")
real = bundle._append


def slow(*a):
    time.sleep(0.4)
    real(*a)


bundle._append = slow
check("starts", post(course="1-70", ids=good, name="Stop")[1] == {"ok": True})
check("one at a time, and no restore meanwhile", post(course="1-70", ids=good, name="Two")[0] == 400 and post("backup/restore")[0] == 409)
post("bundle/cancel")
while bundle.job["running"]:
    time.sleep(0.05)
check("cancelled: nothing saved", bundle.job["cancelled"] and not bundle.job["path"] and not list(first.parent.glob("Stop*")))
bundle._append = real


def half(w, data, only=None):
    real(w, data, only)
    if len(PdfReader(io.BytesIO(data)).pages) == 7:
        raise ValueError("broken half way")


bundle._append = half
j = make(good, "Half")
bundle._append = real
check("a file that breaks half way leaves no pages behind", j["pages"] == 12 and [x["title"] for x in j["skipped"]] == ["Lecture 10"] and not any("L10" in t for t in words(j["path"])[1:]))
s.sem()["archived"] = True
check("also in an archived semester", make(["s1"], "Later", sem=server.semesters.active)["path"])
s.sem()["archived"] = False
check("an unknown course", post(course="9-70", ids=["s1"], name="x")[0] == 404)
root.rename(TMP / "elsewhere")
sy._gone = None
check("the folder isn't there: says so, makes nothing", post(course="1-70", ids=["s1"], name="x")[0] == 409 and not root.exists())

print("\nALL GOOD" if ok else "\nSOMETHING FAILED")
sys.stdout.flush()
os._exit(0 if ok else 1)
