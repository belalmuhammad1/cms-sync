# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end test of what Home and the preview panel need from the app. Runs on its own: no CMS, temp folders.

1. a database made by an older version gets the new column and keeps its rows
2. "Since you were last here": only the window in front of you for 5 seconds is a visit; background starts aren't
3. the preview only gives out files inside the main folder, and only with the app's token
4. slides / pages are read from Office files; a damaged one just has no count
5. pdf.js comes from the app itself, and nothing outside its folder can be read
6. seen in the app and the last page are remembered, and a check doesn't undo them
7. Preview as PDF: made once per version, only in the cache folder; your file isn't touched (a pretend Office)
"""
import os
import shutil
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

import requests
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TMP = Path(tempfile.mkdtemp())
os.environ["CMSSYNC_HOME"] = str(TMP / "appdata")
(TMP / "appdata").mkdir()

ok = True


def check(label, cond):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label)


print("1) database of an older version")
from cmssync import store  # noqa: E402
old = sqlite3.connect(TMP / "appdata" / "cmssync.db")
old.executescript(store.SCHEMA)
for col in store.NEW_COLUMNS:
    old.execute(f"ALTER TABLE items DROP COLUMN {col}")
old.execute("INSERT INTO items (content_id, course_key, title, status) VALUES ('1', '1-1', 'Lecture 1', 'have')")
old.commit()
check("the old table has none of them", not set(store.NEW_COLUMNS) & {r[1] for r in old.execute("PRAGMA table_info(items)")})
old.close()

from cmssync import server  # noqa: E402
db = server.db
row = db.one("SELECT * FROM items WHERE content_id='1'")
check("columns added, row kept", set(store.NEW_COLUMNS) <= set(row) and row["title"] == "Lecture 1")

print("2) visits")
def here(start, seconds):         # the window is in front from `start` for so many seconds
    for t in range(seconds + 1):
        server.in_front(start + t)


T = time.time() - 9000
server.end_visit()
check("started in the background and closed again: no visit", server.settings["last_here"] is None)
here(T, 4)
server.not_in_front()
here(T + 10, 4)
server.end_visit()
check("twice 4 seconds in front: no visit", server.settings["last_here"] is None)
here(T + 100, 60)
check("first real visit: no earlier one", server.visit["began"] and server.visit["since"] is None)
server.not_in_front()
server.end_visit()
left = server.settings["last_here"]
check("it's remembered until the last moment you looked", left == T + 160)
here(T + 500, 3)
server.end_visit()
check("a glance after that changes nothing", server.settings["last_here"] == left)
here(T + 1000, 10)
check("next visit: since you last left", server.visit["since"] == left)
began = server.visit["began"]
server.not_in_front()
here(T + 1300, 10)
check("a few minutes in another program: still the same visit", server.visit["began"] == began and server.visit["since"] == left)
server.not_in_front()
here(T + 1310 + server.AWAY + 60, 10)
check("left open in the background for long: a new visit, since you last looked", server.visit["since"] == T + 1310)
server.end_visit()
here(time.time() - 6, 6)
left = server.visit["since"]

print("3) preview: only files in the main folder")
root = TMP / "Semester"
(root / "Testing").mkdir(parents=True)
server.settings["root_folder"] = str(root)
files = {"in": root / "Testing" / "Lecture 1.pdf", "out": TMP / "secret.pdf",
         "beside": TMP / "Semester 2" / "x.pdf", "gone": root / "Testing" / "gone.pdf",
         "dots": root / ".." / "secret.pdf", "pptx": root / "a.pptx", "docx": root / "b.docx", "bad": root / "c.pptx"}
files["beside"].parent.mkdir()
for k in ("in", "out", "beside"):
    files[k].write_bytes(b"%PDF-" + k.encode() * 500)
for k, xml in (("pptx", "<Slides>24</Slides>"), ("docx", "<Pages>3</Pages>")):
    with zipfile.ZipFile(files[k], "w") as z:
        z.writestr("docProps/app.xml", f"<Properties>{xml}</Properties>")
files["bad"].write_bytes(b"not a zip")
for k, p in files.items():
    db.upsert_item({"content_id": k, "course_key": "1-1", "title": k, "status": "have", "local_path": str(p)})
db.upsert_item({"content_id": "none", "course_key": "1-1", "title": "none", "status": "pending_new"})

with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="warning"))
threading.Thread(target=srv.run, daemon=True).start()
while not srv.started:
    time.sleep(0.05)
H = {"X-Token": server.TOKEN}


def get(path, **kw):
    return requests.get(f"http://127.0.0.1:{port}{path}", headers=kw.pop("headers", H), timeout=10, **kw)


def post(path, body=None):
    return requests.post(f"http://127.0.0.1:{port}{path}", json=body or {}, headers=H, timeout=20)


r = get("/api/items/in/file")
check("a file in the folder is shown", r.status_code == 200 and r.content == files["in"].read_bytes())
check("part of a file (big PDFs)", get("/api/items/in/file", headers={**H, "Range": "bytes=0-4"}).content == b"%PDF-")
check("without the token: refused", get("/api/items/in/file", headers={}).status_code == 403)
for k, want in (("out", 403), ("beside", 403), ("dots", 403), ("gone", 404), ("none", 404), ("nosuch", 404)):
    codes = [get(f"/api/items/{k}/{what}").status_code for what in ("file", "info", "thumb", "pdf")]
    codes.append(post(f"/api/items/{k}/convert").status_code)
    check(f"'{k}' is refused ({codes})", codes == [want] * 5)
opened = requests.post(f"http://127.0.0.1:{port}/api/open", json={"path": str(files["out"])}, headers=H, timeout=10)
check("Open refuses files outside the folder too", opened.status_code == 403)

print("4) details")
info = get("/api/items/in/info").json()
check(f"size and date ({info})", info["size"] == files["in"].stat().st_size and info["modified"])
check("slides", (lambda i: (i["count"], i["unit"]))(get("/api/items/pptx/info").json()) == (24, "slides"))
check("pages", (lambda i: (i["count"], i["unit"]))(get("/api/items/docx/info").json()) == (3, "pages"))
check("damaged file: no count, no error", get("/api/items/bad/info").json()["count"] is None)

print("5) pdf.js")
r = get("/pdfjs/pdf.min.mjs", headers={})
check("the script is served as JavaScript", r.status_code == 200 and "javascript" in r.headers["content-type"])
check("its helper files too", all(get("/pdfjs/" + n, headers={}).status_code == 200
                                  for n in ("pdf.worker.min.mjs", "wasm/openjpeg.wasm", "web/pdf_viewer.mjs", "web/pdf_viewer.css", "standard_fonts/FoxitDingbats.pfb")))
check("nothing outside its folder", all(get(p, headers={}).status_code == 404
                                        for p in ("/pdfjs/%2e%2e/index.html", "/pdfjs/..%2f..%2fstore.py", "/pdfjs/")))
html = "".join(get(p).text for p in ("/", "/viewer.js", "/notes.js", "/deadlines.js"))
check("the page loads nothing from the internet", 'src="http' not in html and "url(http" not in html
      and 'href="http' not in html and "import(\"http" not in html)
check("Home knows when you were last here", get("/api/state").json()["since"] == left)

print("6) seen in the app, last page")
db.update_item("in", seen=0)
stale = db.one("SELECT * FROM items WHERE content_id='in'")
check("page saved", post("/api/items/in/view", {"page": 7}).status_code == 200)
row = db.one("SELECT * FROM items WHERE content_id='in'")
check("seen in the app, the CMS's own flag unchanged", row["last_page"] == 7 and row["seen_app"] and row["seen"] == 0)
db.upsert_item(stale)
check("a check writing the row it read earlier keeps the page",
      db.one("SELECT last_page FROM items WHERE content_id='in'")["last_page"] == 7)
post("/api/items/in/view")
check("opening it again keeps the page", db.one("SELECT last_page FROM items WHERE content_id='in'")["last_page"] == 7)
check("nonsense pages are refused", [post("/api/items/in/view", {"page": p}).status_code for p in (0, -1, "x", 1.5, True)] == [400] * 5)

print("7) Preview as PDF")
from cmssync import office  # noqa: E402
runs = []


def pretend_office(src, pdf):
    runs.append(src)
    if src.read_bytes() == b"not a zip":
        raise OSError("damaged")
    pdf.write_bytes(b"%PDF-made")


office._run_office, office.can_convert = pretend_office, lambda p: False
r = post("/api/items/pptx/convert")
check(f"no Office: a clear message ({r.json()})", r.status_code == 500 and "Office isn't installed" in r.json()["error"] and not runs)
office.can_convert = lambda p: True
before = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in root.rglob("*") if p.is_file()}
check("not converted yet", get("/api/items/pptx/info").json()["converted"] is False)
check("converted", post("/api/items/pptx/convert").status_code == 200 and get("/api/items/pptx/pdf").content == b"%PDF-made")
check("Office got a copy in the cache folder, not your file", runs[0].parent == TMP / "appdata" / "preview-cache")
post("/api/items/pptx/convert")
check("the second time it is reused", len(runs) == 1 and get("/api/items/pptx/info").json()["converted"])
check("a damaged file: a message", "couldn't convert" in post("/api/items/bad/convert").json()["error"])
check("your folder is exactly as before", before == {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in root.rglob("*") if p.is_file()})
os.utime(files["pptx"], (1700000000, 1700000000))
check("a changed file isn't shown from the old PDF", get("/api/items/pptx/info").json()["converted"] is False)
post("/api/items/pptx/convert")
left_over = [p.name for p in office.cache_dir().iterdir()]
check(f"old version and work files are gone ({len(left_over)} file)", len(left_over) == 1)

srv.should_exit = True
time.sleep(0.5)
db.conn.close()
shutil.rmtree(TMP, ignore_errors=True)
print("\nALL GOOD" if ok else "\nSOME CHECKS FAILED")
sys.exit(0 if ok else 1)
