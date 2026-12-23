# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end test: real Syncer against the fake CMS, in a throwaway folder."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TMP = Path(tempfile.mkdtemp())
os.environ["CMSSYNC_HOME"] = str(TMP / "appdata")

from tests.fake_cms import content_for, BASE, USER, PASS  # noqa: E402
from cmssync.store import Settings, DB, save_password  # noqa: E402
from cmssync.sync import Syncer, OLD_DIR, INBOX_DIR  # noqa: E402

root = TMP / "Semester 5"
co = root / "CSEN407"
co.mkdir(parents=True)
L1 = "/Uploads/70/61/73789/"   # find real paths from the page
import re  # noqa: E402
page = (Path(__file__).parent / "sample_course_page.htm").read_text(encoding="utf-8", errors="ignore")
from cmssync.cms import parse_items  # noqa: E402
urls = {i.cms_filename: "/Uploads/" + i.url.split("/Uploads/", 1)[1] for i in parse_items(page, "61-70")}
# 1) a file the student already has, same name
(co / "Lecture 1.pdf").write_bytes(content_for(urls["Lecture 1.pdf"]))
# 2) same file but the student named it differently
(co / "Lecture 3_with examples.pdf").write_bytes(content_for(urls["Lecture 3_with examples.pdf"]))
# 3) an OLD version under the right name (different content)
(co / "Sheet 1 Solution.pdf").write_bytes(b"old version from last year")
os.utime(co / "Sheet 1 Solution.pdf", (1700000000, 1700000000))   # dated last year, before the CMS upload
# 4) the student keeps a zip around: must be ignored by the scan
(co / "CO Content.zip").write_bytes(b"zip")

requests.post(BASE + "/_reset")   # undo re-uploads simulated by an earlier run
s = Settings()
s["username"] = USER
s["root_folder"] = str(root)
s["base_url"] = BASE
save_password(USER, PASS, remember=False)
s["rules"] = {"course_overrides": {"ENGR501": {"sheet": {"name": "Sheet {n} - {topic}", "solution": "Sheet {n} - Solution"}}}}
db = DB()
sy = Syncer(s, db)
_orig = sy._default_client


def fast_client():
    cl = _orig()
    cl.delay = 0          # no politeness pause needed against the fake CMS
    return cl


sy.client_factory = fast_client
# new courses start with auto off; this test is about downloading, so turn it on everywhere
sy.refresh_courses(fast_client())
s["courses"] = {k: {**v, "auto": True} for k, v in s["courses"].items()}

res = sy.run()
print("RUN 1:", {k: v for k, v in res.items() if k != "files"})
assert "error" not in res, res
by = {r["title"]: r for r in db.q("SELECT * FROM items ORDER BY course_key<>'61-70', course_key DESC")[::-1]}


def rel(p):
    return Path(p).relative_to(root).as_posix() if p else None   # "/" on Windows too


checks = {
    "Lecture 1": ("have", "CSEN407/Lecture 1.pdf", None),
    "Lecture 3_with examples": ("have", "CSEN407/Lecture 3_with examples.pdf", None),
    "Sheet 1 (Solution)": ("have", "CSEN407/Sheet 1 Solution.pdf", "updated"),
    "Lecture 10": ("have", "CSEN407/Lecture 10.pdf", "new"),
    "Sheet 9 (Solution)": ("have", "CSEN407/Sheet 9 Solution.pdf", "new"),
    "Milestone1_Test_Cases": ("have", "CSEN407/Project/Milestone 1 Test Cases.docx", "new"),
    "Sheet 8 - Gears and Couplings": ("have", "Power Engines/Sheet 8 - Gears and Couplings.pdf", "new"),
    "Sheet 8 Solution": ("have", "Power Engines/Sheet 8 - Solution.pdf", "new"),
    "Detailed Discussion of Sheet 8 - Problem 3": ("have", "Power Engines/Detailed Discussion of Sheet 8 - Problem 3.pdf", "new"),
    "In-Class Assignment 2": ("review", f"{INBOX_DIR}/Statistics V/In-Class Assignment 2.pdf", "new"),
}
ok = True
for t, (st, path, ch) in checks.items():
    r = by[t]
    good = r["status"] == st and rel(r["local_path"]) == path and r["change"] == ch
    ok &= good
    print(("OK  " if good else "BAD ") + f"{t:45} {r['status']:7} {rel(r['local_path'])}  change={r['change']}")
old = list((root / OLD_DIR).rglob("*"))
print("old versions:", [rel(p) for p in old if p.is_file()])
assert any("Sheet 1 Solution (until" in p.name for p in old)
assert (co / "Sheet 1 Solution.pdf").read_bytes() == content_for(urls["Sheet 1 (Solution).pdf"])
assert not (co / "Lecture 1 (2).pdf").exists(), "Lecture 1 was downloaded twice"

# second run: nothing should change
res2 = sy.run()
print("RUN 2:", {k: v for k, v in res2.items() if k != "files"})
assert res2["new"] == 0 and res2["updated"] == 0 and res2["review"] == 0

# re-upload on the CMS with new content -> replaced, old kept
oldp = urls["Lecture 10.pdf"]
newp = oldp.replace("2025-11-23T09_16_00", "2025-12-01T08_00_00")
requests.post(BASE + "/_bump", json={"old": oldp, "new": newp})
res3 = sy.run()
print("RUN 3 (after re-upload):", {k: v for k, v in res3.items() if k != "files"})
assert res3["updated"] == 1
print("what it says:", res3["text"])
assert res3["counts"] == "1 updated" and res3["text"].startswith("1 updated in CSEN407 (Lecture 10") and res["first"] and not res3["first"]
assert [db.one("SELECT title FROM items WHERE content_id=?", (i,))["title"] for i in res3["found"]] == ["Lecture 10"] and sy.progress["found"] == res3["found"]
assert res2["found"] == [] and res2["text"] == "Nothing new on the CMS", res2["text"]
assert (co / "Lecture 10.pdf").read_bytes() == content_for(newp)

# undo that replacement -> old content back, and it isn't re-applied next run
act = db.one("SELECT * FROM activity WHERE action='replaced' AND path LIKE ? ORDER BY id DESC", ("%Lecture 10.pdf",))
print("undo:", sy.action_undo(act["id"]))
assert (co / "Lecture 10.pdf").read_bytes() == content_for(oldp)
res4 = sy.run()
assert res4["updated"] == 0, res4
print("RUN 4: undone update stays undone")

# undo a download -> file gone, marked ignored, not re-downloaded
act = db.one("SELECT * FROM activity WHERE action='downloaded' AND path LIKE ?", ("%Tutorial 9.pptx",))
print("undo download:", sy.action_undo(act["id"]))
assert not (co / "Tutorial 9.pptx").exists()
res5 = sy.run()
assert db.one("SELECT status FROM items WHERE title='Tutorial 9'")["status"] == "ignored"
print("RUN 5: undone download stays gone:", {k: v for k, v in res5.items() if k != "files"})

# rename a review item and remember the rule
cid = by["In-Class Assignment 2"]["content_id"]
print("rename:", sy.action_rename(cid, "In-Class Assignment 2", "", True))
r = db.one("SELECT * FROM items WHERE content_id=?", (cid,))
assert rel(r["local_path"]) == "Statistics V/In-Class Assignment 2.pdf" and r["status"] == "have"
assert s["rules"]["custom"][0]["pattern"] == "In-Class Assignment 2"
# undo rename
act = db.one("SELECT * FROM activity WHERE action='moved' ORDER BY id DESC")
sy.action_undo(act["id"])
assert (root / INBOX_DIR / "Statistics V" / "In-Class Assignment 2.pdf").exists()
print("rename + undo OK")
assert not list((root / ".cmssync-tmp").glob("*")), "temp files left behind"
print("\nALL GOOD" if ok else "\nSOME CHECKS FAILED")
db.conn.close()      # Windows can't delete an open SQLite file
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if ok else 1)
