# SPDX-License-Identifier: GPL-3.0-or-later
"""The AI toolbox. Runs on its own: no CMS, a temp folder, small PDFs made here; Office is played by a stand-in.

1. reading pages    2. the estimates    3. PDF parts    4. files over a limit, more than 10 parts    5. text version
6. zip and upload folder    7. your notes    8. remembered choices, prompts, the exports folder    9. which AI: limits, most files, merging for NotebookLM    10. replace, clear, cancel
"""
import io
import os
import re
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
TMP = Path(tempfile.mkdtemp())
os.environ["CMSSYNC_HOME"] = str(TMP / "appdata")

import requests  # noqa: E402
import uvicorn  # noqa: E402
from pypdf import PdfReader, PdfWriter  # noqa: E402
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject  # noqa: E402

from cmssync import bundle, notes, office, server, toolbox  # noqa: E402

ok = True


def check(label, cond):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label)


def pdf(*pages) -> bytes:
    """A page per item: its text (lines split by |), "" for an empty page, IMAGE or IMAGE:<bytes> for a picture only."""
    w = PdfWriter()
    font = w._add_object(DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")}))
    for text in pages:
        p, body = w.add_blank_page(400, 300), DecodedStreamObject()
        res = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F"): font})})
        if text.startswith("IMAGE"):
            img = DecodedStreamObject()
            n = int(text[6:] or 3)
            img.set_data(os.urandom(n))             # can't be made smaller, like a photo
            img.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Image"), NameObject("/Width"): NumberObject(n // 3), NameObject("/Height"): NumberObject(1),
                        NameObject("/ColorSpace"): NameObject("/DeviceRGB"), NameObject("/BitsPerComponent"): NumberObject(8)})
            res[NameObject("/XObject")] = DictionaryObject({NameObject("/I"): w._add_object(img)})
            body.set_data(b"q 300 0 0 200 50 50 cm /I Do Q")
        elif text:
            body.set_data(b"BT /F 12 Tf 20 200 Td " + b" ".join(f"({x}) Tj 0 -16 Td".encode("cp1252") for x in text.split("|")) + b" ET")
        p[NameObject("/Resources")], p[NameObject("/Contents")] = res, w._add_object(body)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def many(tag, n):
    return pdf(*[f"{tag} text number {i}" for i in range(1, n + 1)])


# Office: what it would make of each file
as_pdf = {}
office.can_convert = lambda p: office.is_office(p)


def convert(p):
    out = office.cached_pdf(p)
    if p.name not in as_pdf:
        raise RuntimeError("Office couldn't convert this file.")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(as_pdf[p.name])
    return out


office.convert = convert
s, db, sy = server.semesters.get("")
root, exports = TMP / "Semester 6", TMP / "Exports"
s["root_folder"] = str(root)
s["exports_folder"] = str(exports)
s["courses"] = {"1-70": {"code": "CSEN407", "name": "Compiler Optimization", "folder": "CO", "folder_mode": "manual"}, "2-70": {"code": "ASTR503", "folder": "Telescopes", "folder_mode": "manual"}}
paths = {}


def add(cid, title, week, data, up="2026-10-01", ext=".pdf", course="1-70", folder="CO"):
    p = None
    if data is not None:
        p = paths[cid] = root / folder / f"{cid}{ext}"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    db.x("INSERT INTO items (content_id,course_key,title,category,week,ext,status,local_path,upload_ts) VALUES (?,?,?,'',?,?,?,?,?)",
         (cid, course, title, week, ext, "have" if p else "pending_new", str(p) if p else None, up))


add("l1", "Lecture 1", "Week 1", many("L1", 6))
add("s1", "Sheet 1", "Week 1", many("S1", 2))
add("s1x", "Sheet 1 Solution", "Week 1", many("S1X", 2))
add("l2", "Lecture 2: Caches", "Week 2", pdf("CSEN 407|1|Caches are small", "CSEN 407|2", "CSEN 407|3|Hit rate", "IMAGE", "", "Thank you!", "CSEN 407|7|x = 2"))
add("t2", "Tutorial 2", "Week 2", many("T2", 3))
add("formula", "Formula Sheet", "Week 5", many("FORMULA", 1))
add("mid", "Midterm 2024", "Week 4", many("MID", 2))
add("pp", "Lecture 3", "Week 3", b"slides", ext=".pptx")
add("doc", "Report Template", "Week 3", b"words", ext=".docx")
add("xls", "Lab Data", "Week 3", b"cells", ext=".xlsx")
add("badpp", "Lecture 4", "Week 4", b"broken slides", ext=".pptx")
add("png", "Circuit Diagram", "", b"\x89PNG not really", ext=".png")
add("dup", "Lecture 1 (again)", "Week 4", paths["l1"].read_bytes())
add("o5", "Sheet 5", "Week 4", many("OLD5", 1), "2026-10-20")
add("n5", "Sheet 5 [Updated]", "Week 4", many("NEW5", 1), "2026-10-28")
add("old", "Sheet 7", "Week 4", many("OLD7", 1), folder="_Old versions/CO")
add("wait", "Sheet 8", "Week 4", None)
as_pdf.update({"pp.pptx": many("PP", 4), "doc.docx": many("DOC", 1), "xls.xlsx": many("XLS", 1)})
before = {k: p.read_bytes() for k, p in paths.items()}
listed = bundle.files(s, db, "1-70")
everything = [f["id"] for f in listed]
tree = sorted(str(p) for p in root.rglob("*"))

srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, log_level="error"))
threading.Thread(target=srv.run, daemon=True).start()
while not srv.started:
    time.sleep(0.05)
URL, HEAD = f"http://127.0.0.1:{srv.servers[0].sockets[0].getsockname()[1]}/api/", {"X-Token": server.TOKEN}


def post(_path, **b):
    r = requests.post(URL + _path, json=b, headers=HEAD, timeout=60)
    return r.status_code, r.json()


def get(path):
    return requests.get(URL + path, headers=HEAD, timeout=60).json()


def body(ids, tools, what="Midterm", **b):
    return {"course": "1-70", "ids": ids, "tools": tools, "ai": "custom", "pages": 50, "mb": 20, "what": what, **b}


def make(ids, tools, what="Midterm", **b):
    code, r = post("toolbox", **body(ids, tools, what, **b))
    if code != 200 or not r.get("ok"):
        return r
    while (j := get("bundle"))["running"]:
        time.sleep(0.05)
    return j


def size(ids, tools, **b):
    return post("toolbox", **body(ids, tools, ask="size", **b))[1]


def words(page):
    return " ".join(page.extract_text().split())


def rows(page_text):
    """The index: [(title, type, week, first page, last page)]."""
    out = []
    for m in re.finditer(r"\d+\. (.+?) \| (.+?) \| (.+?) \| pages? (\d+)(?:-(\d+))?", page_text):
        out.append((m[1], m[2], m[3], int(m[4]), int(m[5] or m[4])))
    return out


print("1) reading pages")
seen = toolbox.read(paths["l2"].read_bytes())
check("empty, only the header on it, and 'Thank you' pages are dropped; short formulas stay", [p["empty"] for p in seen] == [False, True, False, False, True, True, False])
check("a page with only a picture is known as one", [p["image"] for p in seen] == [False, False, False, True, False, False, False])

print("2) the estimates")
e = size(["l1", "s1", "t2"], ["pdf", "zip"])
check("files, pages with the index, size", (e["pdf"]["files"], e["pdf"]["pages"], e["pdf"]["parts"]) == (3, 12, 1) and e["pdf"]["size"] == e["copy"]["size"] == sum(paths[i].stat().st_size for i in ("l1", "s1", "t2")))
check("smaller parts: more of them, each with an index", (size(["l1", "s1", "t2"], ["pdf"], pages=8)["pdf"]["parts"], size(["l1", "s1", "t2"], ["pdf"], pages=8)["pdf"]["pages"]) == (2, 13))
check("two slides a page counts for lectures", size(["l1", "s1"], ["pdf"], per=2)["pdf"]["pages"] == 6)
e = size(everything, ["pdf", "folder"])
why = {x["title"]: x["why"] for x in e["pdf"]["left"]}
check("the same file twice, older versions and files that aren't here are left out", why["Lecture 1 (again)"] == "the same file as “Lecture 1”" and why["Sheet 5"].startswith("older version of") and why["Sheet 7"] == why["Sheet 8"] == bundle.NOT_HERE)
check("a picture can be copied, not put in a PDF", "Circuit Diagram" in why and "Circuit Diagram" not in {x["title"] for x in e["copy"]["left"]})
check("an Office file that doesn't say how long it is counts as about 20 pages", size(["pp"], ["pdf"])["pdf"]["pages"] == 21 and size(["pp"], ["pdf"])["pdf"]["unknown"] == 1)
check("limits that make no sense are refused", all(post("toolbox", **body(["l1"], ["pdf"], ask="size", **b))[0] == 400 for b in ({"pages": 2}, {"mb": 0}, {"pages": "x"})))

print("3) PDF parts")
j = make(everything, ["pdf", "text"], pages=10)
out = exports / "CO - Midterm"
pdfs = sorted((out / "PDF parts").glob("*.pdf"), key=lambda p: int(re.search(r"part (\d+)", p.name)[1]))
check("named and saved in one folder", j["path"] == str(out) and [p.name for p in pdfs] == [f"CO - Midterm - part {i} of {len(pdfs)}.pdf" for i in range(1, len(pdfs) + 1)] and len(pdfs) == j["parts"])
parts = [PdfReader(p) for p in pdfs]
check("every part is within the page limit", all(len(p.pages) <= 10 for p in parts) and len(parts) >= 3)
index = [rows(words(p.pages[0])) for p in parts]
flat = [r for i in index for r in i]
titles = [r[0] for r in flat]
check("formula sheet, then past exam, then week by week", titles == ["Formula Sheet", "Midterm 2024", "Lecture 1", "Sheet 1", "Sheet 1 Solution", "Lecture 2: Caches", "Tutorial 2", "Lecture 3", "Lab Data", "Report Template", "Sheet 5 [Updated]"])
check("labelled as reference, in part 1", "Reference material, listed first: the formula sheet and the past exams." in words(parts[0].pages[0]) and flat[0][1:3] == ("Formula sheet", "Week 5") and flat[1][1] == "Past exam" and flat[4][1] == "Sheet solution")
check("course, exam and part N of M", all(f"Compiler Optimization - Midterm Part {n} of {len(parts)}" in words(p.pages[0]) for n, p in enumerate(parts, 1)))
tag = {"Formula Sheet": "FORMULA", "Midterm 2024": "MID", "Lecture 1": "L1", "Sheet 1": "S1", "Sheet 1 Solution": "S1X", "Tutorial 2": "T2", "Lecture 3": "PP", "Lab Data": "XLS", "Report Template": "DOC", "Sheet 5 [Updated]": "NEW5"}
right = True
for p, i in zip(parts, index):
    for title, _, _, a, b in i:
        if title in tag:
            right &= [words(p.pages[n - 1]) for n in range(a, b + 1)] == [f"{tag[title]} text number {k}" for k in range(1, b - a + 2)]
    right &= i[0][3] == 2 and i[-1][4] == len(p.pages) and all(x[4] + 1 == y[3] for x, y in zip(i, i[1:]))
check("the index has the right pages for every file", right)
check("no file is cut in half", len(titles) == len(set(titles)) and dict((r[0], r[4] - r[3] + 1) for r in flat)["Lecture 1"] == 6)
check("empty pages are left out and counted", dict((r[0], r[4] - r[3] + 1) for r in flat)["Lecture 2: Caches"] == 4 and j["pages_left_out"] == 3)
check("Word, PowerPoint and Excel files are in it", {"Lecture 3", "Lab Data", "Report Template"} <= set(titles))
check("what couldn't be included, and why", {x["title"]: x["why"] for x in j["skipped"]}["Lecture 4"] == "Office couldn't convert it" and {"Circuit Diagram", "Sheet 8", "Lecture 1 (again)"} <= {x["title"] for x in j["skipped"]})

print("5) text version")
texts = {p.name: p.read_text(encoding="utf-8") for p in (out / "Text version").iterdir()}
check("its own limit: everything fits in one file, although the PDFs need several", list(texts) == ["CO - Midterm.md"] and j["text_parts"] == 1 < j["parts"])
text = texts["CO - Midterm.md"]
index_, body_ = text.split("\n--- File", 1)
listed_ = [m[1] for m in re.finditer(r"^\d+\. (.+?) \|", index_, re.M)]
check("the same index at the top: title, type, week, pages of the file", listed_ == titles and "1. Formula Sheet | Formula sheet | Week 5 | page 1" in index_ and "Lecture 1 | Lecture | Week 1 | pages 1-6" in index_ and "Reference material, listed first" in index_)
check("a header for every file", [m for m in re.findall(r"^--- File: (.+) ---$", text, re.M)][:2] == ["Formula Sheet (Week 5, Formula sheet)", "Midterm 2024 (Week 4, Past exam)"] and text.count("--- File:") == len(titles))
part, row = next((n, r) for n, i in enumerate(index) for r in i if r[0].startswith("Lecture 2"))
check("a picture-only page says where it is in the PDF parts", f"[page 4: image only, see page {row[3] + 2} of PDF part {part + 1}]" in text and "/XObject" in parts[part].pages[row[3] + 1]["/Resources"])
check("the text of the pages, in order, with the file's own page numbers", "[page 1]\nCSEN 407\n1\nCaches are small" in text and text.index("Caches are small") < text.index("Hit rate") < text.index("x = 2") and "[page 5]" not in text[text.index("Lecture 2: Caches (Week"):text.index("Tutorial 2 (Week")])
j = make(["l2"], ["text"], "Text only")
check("without the PDF parts it points to the file", "[page 4: image only, see this page in the file]" in next(Path(j["path"]).rglob("*.md")).read_text(encoding="utf-8") and not (Path(j["path"]) / "PDF parts").exists())
j = make(["l1", "s1"], ["pdf", "text"], "Two", per=2)
two = PdfReader(next(Path(j["path"]).rglob("*.pdf")))
check("two slides a page: for lectures in the PDF only", len(two.pages) == 1 + 3 + 2 and "L1 text number 1 L1 text number 2" in words(two.pages[1]) and "[page 2]\nL1 text number 2" in next(Path(j["path"]).rglob("*.md")).read_text(encoding="utf-8"))
check("a text part of 100 characters is refused", post("toolbox", **body(["l1"], ["text"], ask="size", chars=100))[0] == 400)


def unit(tag, pages, letters):
    return {"f": {"title": tag, "kind": "lecture", "formula": False, "solution": False, "n": 1, "id": tag}, "chunks": [(i, f"[page {i}]\n{tag}{i} " + "x" * letters) for i in range(1, pages + 1)]}


some = toolbox.text_parts([unit("A", 4, 1000), unit("B", 4, 1000), unit("C", 4, 1000)], 9500, "Course - Quiz", "Note")
check("parts by characters: within the limit, files whole, index right", len(some) == 2 and all(len(t) <= 9500 for t in some) and "Part 1 of 2" in some[0] and [re.findall(r"^\d+\. (\w) \|", t, re.M) for t in some] == [["A", "B"], ["C"]] and all(t.count("--- File:") == len(re.findall(r"^\d+\. ", t, re.M)) for t in some))
some = toolbox.text_parts([unit("A", 1, 100), unit("L", 20, 1000), unit("Z", 1, 100)], 9500, "Course - Quiz", "")
got = [int(n) for t in some for n in re.findall(r"^L(\d+) x", t, re.M)]
check("only a file over the limit by itself is cut, between pages, and it says which", got == list(range(1, 21)) and all(len(t) <= 9500 for t in some) and re.search(r"L \| Lecture \| Week 1 \| pages 1-\d+ \(piece 1 of 3\)", "".join(some)))
some = toolbox.text_parts([{**unit("W", 1, 1), "chunks": [(None, "word\n" * 6000)]}], 9500, "Course", "")
check("so is a long Word text without pages, and nothing is lost", len(some) == 4 and all(len(t) <= 9500 for t in some) and sum(t.count("word\n") for t in some) == 6000)
e = size(["l1", "s1"], ["text"])["text"]
check("the estimate in characters, and as pages of text", e["files"] == 2 and e["chars"] == 8 * (toolbox.TEXT_PAGE + 14) + 300 and e["pages"] == 8 and e["parts"] == 1 and not e["over"])
e = toolbox.estimate(listed, ["l1", "s1"], ["text"], toolbox.limits(s, {"ai": "gemini_free"}), known={"l1": 500000, "s1": 200000})["text"]
check("exact when Search has read the files; more than 10 parts is seen", e["over"] and e["parts"] >= 12 and e["kinds"][0]["kind"] == "lecture" and e["chars"] > 700000)

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def docx(inner):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", f"<?xml version='1.0' encoding='UTF-8'?><w:document {W}><w:body>{inner}</w:body></w:document>")
    return b.getvalue()


def par(t):
    return f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>"


add("word", "Sheet 6", "Week 5", docx(par("Question 1: caf\u00e9 &amp; tea") + "<w:tbl><w:tr><w:tc>" + par("a") + "</w:tc><w:tc>" + par("b") + "</w:tc></w:tr></w:tbl><w:p><w:r><w:drawing/></w:r></w:p>" + par("The end")), ext=".docx")
add("scan", "Sheet 6 Solution", "Week 5", docx("<w:p><w:r><w:drawing/></w:r></w:p>" * 3), ext=".docx")
j = make(["l1", "word", "scan"], ["pdf", "text"], "Word")
text = next(Path(j["path"]).rglob("*.md")).read_text(encoding="utf-8")
check("a Word file Office can't convert: its text is read directly", "--- File: Sheet 6 (Week 5, Sheet) ---\n\nQuestion 1: caf\u00e9 & tea\na | b\n[picture]\nThe end\n" in text and "Sheet 6 | Sheet | Week 5 | text only" in text)
check("and it stays on the list for the PDF parts", {x["title"]: x["why"] for x in j["skipped"]} == {"Sheet 6": "Office couldn't convert it (its text is in the text version)", "Sheet 6 Solution": "Office couldn't convert it"} and "Sheet 6" not in words(PdfReader(next(Path(j["path"]).rglob("*.pdf"))).pages[0]))
check("one with only pictures is named: there are no words in it", j["notext"] == ["Sheet 6 Solution"] and j["files"] == 3)
real_can, office.can_convert = office.can_convert, lambda p: False
j = make(["word"], ["text"], "No Office")
check("also without Office", j["text_parts"] == 1 and not j["skipped"] and "The end" in next(Path(j["path"]).rglob("*.md")).read_text(encoding="utf-8"))
office.can_convert = real_can

print("4) files over a limit, more than 10 parts")
add("long", "Lecture 9", "Week 9", many("LONG", 23))
j = make(["s1", "long", "t2"], ["pdf"], "Long", pages=10)
pdfs = sorted(Path(j["path"]).rglob("*.pdf"))
index = [rows(words(PdfReader(p).pages[0])) for p in pdfs]
check("a file longer than a part is cut, and says which pages", [r[0] for i in index for r in i if r[0].startswith("Lecture 9")] == [f"Lecture 9 (its pages {a}-{b} of 23)" for a, b in ((1, 9), (10, 18), (19, 23))] and all(len(PdfReader(p).pages) <= 10 for p in pdfs))
check("the others aren't", [r[0] for i in index for r in i if not r[0].startswith("Lecture 9")] == ["Sheet 1", "Tutorial 2"])
add("photo", "Lecture 10", "Week 10", pdf(*["IMAGE:600000"] * 5))
j = make(["photo", "s1"], ["pdf"], "Photos", mb=1)
sizes = [p.stat().st_size for p in Path(j["path"]).rglob("*.pdf")]
check(f"the size limit holds too ({len(sizes)} parts of at most {max(sizes) / toolbox.MB:.2f} MB)", len(sizes) >= 5 and max(sizes) <= toolbox.MB and not j["warnings"])
add("huge", "Lecture 11", "Week 11", pdf("IMAGE:1500000"))
j = make(["huge"], ["pdf"], "Huge", mb=1)
check("one page over the limit by itself: made, with a warning", len(j["made"]) == 1 and "over the limit" in j["warnings"][0])
for n in range(12):
    add(f"x{n}", f"Lecture {n + 20}", f"Week {n + 20}", many(f"X{n}", 8))
lots = [f"x{n}" for n in range(12)]
e = size(lots, ["pdf"], pages=10)["pdf"]
check("more than 10 parts: a warning, and the weeks that do fit", e["parts"] == 12 and e["over"] and e["weeks"] == {"from": 22, "to": 31} and e["kinds"] == [{"kind": "lecture", "n": 96}])
j = make(lots, ["pdf", "zip"], "Lots", pages=10)
check("the parts aren't made then, the zip is", j["made"] == ["CO - Lots.zip"] and "your limit is 10" in j["warnings"][0])

print("6) zip and upload folder")
j = make(everything, ["zip", "folder"], "Quiz 1")
z = zipfile.ZipFile(Path(j["path"]) / "CO - Quiz 1.zip")
names = z.namelist()
check("in folders by type, reference first", names[:3] == ["00 - Reference/00 - Formula sheet - Formula Sheet.pdf", "00 - Reference/00 - Past exam - Midterm 2024.pdf", "Lectures/W01 - Lecture - Lecture 1.pdf"]
      and {"Sheet solutions/W01 - Sheet solution - Sheet 1 Solution.pdf", "Lectures/W03 - Lecture - Lecture 3.pptx", "Other/No week - Other - Circuit Diagram.png"} <= set(names))
check("original files, unchanged", z.read("Lectures/W03 - Lecture - Lecture 3.pptx") == b"slides" and z.read(names[2]) == before["l1"])
idx = z.read("INDEX.md").decode("utf-8")
check("the index: file, type, week, title, pages, where it was", "| Lectures/W01 - Lecture - Lecture 1.pdf | Lecture | Week 1 | Lecture 1 | 6 | CO\\l1.pdf |" in idx.replace("/l1", "\\l1") and idx.index("Formula Sheet") < idx.index("Lecture 1.pdf") and "Reference material" in idx)
check("no path of this PC in it", str(TMP) not in idx and "Not included" in idx and "Sheet 8: not downloaded yet" in idx)
up = Path(j["path"]) / "Upload folder"
got = sorted(p.name for p in up.iterdir())
check("one flat folder that sorts by week, reference first", got[:3] == ["00 - Formula sheet - Formula Sheet.pdf", "00 - Past exam - Midterm 2024.pdf", "No week - Other - Circuit Diagram.png"] and got[3] == "W01 - Lecture - Lecture 1.pdf" and got[-1] == "_index.txt" and all(p.is_file() for p in up.iterdir()))
check("a name Windows can't have is made usable", "W02 - Lecture - Lecture 2 - Caches.pdf" in got)
txt = (up / "_index.txt").read_text(encoding="utf-8-sig")
check("its index has every file", all(n in txt for n in got[:-1]) and "Lecture 1 | Lecture | Week 1 | CO" in txt and j["upload"] == len(got))
check("no old versions, nothing twice", not any("again" in n or "Sheet 7" in n for n in got) and [n for n in got if "Sheet 5" in n] == ["W04 - Sheet - Sheet 5 [Updated].pdf"])
add("twin", "Lecture 1", "Week 1", many("TWIN", 1))
j = make(["l1", "twin"], ["folder"], "Twins")
check("two files with one title both get in", sorted(p.name for p in (Path(j["path"]) / "Upload folder").glob("W*")) == ["W01 - Lecture - Lecture 1 (2).pdf", "W01 - Lecture - Lecture 1.pdf"])

print("7) your notes")
sha = server.sha256_file(paths["t2"])
notes.save(db, "t2", sha, {"0": [{"x": 1}]})
drawn = many("T2 with my notes", 3)
flat_was, notes.drawn = notes.drawn, lambda name, a, b: (b, True)


def with_notes(what, tools):
    post("toolbox", **body(["t2"], tools, what, ask="name"))
    requests.post(URL + f"bundle/notes/t2?sha={sha}", data=drawn, headers=HEAD, timeout=30)
    return make(["t2"], tools, what, notes=["t2"])


j = with_notes("Noted", ["pdf", "folder"])
check("off by default, in when you ask", "with my notes" in words(PdfReader(next((Path(j["path"]) / "PDF parts").glob("*.pdf"))).pages[1]) and "with my notes" not in words(PdfReader(next(Path(make(["t2"], ["pdf"], "Bare")["path"]).rglob("*.pdf"))).pages[1]))
check("a copy with your notes says so in its name", [p.name for p in (Path(j["path"]) / "Upload folder").glob("W*")] == ["W02 - Tutorial - Tutorial 2 (with my notes).pdf"])
notes.drawn = flat_was

print("8) remembered choices, prompts, the exports folder")
mine = {"exam": None, "from": 2, "to": None, "none": False, "kinds": ["lecture"], "ai": "custom", "pages": 50, "mb": 20, "chars": 90000, "files": 7, "per": 2, "notes": True, "tools": ["zip", "text"]}
check("your choices are kept per course", post("toolbox/choices", course="1-70", choices={**mine, "junk": 1})[0] == 200 and get("bundle/1-70")["last"] == mine and get("bundle/2-70")["last"] == {})
check("also after a restart", server.Settings()["toolbox"]["1-70"] == mine)
check("Reset forgets them", post("toolbox/choices", course="1-70", reset=True)[0] == 200 and get("bundle/1-70")["last"] == {})
check("the five prompts, yours, and back", len(get("state")["exports"]["prompts"]) == 5 and post("settings", ai_prompts=[" Only this ", ""])[0] == 200 and get("state")["exports"]["prompts"] == ["Only this"]
      and post("settings", ai_prompts=None)[0] == 200 and get("state")["exports"]["prompts"] == toolbox.PROMPTS)
check("the exports folder can't be inside a semester's folder", post("settings", exports_folder=str(root / "CO"))[0] == 400 and post("settings", exports_folder=str(root))[0] == 400 and post("settings", exports_folder="x")[0] == 400 and s["exports_folder"] == str(exports))
s["exports_folder"] = str(root / "AI")
check("nor can a semester's folder be chosen around it later", post("toolbox", **body(["l1"], ["pdf"], "Inside"))[0] == 400 and not (root / "AI").exists())
s["exports_folder"] = ""
check("by default in Documents", toolbox.folder(s) == toolbox.documents() / "CMS Sync exports" and toolbox.documents().is_dir())
s["exports_folder"] = str(exports)

print("8b) one PDF for yourself")
j = make(["l1", "s1"], ["one"], "For me")
one = Path(j["path"]) / "CO - For me.pdf"
check("one PDF, with the exports and not in _Bundles", j["made"] == ["CO - For me.pdf"] and one.is_file() and one.is_relative_to(exports) and not list(root.rglob("_Bundles")))
r1 = PdfReader(str(one))
check("with a contents page and bookmarks", "2 files" in r1.pages[0].extract_text() and len(r1.outline) > 0 and len(r1.pages) == j["pages"])
one = toolbox.estimate(listed, ["l1", "s1"], ["one"], lim_one := toolbox.limits(s, {"ai": "claude"}))["one"]
check("its estimate: files, pages and size, and only when you ask for it", one["files"] == 2 and one["pages"] >= j["pages"] and one["size"] > 0 and toolbox.estimate(listed, ["l1", "s1"], ["pdf"], lim_one)["one"] is None)
check("only the pages you wrote on: none here, so nothing goes in", toolbox.estimate(listed, ["l1", "s1"], ["one"], lim_one, marked=True)["one"]["files"] == 0)
j3 = make(["l1", "s1"], ["one"], "Weeks 1-2", name="  My: summary.pdf ")
check("your own name for it, as a file name Windows takes, also inside the PDF", len(j3["made"]) == 1 and j3["made"][0].startswith("My") and "summary.pdf" in j3["made"][0] and ":" not in j3["made"][0] and "summary" in j3["path"]
      and "summary" in PdfReader(str(Path(j3["path"]) / j3["made"][0])).metadata.title)
j4 = make(["l1", "s1"], ["one"], "Weeks 1-2", name="Another one")
check("another name doesn't replace the first", (Path(j3["path"]) / j3["made"][0]).is_file() and j4["made"] == ["Another one.pdf"] and j4["path"] != j3["path"])
j5 = make(["l1", "s1"], ["one", "zip"], "Named", name="Mine")
check("with a zip too: only the PDF gets your name", sorted(j5["made"]) == ["CO - Named.zip", "Mine.pdf"], )
check("empty, or only signs: the automatic name", [toolbox.pdf_name(x) for x in ("", "  ", "...", None, ".pdf")] == [""] * 5 and len(toolbox.pdf_name("x" * 300)) == 80)
j2 = make(["l1", "s1"], ["one", "zip"], "For me 2")
check("next to a zip too", {Path(x).suffix for x in j2["made"]} >= {".pdf", ".zip"} and not j2["error"])

print("9) which AI")
want = {"gemini_free": (40, 20, 60000, 10, ["text"]), "gemini_plus": (150, 40, 250000, 10, ["pdf", "text"]), "gemini_pro": (900, 80, 1500000, 10, ["pdf"]), "chatgpt_free": (200, 50, 400000, 3, ["text"]),
        "chatgpt_paid": (300, 100, 1000000, 10, ["pdf", "text"]), "claude": (100, 30, 400000, 20, ["zip", "pdf"]), "notebooklm": (500, 100, 2500000, 50, ["folder"])}
shown = get("state")["exports"]["ais"]
check("each AI has its limits and what's recommended for it", {k: (x["pages"], x["mb"], x["chars"], x["files"], x["use"]) for k, x in shown.items()} == want and all(x["why"] for x in shown.values()))
check("only Claude gets the zip recommended, nobody the single PDF, and Gemini, NotebookLM and ChatGPT have a note about it", {k for k, x in shown.items() if x["zip"]} == set(want) - {"claude"} and {k for k, x in shown.items() if "zip" in x["use"]} == {"claude"} and not any("one" in x["use"] for x in shown.values()))


def lim(ai, **b):
    return toolbox.limits(s, {"ai": ai, **b})


def f_(cid, n, size_, pages_=10, kind="sheet", why=""):
    return {"id": cid, "title": cid, "n": n, "size": size_, "pages": pages_, "kind": kind, "solution": False, "formula": False, "why": why, "sha": cid, "path": cid, "old": False, "marked": [], "uploaded": ""}


for k, (p_, mb, ch, most, _) in want.items():
    big = [f_(f"{k}{i}", i + 1, 1000, p_ - 1) for i in range(most + 1)]                      # each fills a part
    e = [toolbox.estimate(big[:n], [f["id"] for f in big], ["pdf"], lim(k))["pdf"] for n in (most, most + 1)]
    known = {f["id"]: ch - 14 * (p_ - 1) - 400 for f in big}
    t = [toolbox.estimate(big[:n], [f["id"] for f in big], ["text"], lim(k), known=known)["text"] for n in (most, most + 1)]
    check(f"{k}: at most {most} files, of {p_} pages or {ch:,} characters", [(x["parts"], x["over"]) for x in e] == [(x["parts"], x["over"]) for x in t] == [(most, False), (most + 1, True)] and e[1]["weeks"] == {"from": 2, "to": most + 1})
half = [f_(f"m{i}", 1, 12 * toolbox.MB) for i in range(4)]
check("the size limit follows the AI too", [toolbox.estimate(half, [f["id"] for f in half], ["pdf"], lim(k))["pdf"]["parts"] for k in ("gemini_free", "claude", "chatgpt_free", "gemini_pro")] == [4, 2, 1, 1])
j = make(lots[:4], ["pdf", "zip"], "Three", ai="custom", pages=9, files=3)
four = make(lots[:3], ["pdf"], "Fits", ai="custom", pages=9, files=3)
check("4 files where 3 are allowed: not made, and it says so; 3 are", j["made"] == ["CO - Three.zip"] and "4 files, and your limit is 3" in j["warnings"][0] and "Choose fewer weeks or types" in j["warnings"][0] and len(four["made"]) == 3 and not four["warnings"])
post("settings", ai_limits={**{k: {n: x[n] for n in ("pages", "mb", "chars", "files")} for k, x in shown.items()}, "chatgpt_free": {"pages": 9, "mb": 50, "chars": 400000, "files": 3}})
j = make(lots[:4], ["pdf", "zip"], "GPT", ai="chatgpt_free")
check("ChatGPT free stops at 3 files, with your own number from Settings", "ChatGPT (free) takes at most 3" in j["warnings"][0] and j["made"] == ["CO - GPT.zip"] and s["ai_limits"] == {"chatgpt_free": {"pages": 9, "mb": 50, "chars": 400000, "files": 3}} and get("state")["exports"]["own_limits"])
check("numbers that make no sense are refused", all(post("settings", ai_limits={"claude": {"pages": 100, "mb": 30, "chars": 400000, "files": 20, **x}})[0] == 400 for x in ({"files": 0}, {"pages": "a"}, {"mb": 9999}, {"chars": None}, {"files": True})) and post("settings", ai_limits={"nope": {}})[0] == 400)
check("Reset to defaults", post("settings", ai_limits=None)[0] == 200 and get("state")["exports"]["ais"] == shown and not get("state")["exports"]["own_limits"])
check("no AI, or an unknown one", post("toolbox", **body(["l1"], ["pdf"], ai="skynet"))[0] == 400)
check("the last AI is remembered for every course, and one per course", post("settings", ai="claude")[0] == 200 and get("state")["exports"]["ai"] == "claude" and server.Settings()["ai"] == "claude" and post("settings", ai="x")[0] == 200 and s["ai"] == "claude"
      and post("toolbox/choices", course="1-70", choices={"ai": "notebooklm"})[1]["last"] == {"ai": "notebooklm"} and get("bundle/2-70")["last"] == {})
post("toolbox/choices", course="1-70", reset=True)

many_ = [f_(f"a{i}", i % 12 + 1, 1000 + i) for i in range(70)] + [f_("ref", 3, 1, kind="exam"), f_("pic", 3, 1, why="PNG files can't be put in a PDF")]
plan_ = toolbox.merge_plan(many_, lim("notebooklm"))
left_ = len(many_) - sum(map(len, plan_)) + len(plan_) + 1
check("NotebookLM: just enough merging for 50 files with the index", left_ == 50 and all(len({f["n"] for f in g}) == 1 and len(g) > 1 for g in plan_) and "ref" not in {f["id"] for g in plan_ for f in g} and "pic" not in {f["id"] for g in plan_ for f in g})
small = {f["id"] for g in plan_ for f in g}
check("the smallest ones of a week, and none when it isn't needed", all(max(f["size"] for f in g) < min([f["size"] for f in many_ if f["n"] == g[0]["n"] and f["id"] not in small and f["id"].startswith("a")] or [1 << 40]) for g in plan_) and toolbox.merge_plan(many_[:49], lim("notebooklm")) == [])
check("within the limits of one PDF", all(sum(f["pages"] for f in g) < 500 for g in toolbox.merge_plan([f_(f"b{i}", 1, 10, 200) for i in range(90)], lim("notebooklm"))))
AI = {"ai": "notebooklm"}
post("settings", ai_limits={"notebooklm": {"pages": 500, "mb": 100, "chars": 2500000, "files": 8}})
ids_ = ["l1", "s1", "s1x", "l2", "t2", "pp", "doc", "xls", "badpp", "formula", "mid", "png"]
e = size(ids_, ["folder"], **AI)["folder"]
j = make(ids_, ["folder", "zip"], "Notebook", **AI)
up = Path(j["path"]) / "Upload folder"
got = sorted(p.name for p in up.iterdir())
txt = (up / "_index.txt").read_text(encoding="utf-8-sig")
check("made: at most 8 files, as estimated, and the zip still has every original", len(got) == j["upload"] == e["files"] == 8 and e["merged"] == j["merged"][0] and len(zipfile.ZipFile(Path(j["path"]) / "CO - Notebook.zip").namelist()) == 13)
merged_ = [n for n in got if "Merged" in n]
pdf_ = PdfReader(up / next(n for n in merged_ if n.startswith("W01")))
m = re.search(r"W01 - Merged - .*?\.pdf, pages? (\d+)(?:-\d+)? \| Sheet 1 \|", txt)
check("a merged PDF is named by its files, starts with an index, and _index.txt gives the pages", "Sheet 1" in merged_[0] and "Compiler Optimization - Notebook - Week 1" in words(pdf_.pages[0]) and "Part" not in words(pdf_.pages[0]).split("Files")[0] and m and "S1 text number 1" in words(pdf_.pages[int(m[1]) - 1]))
check("a file Office can't convert stays a file of its own", "W04 - Lecture - Lecture 4.pptx" in got and not j["warnings"])
check("other AIs: nothing is merged, only a warning", (lambda x: x["over"] and not x["merged"])(size(ids_, ["folder"], files=8)["folder"]))
post("settings", ai_limits=None)

post("toolbox/choices", course="1-70", choices={"ai": "custom", "pages": 70, "mb": 25, "chars": 90000, "files": 4})
check("your own limits are the start for other courses too; bad ones aren't saved", get("state")["exports"]["custom"] == {"pages": 70, "mb": 25, "chars": 90000, "files": 4}
      and post("toolbox/choices", course="1-70", choices={"ai": "custom", "pages": 70, "mb": 25, "chars": 1, "files": 4})[0] == 400 and get("state")["exports"]["custom"]["chars"] == 90000)
post("toolbox/choices", course="1-70", reset=True)

print("10) replace, clear, cancel")
started = []
server.os.startfile = started.append
check("Open folder opens an export, and nothing else outside the main folder", post("open", path=str(out))[0] == 200 and post("open", special="exports")[0] == 200 and [str(p) for p in started] == [str(out), str(exports)]
      and post("open", path=str(TMP))[0] == 403 and post("open", path=str(exports / "x"))[0] == 403)
trash = []
toolbox._trash = lambda p: (trash.append(p), os.remove(p))
(out / "my own.txt").write_text("mine")
check("asks before it replaces an earlier export", make(["s1"], ["pdf"]) == {"ok": False, "exists": "CO - Midterm"} and (out / "Text version").is_dir())
j = make(["s1"], ["pdf"], overwrite=True)
check("then the old files go to the Recycle Bin and yours stays", [str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()] == ["my own.txt", str(Path("PDF parts") / "CO - Midterm - part 1 of 1.pdf")] and len(trash) == 5)
(exports / "CO - Final").mkdir()
(exports / "CO - Final" / "x.txt").write_text("not ours")
check("a folder of yours with that name: it asks too", make(["s1"], ["zip"], "Final") == {"ok": False, "exists": "CO - Final"})
check("Keep both: a number, and yours is left alone", Path(make(["s1"], ["zip"], "Final", both=True)["path"]).name == "CO - Final (2)" and os.listdir(exports / "CO - Final") == ["x.txt"])
(exports / "CO - Final" / "CO - Final.zip").write_text("yours, with the same name")
trash.clear()
check("Replace: only the file with the same name goes to the Recycle Bin", make(["s1"], ["zip"], "Final", overwrite=True)["made"] == ["CO - Final.zip"] and [Path(t).name for t in trash] == ["CO - Final.zip"]
      and sorted(os.listdir(exports / "CO - Final")) == ["CO - Final.zip", "x.txt"] and zipfile.is_zipfile(exports / "CO - Final" / "CO - Final.zip"))

print("10b) Save to")
mine_, other = TMP / "My exports", TMP / "Second"
mine_.mkdir(), other.mkdir()
to = lambda course="1-70", **b: post("toolbox/folder", course=course, **b)
check("choosing a folder: for this course, and for the ones where you didn't choose", to(path=str(mine_))[1]["folder"] == str(mine_) and toolbox.folder(s, "1-70") == toolbox.folder(s, "2-70") == mine_ and toolbox.folder(s) == exports)
check("each course keeps its own", to("2-70", path=str(other))[0] == 200 and toolbox.folder(s, "1-70") == mine_ and toolbox.folder(s, "2-70") == other)
check("also after a restart, and the page knows", toolbox.folder(server.Settings(), "1-70") == mine_ and get("state")["exports"]["to"]["courses"] == {"1-70": str(mine_), "2-70": str(other)})
every = make(["l1", "s1"], list(toolbox.TOOLS), "All", name="Mine")
check("every kind goes there", Path(every["path"]) == mine_ / "CO - All" and {n.split(os.sep)[0] for n in every["made"]} == {"CO - All.zip", "PDF parts", "Text version", "Upload folder", "Mine.pdf"} and not (exports / "CO - All").exists())
shown_ = []
paths_reveal, server.paths.reveal = server.paths.reveal, shown_.append
check("Show file: a file the app made there, and nothing else in it", post("open", path=str(mine_ / "CO - All" / "Mine.pdf"), reveal=True)[0] == 200 and shown_ == [mine_ / "CO - All" / "Mine.pdf"]
      and (mine_ / "CO - All" / "private.txt").write_text("x") and post("open", path=str(mine_ / "CO - All" / "private.txt"), reveal=True)[0] == 403)
server.paths.reveal = paths_reveal
refused = {"a semester's folder": root / "CO", "belongs to Windows": Path(os.environ["SystemRoot"]) / "Temp", "other programs": Path(os.environ["ProgramFiles"]) / "x", "its own data": server.Settings().path.parent / "x", "whole path": "x"}
said = {k: to(path=str(p)) for k, p in refused.items()}
check("refused, each with its reason, and the choice stays", all(c == 400 and k in str(r) for k, (c, r) in said.items()) and toolbox.folder(s, "1-70") == mine_)
check("the folder in Settings refuses the same", all(post("settings", exports_folder=str(p))[0] == 400 for p in refused.values()) and s["exports_folder"] == str(exports))
real_tmp = toolbox.tempfile.TemporaryFile


def no_write(*a, **k):
    raise PermissionError(13, "no")


toolbox.tempfile.TemporaryFile = no_write
r_ = post("toolbox", **body(["l1"], ["pdf"], "Locked"))
check("can't write there: it says so before anything is made", r_[0] == 400 and "can't save files in" in str(r_[1]) and not bundle.job["running"] and not list(mine_.glob("CO - Locked*")) and to(path=str(other))[0] == 400 and toolbox.folder(s, "1-70") == mine_)
toolbox.tempfile.TemporaryFile = real_tmp
check("the test for that leaves nothing behind", os.listdir(mine_) == ["CO - All"])
check("Reset to default: the folder from Settings; the other course keeps its own", to()[1]["folder"] == str(exports) and toolbox.folder(s, "2-70") == other and to("2-70")[1]["folder"] == str(exports) and to("9-70")[0] == 404)
for e in [e for e in toolbox._made() if not Path(e["path"]).is_relative_to(exports)]:
    toolbox._remove(e)
real = toolbox._units


def slow(*a):
    time.sleep(0.4)
    return real(*a)


toolbox._units = slow
post("toolbox", **body(["l1", "s1", "t2", "l2"], ["pdf", "zip"], "Stop"))
check("one thing at a time", post("toolbox", **body(["l1"], ["pdf"], "Other"))[0] == 400 and post("bundle", course="1-70", ids=["l1"], name="x")[0] == 400 and post("toolbox/clear")[0] == 400)
post("bundle/cancel")
while bundle.job["running"]:
    time.sleep(0.05)
toolbox._units = real
check("cancelled: nothing is left behind", bundle.job["cancelled"] and not list(exports.glob("CO - Stop*")))
check("nothing ticked, unknown course", post("toolbox", **body(["l1"], []))[0] == 400 and post("toolbox", **{**body(["l1"], ["zip"]), "course": "9-70"})[0] == 404)
n = get("toolbox/old")
held = [e for e in toolbox._made() if e["path"].endswith("Quiz 1")]
check("a file that's open stays, and can be cleared later", post("toolbox/clear")[1]["left"] == 1 and [e["path"] for e in toolbox._made()] == [held[0]["path"]] and toolbox._made()[0]["files"] == ["CO - Quiz 1.zip"])
z.close()
check("Clear old exports: only what the app made", n["exports"] > 5 and n["size"] > 0 and post("toolbox/clear")[1] == {"cleared": 1, "left": 0} and sorted(str(p.relative_to(exports)) for p in exports.rglob("*") if p.is_file()) == [str(Path("CO - Final") / "x.txt"), str(Path("CO - Midterm") / "my own.txt")] and get("toolbox/old")["exports"] == 0)
check("your files were never changed, and nothing was added next to them", all(paths[k].read_bytes() == v for k, v in before.items()) and sorted(str(p) for p in root.rglob("*") if p.stem not in ("long", "photo", "huge", "twin", "word", "scan") and not re.fullmatch(r"x\d+", p.stem)) == tree)

print("\nALL GOOD" if ok else "\nSOMETHING FAILED")
sys.stdout.flush()
os._exit(0 if ok else 1)
