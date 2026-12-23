# SPDX-License-Identifier: GPL-3.0-or-later
"""Backups and restoring one (cmssync/backup.py). Needs no CMS.

1. what's in a backup, one zip per semester (plus the previous one), only when something changed
   (final backups and restoring one of several semesters: e2e_semesters.py)
2. damaged and foreign zips change nothing
3. the real app: back up, change things, restore, and the restarted app has the old state
   (opens the app's window for a moment, with temporary settings on port 8799)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import requests

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
TMP = Path(tempfile.mkdtemp())
HOME = TMP / "appdata"
os.environ["CMSSYNC_HOME"] = str(HOME)

from cmssync import store, backup  # noqa: E402
from cmssync.store import DB, Settings, save_password  # noqa: E402
from cmssync.sync import Syncer  # noqa: E402

ok = True


def check(name, cond):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + name)


def refuses(what, fn):
    try:
        fn()
    except backup.BackupError as e:
        return check(f"{what}: refused ({e})", True)
    check(f"{what}: refused", False)


SECRET = "correct-horse-battery"
root = TMP / "Semester 5"
(root / "Stats").mkdir(parents=True)
(root / "Stats" / "Sheet 1.pdf").write_bytes(b"sheet")


def day(p=None):            # pretend a day (and the ten minutes between looks) went by
    backup._looked.clear()
    if p:
        os.utime(p, (time.time() - 86400,) * 2)


# settings and a database from before semesters: they become semester 5 (number from the folder, code from the courses)
save_password("student.test", SECRET, remember=False)
HOME.mkdir(parents=True)
(HOME / "settings.json").write_text(json.dumps({
    "username": "student.test", "root_folder": str(root), "check_on_open": False, "auto_check": False, "tray_hint_shown": True, "theme": "dark",
    "courses": {"12-70": {"code": "STAT501", "name": "Statistics V", "folder": "Stats", "season_id": "70", "enabled": True}},
    "rules": {"exercise": "Sheet {n}"}, "last_sync": 5.0}))
db = DB()
backup.before_semesters()
with zipfile.ZipFile(HOME / "safety backups" / "Before semesters.zip") as z:
    raw = json.loads(z.read("settings.json"))
check("the old settings and database are kept in a zip first", raw["last_sync"] == 5.0 and "semesters" not in raw)
s = Settings()
rec = s.sem()
check("everything became Semester 5, code 70, same folder and database", (rec["number"], rec["name"], rec["cms"], rec["db"], rec["archived"]) == (5, "Semester 5", "70", "cmssync.db", False)
      and s["root_folder"] == str(root) and s["last_sync"] == 5.0 and "STAT501" in str(s["courses"]) and "courses" not in s.data)
s["last_sync"] = None
(HOME / "safety backups" / "Before semesters.zip").rename(TMP / "old format.zip")
backup.before_semesters()
check("only the first time", not (HOME / "safety backups" / "Before semesters.zip").exists())
db.upsert_item({"content_id": "1", "course_key": "12-70", "title": "Sheet 1", "category": "Exercise", "description": "", "week": "Week 1", "first_seen": 100.0, "url": "", "ext": ".pdf", "upload_ts": "", "status": "have"})
db.update_item("1", studied=5.0)
db.x("INSERT INTO annotations (content_id,sha256,data,count,updated) VALUES ('1','x','[]',3,1)")
db.x("INSERT INTO deadlines (key,course_key,title,due,kind,source) VALUES ('a','12-70','Final','2027-01-10','exam','you')")
(HOME / "running.json").write_text('{"token": "secret-token"}')
(HOME / "cmssync.log").write_text("log")

# ------------------------------------------------------------ 1. making them
check("the first one is made by itself", backup.daily(s) == "")
bdir = root / backup.DIR
current, previous = bdir / "Semester 5 backup.zip", bdir / "Semester 5 backup (previous).zip"
check("in the semester's folder, under its name", [p.name for p in bdir.iterdir()] == [current.name])
with zipfile.ZipFile(current) as z:
    names, blob = z.namelist(), b"".join(z.read(n) for n in z.namelist())
check(f"holds only the database, settings and a label ({names})", sorted(names) == ["backup.json", "cmssync.db", "settings.json"])
check("no password and no launch token inside", SECRET.encode() not in blob and b"secret-token" not in blob)
stamp = lambda p: p.stat().st_mtime_ns if p.exists() else None
day(current); was = stamp(current)
db.x("UPDATE items SET last_seen=?", (time.time(),)); s["last_sync"] = s["last_here"] = time.time()
db.x("INSERT INTO remote_sizes VALUES ('u', 1)")
check("next day, a check found nothing: no new backup", backup.daily(s) == "" and stamp(current) == was and not previous.exists())
check("Back up now says so too", backup.make(s) == {"name": current.name, "made": False} and stamp(current) == was)
day(); first = current.read_bytes()
db.update_item("1", studied=6.0)
backup.daily(s)
check("a new tick: backed up again, the one before is (previous)", stamp(current) != was and previous.read_bytes() == first)
day(); was = stamp(current); db.update_item("1", studied=7.0); backup.daily(s)
check("only once a day by itself", stamp(current) == was)
backup.make(s); db.update_item("1", studied=5.0); backup.make(s); s["rules"] = {"exercise": "Ex {n}"}; backup.make(s)
check("never more than two files", sorted(p.name for p in bdir.iterdir()) == [previous.name, current.name])
real = backup.zipfile.ZipFile.testzip
backup.zipfile.ZipFile.testzip = lambda self: "cmssync.db"
db.update_item("1", studied=8.0); good = current.read_bytes()
refuses("a write that went wrong", lambda: backup.make(s))
backup.zipfile.ZipFile.testzip = real
check("the good one is still there, and no half one", current.read_bytes() == good and len(list(bdir.iterdir())) == 2)
db.update_item("1", studied=5.0)
backup.make(s)
sy = Syncer(s, db)
sy.scan_local()
check("the backup folder is never a course folder", sy._existing_folders() == ["Stats"]
      and [Path(r["path"]).name for r in db.q("SELECT path FROM local_files")] == ["Sheet 1.pdf"])
db.x("DROP TABLE study_days"); db.update_item("1", studied=9.0)      # as an older version left it
check("a database without the newest table is backed up, and that backup opens", backup.make(s)["made"] and backup.inspect(str(current), s)["backup"]["studied"] == 1)
db.conn.executescript(store.SCHEMA); db.update_item("1", studied=5.0); backup.make(s)
mine_ = root / "My backups"; mine_.mkdir()
s["backup_folder"] = str(mine_)
backup.make(s)
check("a folder you chose gets the same file name, and isn't a course folder either", (mine_ / current.name).exists() and sy._existing_folders() == ["Stats"])
mine_.rename(root / "Backups 2"); day()
first, again = backup.daily(s), (day(), backup.daily(s))[1]
check(f"it's renamed: told once ({first}), not made again, and found next to it", first and not again and backup.errors and not mine_.exists()
      and backup.moved_folder(s) == str(root / "Backups 2"))
s["backup_folder"] = ""
db.update_item("1", studied=5.5); backup.make(s)
check("the next good one clears the message", not backup.errors and backup.last(s))

fresh = TMP / "new laptop"
os.environ["CMSSYNC_HOME"] = str(fresh)
s2, db2 = Settings(), DB()
s2["root_folder"], s2["courses"] = str(root), s["courses"]
check("while the first-run setup is open there's no backup by itself", s2.setting_up() and backup.daily(s2) == "")
s2["setup"] = "done"
s2.sem().update(name="Semester 5", number=5, cms="70")
good = current.read_bytes(), previous.read_bytes(); day(current); backup._told.clear()
told = backup.daily(s2)
check(f"new laptop, not restored yet: your backup is left alone ({told})", "earlier installation" in told and good == (current.read_bytes(), previous.read_bytes()))
check("Back up now can replace it, and then it's (previous)", backup.make(s2, force=True)["made"] and previous.read_bytes() == good[0])
for where, folder_, main in (("no main folder", "", ""), ("backup drive not there", str(TMP / "unplugged" / "x"), str(root))):
    s2["courses"] = {}; s2["backup_folder"] = folder_; s2["root_folder"] = main
    db2.x("DELETE FROM annotations")
    s2["setup"] = "login"
    safe = backup.stage(str(previous), s2)
    db2.conn.close()
    check(f"{where}: restoring works, safety backup next to the settings", backup.apply_pending() and safe == fresh / "safety backups" / backup.SAFETY
          and safe.exists() and backup.contents(fresh / "cmssync.db")["notes"] == 3)
    s2, db2 = Settings(), DB()
check("and doesn't see the first-run setup", s2["setup"] == "done")
check("a restored new laptop knows its semester, folder and rules", s2.sem_name() == "Semester 5" and s2["root_folder"] == str(root) and s2["rules"])
db2.x("DELETE FROM annotations"); backup.stage(str(TMP / "old format.zip"), s2); db2.conn.close(); backup.apply_pending()
s2 = Settings()
check("a backup from before semesters still works", s2.sem_name() == "Semester 5" and len(s2.data["semesters"]) == 1 and s2["rules"] == {"exercise": "Sheet {n}"})
os.environ["CMSSYNC_HOME"] = str(HOME)
shutil.copyfile(previous, current); os.remove(previous)
s["rules"] = {"exercise": "Sheet {n}"}; db.update_item("1", studied=5.0); backup.make(s)
today = current

# ------------------------------------------------------------ 2. bad ones
before = (HOME / "settings.json").read_bytes(), db.q("SELECT * FROM items")
bad = TMP / "bad.zip"


def zipped(**files):
    with zipfile.ZipFile(bad, "w") as z:
        for n, data in files.items():
            z.writestr(n.replace("__", "."), data)
    return str(bad)


good_db, label = zipfile.ZipFile(today).read("cmssync.db"), json.dumps({"app": "CMS Sync", "format": 1, "made": 1})
bad.write_bytes(b"not a zip")
refuses("not a zip", lambda: backup.stage(str(bad), s))
refuses("somebody else's zip", lambda: backup.stage(zipped(readme__txt="hi"), s))
refuses("a damaged database", lambda: backup.stage(zipped(backup__json=label, settings__json="{}", cmssync__db="junk" * 500), s))
refuses("damaged settings", lambda: backup.stage(zipped(backup__json=label, settings__json="[1", cmssync__db=good_db), s))
refuses("made by a newer version", lambda: backup.stage(zipped(backup__json=label.replace("1,", "99,", 1), settings__json="{}", cmssync__db=good_db), s))
refuses("a file that isn't there", lambda: backup.inspect(str(TMP / "none.zip"), s))
check("nothing changed and nothing is waiting", not backup.apply_pending() and not (HOME / "restore").exists()
      and before == ((HOME / "settings.json").read_bytes(), db.q("SELECT * FROM items")))
backup.stage(str(today), s)
(HOME / "restore" / "ready").write_text(json.dumps({"at": time.time() - 3600, "db": "cmssync.db"}))
check("a restore that never started is forgotten later", not backup.apply_pending() and not (HOME / "restore").exists())
backup.stage(str(today), s)
(HOME / "restore" / "ready").write_text(json.dumps({"at": 0, "db": "cmssync.db"})); (HOME / "restore" / "started").touch()
db.conn.close()
check("one that was cut off half way is finished", backup.apply_pending() and not (HOME / "restore").exists())
(HOME / "running.json").unlink()

# ------------------------------------------------------------ 3. the real app
app = subprocess.Popen([sys.executable, "main.py", "--tray", "--no-check", "--port", "8799"], cwd=PROJECT)


def running(other_than=None):
    for _ in range(80):
        try:
            info = json.loads((HOME / "running.json").read_text())
            if info["pid"] != other_than and requests.get(f"http://127.0.0.1:{info['port']}/", timeout=2).ok:
                return info
        except (OSError, ValueError):
            pass
        time.sleep(0.5)
    raise SystemExit("BAD the app didn't start")


def call(path, body=None):
    r = requests.request("GET" if body is None else "POST", f"http://127.0.0.1:{info['port']}/api/{path}", json=body,
                         headers={"X-Token": info["token"]}, timeout=30)
    return r.status_code, r.json()


info = running()
page = requests.get(f"http://127.0.0.1:{info['port']}/", timeout=5).text
scripts = re.findall(r'<script src="([^"]+)"', page)
check(f"the page gets every script it asks for ({len(scripts)})", scripts and all(requests.get(f"http://127.0.0.1:{info['port']}{u}", timeout=5).ok for u in scripts))
call("backup", {})                  # the start planned the file names again
code, made = call("backup", {})
check("Back up now", code == 200 and made == {"name": current.name, "made": False})
check("a course folder can't be the backup folder", call("settings", {"backup_folder": str(root / "Stats")})[0] == 400)
call("items/1/studied", {"on": False}); call("settings", {"theme": "light", "badge_days": 30})
call("settings", {"backup_folder": str(TMP / "Cloud")})
used = today.read_bytes()
seen = call("backup/inspect", {"path": str(today)})[1]
check(f"the dialog shows the backup next to now ({seen['backup']})", seen["backup"]["studied"] == 1 and seen["now"]["studied"] == 0
      and seen["backup"]["notes"] == 3 and seen["backup"]["exams"] == 1 and "Statistics V" in seen["courses"])
check("a bad zip: refused, still running", call("backup/restore", {"path": str(bad)})[0] == 400 and call("state")[0] == 200)
old = info
code, res = call("backup/restore", {"path": str(today)})
check("restore accepted", code == 200)
info = running(old["pid"])
st, item = call("state")[1], call("items")[1][0]
check(f"the app restarted by itself (port {info['port']})", info["pid"] != old["pid"] and info["port"] == 8799)
check("settings are the old ones again, also after the old copy quit", st["theme"] == "system" and st["badge_days"] == 7)
check("so are the ticks and notes", item["studied"] == 5.0 and item["notes"] == 3)
check("backups keep going where you chose last", st["backup"]["chosen"] == str(TMP / "Cloud"))
check("no CMS check was started", not st["progress"]["running"] and st["last_sync"] == s["last_sync"])
check("Activity says so", call("activity")[1][0]["action"] == "restored")
check("in one file, in your backup folder", res["safety"] == backup.SAFETY and today.read_bytes() == used)
safety = TMP / "Cloud" / res["safety"]
with zipfile.ZipFile(safety) as z:
    kept = json.loads(z.read("settings.json"))
check("what you had before is in the safety backup", kept["theme"] == "light" and backup.inspect(str(safety), Settings())["backup"]["studied"] == 0)
check("the course file wasn't touched", (root / "Stats" / "Sheet 1.pdf").read_bytes() == b"sheet")
call("quit", {})
time.sleep(4)
app.wait(10)

print("\nALL GOOD" if ok else "\nSOME CHECKS FAILED")
import gc; gc.collect()  # noqa: E702
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if ok else 1)
