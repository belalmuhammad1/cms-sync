# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end test of "you moved a file" and of the automatic-check setting. No server needed.

1. a moved file is followed (same content), with one "Found moved file" entry
2. Undo forgets the new place: Missing, and still Missing after the next look
3. two identical copies: it can't know which, so Missing
4. moved into _Old versions: Missing
5. put back where it was: Have it again
6. old "check every N hours" settings become the switch plus an interval
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TMP = Path(tempfile.mkdtemp())
os.environ["CMSSYNC_HOME"] = str(TMP / "appdata")

from cmssync.store import Settings, DB, _migrate  # noqa: E402
from cmssync.sync import Syncer, sha256_file  # noqa: E402

ok = True


def check(label, cond):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label)


root = TMP / "Semester"
home = root / "Optics" / "Project" / "Milestone 0 Description.pdf"
away = root / "Optics" / "Project" / "Milestone 0" / "Milestone 0 Description.pdf"
away.parent.mkdir(parents=True)
away.write_bytes(b"the milestone" * 50)

s = Settings()
s["root_folder"] = str(root)
db = DB()
sy = Syncer(s, db)


def add(cid, path, sha):
    db.upsert_item({"content_id": cid, "course_key": "1-1", "title": "Milestone " + cid, "ext": ".pdf",
                    "status": "have", "local_path": str(path), "sha256": sha, "size": 13 * 50, "url": "u" + cid})


def item(cid="1"):
    return db.one("SELECT * FROM items WHERE content_id=?", (cid,))


def log():
    return db.q("SELECT * FROM activity WHERE action='found_moved'")


add("1", home, sha256_file(away))
print("1) moved")
res = sy.rescan()
check(f"followed to the new folder ({res})", item()["local_path"] == str(away) and item()["status"] == "have")
check("one Activity entry with old and new path",
      len(log()) == 1 and log()[0]["old_path"] == str(home) and log()[0]["path"] == str(away))
sy.rescan()
check("looking again logs nothing new", len(log()) == 1)

print("2) undo")
check("undo ok", sy.action_undo(log()[0]["id"]).get("ok"))
check("old path back, Missing, file untouched",
      item()["local_path"] == str(home) and item()["status"] == "missing" and away.exists())
sy.rescan()
check("still Missing after the next look", item()["status"] == "missing" and len(log()) == 1)
db.x("DELETE FROM activity")

print("3) two copies")
copy = root / "Optics" / "copy of milestone.pdf"
shutil.copy(away, copy)
sy.rescan()
check("Missing, nothing logged", item()["status"] == "missing" and not log())

print("4) moved into _Old versions")
copy.unlink()
(root / "_Old versions").mkdir()
away.replace(root / "_Old versions" / away.name)
sy.rescan()
check("Missing", item()["status"] == "missing" and not log())

print("5) put back")
home.write_bytes(b"the milestone" * 50)
sy.rescan()
check("Have it", item()["status"] == "have" and item()["local_path"] == str(home))

print("   without a stored fingerprint: same size and type, confirmed by content")
add("2", root / "gone.pdf", None)
home.replace(away)
db.x("DELETE FROM items WHERE content_id='1'")
sy.rescan()
check("followed", item("2")["local_path"] == str(away))

print("6) settings")
check("6 hours -> on, 6", _migrate({"check_every_hours": 6}) == {"check_every_hours": 6, "auto_check": True})
check("never -> off, 6", _migrate({"check_every_hours": 0}) == {"check_every_hours": 6, "auto_check": False})
check("an unlisted interval becomes 6", _migrate({"check_every_hours": 5})["check_every_hours"] == 6)
check("a switched-off setting stays off",
      _migrate({"auto_check": False, "check_every_hours": 12}) == {"auto_check": False, "check_every_hours": 12})
check("1.0.1's AI stays; none chosen is never an empty one", _migrate({"ai": "claude", "check_every_hours": 6, "auto_check": True})["ai_chosen"] is True
      and (lambda d: (d["ai"], d["ai_chosen"]))(_migrate({"ai": "", "check_every_hours": 6, "auto_check": True})) == ("gemini_free", False))
check("fresh install: on, every 6 h", s["auto_check"] is True and s["check_every_hours"] == 6)

db.conn.close()
shutil.rmtree(TMP, ignore_errors=True)
print("\nALL GOOD" if ok else "\nSOME CHECKS FAILED")
sys.exit(0 if ok else 1)
