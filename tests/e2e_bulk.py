# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end test of bulk download. Runs on its own: a pretend CMS client, no server, temp folders.

1. only "Waiting" files are taken (not "Needs review", not files you have)
2. every file gets its own Activity entry, plus one batch entry
3. Cancel: finished files stay, the rest stay Waiting
4. a check can't run during a bulk download
5. a file that fails stays Waiting and the others still download
6. "Undo whole batch" puts everything back, including an update you took
7. "Needs review" files: Download, Looks fine, Rename, Save and download, and the bulk tick box
8. a ticked mix of Waiting, "Needs review" and missing files is one batch with one Undo
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TMP = Path(tempfile.mkdtemp())
os.environ["CMSSYNC_HOME"] = str(TMP / "appdata")

from cmssync.cms import Course  # noqa: E402
from cmssync.store import Settings, DB  # noqa: E402
from cmssync.sync import Syncer  # noqa: E402

ok = True
BASE = "http://cms.test"
TITLES = ["Lecture 1", "Lecture 2", "Lecture 3", "Lecture 4", "Sheet 1", "Something odd", "bonus", "Graph paper"]


def check(label, cond):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label)


def url(n: int) -> str:
    return f"{BASE}/Uploads/70/1/1/GUC_1{n:02d}_2026-11-0{n + 1}T10_00_00.pdf"


def data(u: str) -> bytes:
    return u.encode() * (20 + int(u.split("GUC_1")[1][:2]))


def page() -> str:
    cards = "".join(
        f'<div class="card-body"><div id="content1{n:02d}"><strong>{n + 1} - {t}</strong> ({"Lecture slides" if t[:5] in ("Lectu", "Sheet") else ""})</div>'
        f'<div>d</div><div><a class="btn contentbtn" data-contentid="1{n:02d}" href="{url(n)}">Download</a></div></div>'
        for n, t in enumerate(TITLES))
    return (f'<html><body><span id="x_LabelCourseName">(|AAA1|) Testing (1)</span>'
            f'<div class="card mb-5 weeksdata"><p>Week 1: t</p>{cards}</div></body></html>')


class FakeClient:
    base = BASE
    fail: set = set()
    after_download = None

    def courses(self):
        return [Course("1", "1", "AAA1")]

    def course_page(self, course):
        return page()

    def head_size(self, u):
        return len(data(u))

    def download(self, u, dest):
        if u in FakeClient.fail:
            raise OSError("connection dropped")
        Path(dest).write_bytes(data(u))
        if FakeClient.after_download:
            FakeClient.after_download()


root = TMP / "Semester"
(root / "Testing").mkdir(parents=True)
old_sheet = root / "Testing" / "Sheet 1.pdf"
old_sheet.write_bytes(b"last year's sheet")
os.utime(old_sheet, (1700000000, 1700000000))       # older than the CMS upload: an update

s = Settings()
s["username"], s["root_folder"], s["base_url"] = "student.test", str(root), BASE
s["courses"] = {"1-1": {"code": "AAA1", "name": "Testing", "folder": "Testing", "folder_mode": "manual",
                        "enabled": True, "auto": False, "cms_id": "1", "season_id": "1"}}
db = DB()
sy = Syncer(s, db)
sy.client_factory = FakeClient


def files():
    return sorted(str(p.relative_to(root).as_posix()) for p in root.rglob("*")
                  if p.is_file() and ".cmssync-tmp" not in p.parts)


def status(title):
    return db.one("SELECT status FROM items WHERE title=?", (title,))["status"]


def cid(title):
    return db.one("SELECT content_id FROM items WHERE title=?", (title,))["content_id"]


def bulk(*titles, picked=False):
    res = sy.start_bulk([cid(t) for t in titles], picked)
    return res if "error" in res else sy.run_bulk(res["ids"], picked)


sy.run()
every = [t for t in TITLES]

print("1) what counts as waiting")
waiting = sorted(r["title"] for r in db.q("SELECT * FROM items") if sy.is_waiting(r))
check(f"lectures and the update, not the odd one ({waiting})",
      waiting == ["Lecture 1", "Lecture 2", "Lecture 3", "Lecture 4", "Sheet 1"])

print("2) cancel after the first file")
FakeClient.after_download = sy.cancel.set
res = bulk("Lecture 1", "Lecture 2", "Lecture 3")
FakeClient.after_download = None
check(f"one downloaded, cancelled ({res})", res["new"] == 1 and res["cancelled"])
check("the other two are still Waiting", status("Lecture 2") == status("Lecture 3") == "pending_new")
check("lock is free again", not sy.lock.locked() and not sy.progress["running"])

print("3) a check during a bulk download")
seen = {}
FakeClient.after_download = lambda: seen.update(run=sy.run(), kind=sy.progress["kind"], running=sy.progress["running"])
bulk("Lecture 2")
FakeClient.after_download = None
check(f"the check is refused as busy ({seen.get('run')})", seen["run"].get("busy"))
check("the download's progress was not overwritten", seen["kind"] == "download" and seen["running"])

print("4) one file fails")
FakeClient.fail = {url(2)}
res = bulk("Lecture 3", "Lecture 4", "Sheet 1", "Something odd")
FakeClient.fail = set()
check(f"the others still download ({res})", res["new"] == 1 and res["updated"] == 1 and res["errors"] == 1)
check("the failed one stays Waiting with its error",
      status("Lecture 3") == "pending_new" and db.one("SELECT error FROM items WHERE title='Lecture 3'")["error"])
check("'Needs review' was not downloaded", "Testing/Something odd.pdf" not in files() and status("Something odd") == "pending_new")
check("old sheet kept in _Old versions", any(f.startswith("_Old versions/Testing/Sheet 1 (until") for f in files()))

print("5) Activity and Undo whole batch")
batch = db.q("SELECT * FROM activity WHERE action='batch' ORDER BY id DESC")[0]
kids = db.q("SELECT * FROM activity WHERE run_id=? AND action<>'batch'", (batch["run_id"],))
check(f"two file entries + one batch entry ({batch['detail']})", len(kids) == 2 and batch["detail"].startswith("2 files"))
check("three batch entries in total", db.one("SELECT COUNT(*) AS n FROM activity WHERE action='batch'")["n"] == 3)
r = sy.action_undo(batch["id"])
check(f"undo batch ok ({r})", r.get("ok"))
check("Lecture 4 is gone and the old sheet is back",
      "Testing/Lecture 4.pdf" not in files() and old_sheet.read_bytes() == b"last year's sheet")
check("earlier batches are untouched", {"Testing/Lecture 1.pdf", "Testing/Lecture 2.pdf"} <= set(files()))
check("a second undo says there is nothing to do", sy.action_undo(batch["id"]).get("error"))

print("6) nothing to do")
check("only finished files asked: refused, lock free",
      "error" in bulk("Lecture 1") and not sy.lock.locked())

print("7) files that need review")
odd = "_Inbox/Testing/Something odd.pdf"
last = lambda action: db.one("SELECT * FROM activity WHERE action=? ORDER BY id DESC", (action,))
r = sy.action_accept(cid("Something odd"))
check("Looks fine is refused before it is downloaded", r.get("error") and status("Something odd") == "pending_new")
sy.action_download(cid("Something odd"))
check("Download puts it in _Inbox, still Needs review", odd in files() and status("Something odd") == "review")
sy.run()
check("still Needs review after the next check", status("Something odd") == "review")
sy.action_accept(cid("Something odd"))
check("Looks fine: Have it (not New), same place", status("Something odd") == "have" and odd in files()
      and not db.one("SELECT change FROM items WHERE title='Something odd'")["change"])
sy.run()
check("still Have it after the next check", status("Something odd") == "have" and odd in files())
r = sy.action_undo(last("accepted")["id"])
check("undo Looks fine: Needs review again", r.get("ok") and status("Something odd") == "review")
sy.action_rename(cid("Something odd"), "Odd one", "Extra", False)
check("Rename files it in the course folder: Have it",
      status("Something odd") == "have" and "Testing/Extra/Odd one.pdf" in files() and odd not in files())
r = sy.action_undo(last("moved")["id"])
check("undo the rename: back in _Inbox, Needs review", r.get("ok") and odd in files() and status("Something odd") == "review")

res = bulk("bonus")
check("bulk without the tick box leaves it out", "error" in res and status("bonus") == "pending_new" and not sy.lock.locked())
res = bulk("Lecture 3", "bonus", picked=True)
check(f"bulk with the tick box takes both ({res})", res["new"] == 2 and status("Lecture 3") == "have"
      and status("bonus") == "review" and "_Inbox/Testing/bonus.pdf" in files())
r = sy.action_undo(last("batch")["id"])
check("undo the batch removes both", r.get("ok") and not {"Testing/Lecture 3.pdf", "_Inbox/Testing/bonus.pdf"} & set(files()))

sy.action_rename(cid("Graph paper"), "Log paper", "", False)
check("Save on a file you don't have yet makes it Waiting",
      sy.is_waiting(db.one("SELECT * FROM items WHERE title='Graph paper'")))
sy.action_download(cid("Graph paper"))
check("Save and download: in the course folder with your name, Have it",
      "Testing/Log paper.pdf" in files() and status("Graph paper") == "have")

print("8) a mix of ticked files")
for t in ("Lecture 3", "bonus"):
    sy.action_ignore(cid(t), False)                 # the undo above ignored them: want them again
(root / "Testing" / "Lecture 1.pdf").unlink()
sy.run()
check("deleted file is missing", status("Lecture 1") == "missing")
check("missing files are not 'all waiting'", "error" in bulk("Lecture 1") and not sy.lock.locked())
n = db.one("SELECT COUNT(*) AS n FROM activity WHERE action='batch'")["n"]
res = bulk("Lecture 1", "Lecture 3", "bonus", picked=True)
want = {"Testing/Lecture 1.pdf", "Testing/Lecture 3.pdf", "_Inbox/Testing/bonus.pdf"}
check(f"all three downloaded ({res})", res["new"] == 3 and want <= set(files()))
check("statuses: have, have, review", [status(t) for t in ("Lecture 1", "Lecture 3", "bonus")] == ["have", "have", "review"])
check("one batch entry", db.one("SELECT COUNT(*) AS n FROM activity WHERE action='batch'")["n"] == n + 1)
r = sy.action_undo(last("batch")["id"])
check("one undo removes all three", r.get("ok") and not want & set(files()))

db.conn.close()
shutil.rmtree(TMP, ignore_errors=True)
print("\nALL GOOD" if ok else "\nSOME CHECKS FAILED")
sys.exit(0 if ok else 1)
