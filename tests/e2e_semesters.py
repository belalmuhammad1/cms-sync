# SPDX-License-Identifier: GPL-3.0-or-later
"""Semesters, and a main folder that was renamed or moved. Starts its own fake CMS on port 9101.

1. the CMS starts listing a new semester: found, asked, started, the old one archived
2. two semesters side by side: nothing gets mixed, the archive is read-only, checks are for the active one
3. backups per semester, restoring one of them, the full archive zip, rename, delete, activate
4. the folder is renamed while the app runs, during a check, and before a start (the real program, port 8798)
"""
import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

import requests
import uvicorn

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
TMP = Path(tempfile.mkdtemp()).resolve()
HOME = TMP / "appdata"
os.environ["CMSSYNC_HOME"] = str(HOME)
os.environ["FAKE_CMS_PORT"] = "9101"

from tests.fake_cms import BASE, USER, PASS  # noqa: E402
fake = subprocess.Popen([sys.executable, str(PROJECT / "tests" / "fake_cms.py")])
app = None


@atexit.register
def stop():             # also when a test crashes: python.exe in .venv starts the real one, so take the tree
    for p in (fake, app):
        if p and p.poll() is None:
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)


from cmssync import backup, office, server  # noqa: E402
from cmssync.cms import CMSClient  # noqa: E402
from cmssync.store import Settings, save_password  # noqa: E402

first_init = CMSClient.__init__


def no_waiting(self, *a, **kw):         # the pretend CMS doesn't need the polite pauses
    first_init(self, *a, **kw)
    self.delay = 0


CMSClient.__init__ = no_waiting
server.settings["setup"] = "done"
ok = True


def check(name, cond):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + name)


def rename(old, new):
    """Windows refuses while a file in the folder is still being closed (just read by the app, or by a virus scanner)."""
    for left in range(50, -1, -1):
        try:
            return old.rename(new)
        except PermissionError:
            if not left:
                raise
            time.sleep(0.1)


def finish():
    stop()
    shutil.rmtree(TMP, ignore_errors=True)
    print("\nALL GOOD" if ok else "\nSOME CHECKS FAILED")
    sys.stdout.flush()
    os._exit(0 if ok else 1)


for _ in range(60):
    try:
        requests.post(BASE + "/_reset", timeout=1); break
    except requests.RequestException:
        time.sleep(0.25)
cms = lambda what: requests.post(f"{BASE}/_seasons/{what}")
asked = lambda: requests.get(BASE + "/_log").json()
srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=8797, log_level="warning"))
threading.Thread(target=srv.run, daemon=True).start()
while not srv.started:
    time.sleep(0.05)
where = {"port": 8797, "token": server.TOKEN}


def call(path, body=None, sem=""):
    r = requests.request("GET" if body is None else "POST", f"http://127.0.0.1:{where['port']}/api/{path}", json=body,
                         headers={"X-Token": where["token"], "X-Semester": sem}, timeout=60)
    return r.status_code, r.json() if "json" in r.headers.get("content-type", "") else r.content


def wait():
    time.sleep(0.3)
    for _ in range(100):
        if not call("state")[1]["progress"]["running"]:
            break
        time.sleep(0.2)
    return call("state")[1]["progress"]


def run(sem=""):
    call("check", {}, sem)
    return wait()


tree = lambda p: sorted(str(x.relative_to(p)) for x in p.rglob("*") if x.is_file() and backup.DIR not in x.parts)
five, six = TMP / "Semester 5", TMP / "Semester 6"
save_password(USER, PASS, remember=False)
s = server.settings
s["username"], s["base_url"], s["auto_check"], s["check_on_open"], s["tray_hint_shown"] = USER, BASE, False, False, True

sys.stdout.reconfigure(line_buffering=True)
print("1) a new semester")
code, st = call("state")
check("first run: the number isn't known", st["semester"]["number"] is None and len(st["semesters"]) == 1)
call("settings", {"root_folder": str(five)})
run()
st = call("state")[1]
check("the first check learns the CMS code", st["semester"]["cms"] == "70" and st["new_semester"] is None)
check("the app asks for the number; it's saved with a name", call("semesters/1", {"number": 5, "name": "Semester 5"})[0] == 200 and call("state")[1]["semester"]["name"] == "Semester 5")
items5 = call("items")[1]
ids = [i["content_id"] for i in items5 if i["course_key"] != "61-70"]
call("bulk", {"ids": ids, "picked": True}); wait()
have5 = [i for i in call("items")[1] if i["local_path"]]
cid = next(i["content_id"] for i in have5 if i["title"].startswith("Sheet 8 -"))
call(f"items/{cid}/studied", {"on": True})
call(f"items/{cid}/notes", {"sha": "a" * 64, "pages": {"0": [{"x": 1}]}})
call("deadlines", {"title": "Final", "due": "2027-01-10", "course_key": "202-70", "kind": "exam"})
files5 = tree(five)
cms("70,71"); asked()
run()
st, log = call("state")[1], asked()
new = st["new_semester"]
check(f"found: code 71, its courses, filled in as Semester 6 ({new and new['folder']})", new and new["cms"] == "71" and new["number"] == 6 and new["name"] == "Semester 6"
      and new["folder"] == str(six) and new["courses"] == ["ENGR601", "ASTR603"] and not new["hidden"])
check("its courses didn't get into Semester 5, and weren't read", not any(k.endswith("-71") for k in st["courses"]) and not any(x.endswith("-71") for x in log))
call("semesters/later", {})
run()
check("Not now: quiet, also after another check, but still in Settings", call("state")[1]["new_semester"]["hidden"])
for bad, why in (({"number": 6, "name": "Semester 5", "folder": str(six)}, "a name that's taken"), ({"number": 6, "name": "Semester 6", "folder": str(five / "x")}, "a folder inside the old one"),
                 ({"number": 0, "name": "Semester 6", "folder": str(six)}, "no number"), ({"number": 6, "name": "Semester 6", "folder": "Semester 6"}, "half a path")):
    code, r = call("semesters/start", bad)
    check(f"refused: {why} ({r.get('detail') or r.get('error')})", code == 400 and call("state")[1]["semester"]["number"] == 5)
(six / "Power stuff").mkdir(parents=True); shutil.rmtree(six)
code, r = call("semesters/start", {"number": 6, "name": "Semester 6", "folder": str(six)})
st = call("state")[1]
check("started: Semester 6 is active and empty, Semester 5 archived", code == 200 and st["semester"]["name"] == "Semester 6" and not call("items")[1] and not call("activity")[1] and not call("deadlines")[1]
      and [(x["name"], x["archived"]) for x in st["semesters"]] == [("Semester 6", False), ("Semester 5", True)] and st["new_semester"] is None)
check("its courses are there, Auto off", sorted(c["code"] for c in st["courses"].values()) == ["ASTR603", "ENGR601"] and not any(c["auto"] for c in st["courses"].values()))
final = five / backup.DIR / "Semester 5 final backup.zip"
check("the old one's backup is final", final.exists() and not (final.parent / "Semester 5 backup.zip").exists())
asked(); p = run()
check("a check reads only the new courses and makes no folder", not p["error"] and not six.exists() and all(x.endswith("-71") for x in asked()))
items6 = call("items")[1]
check("their files are waiting", len(items6) == 6 and all(i["status"] in ("pending_new", "ignored") for i in items6))
one = next(i for i in items6 if i["title"] == "Lecture 1")
call(f"items/{one['content_id']}/download", {})
check("the first download makes the folder", six.is_dir() and len(tree(six)) == 1 and tree(five) == files5)

print([i["title"] for i in items6]) if not ok else None
print("2) side by side")
old = call("state", sem="1")[1]
check("Semester 5 opens as it was", old["semester"]["archived"] and old["root_folder"] == str(five) and len(call("items", sem="1")[1]) == len(items5)
      and any(d["title"] == "Final" for d in call("deadlines", sem="1")[1]) and call("activity", sem="1")[1])
check("its files can be read, only through Semester 5", call(f"items/{cid}/file", sem="1")[0] == 200 and call(f"items/{cid}/file")[0] == 404)
for path, body in (("check", {}), ("rescan", {}), (f"items/{cid}/ignore", {}), (f"items/{cid}/rename", {"name": "x"}), (f"items/{cid}/download", {}), ("bulk", {"ids": [cid]}),
                   ("courses", {}), ("courses/refresh", {}), ("deadlines", {"title": "x"}), (f"undo/{call('activity', sem='1')[1][-1]['id']}", {})):
    code, r = call(path, body, "1")
    check(f"archived: no {path.split('/')[-1] if 'items' in path else path.split('/')[0]}", code == 409)
check("nothing changed by trying", tree(five) == files5)
other = next(i["content_id"] for i in have5 if i["content_id"] != cid)
check("archived: ticks and notes still work", call(f"items/{other}/studied", {"on": True}, "1")[0] == 200 and call(f"items/{other}/notes", {"sha": "b" * 64, "pages": {"0": [{"x": 2}]}}, "1")[0] == 200
      and next(i for i in call("items", sem="1")[1] if i["content_id"] == other)["notes"] == 1)
call("check", {}); mixed = [call("state", sem="1")[1]["root_folder"], call("state")[1]["root_folder"], len(call("items", sem="1")[1])]; wait()
check("looking at the archive during a check mixes nothing", mixed == [str(five), str(six), len(items5)] and len(call("items")[1]) == 6)
call("rules", {"rules": {"custom": [{"course": "ENGR601", "match": "exact", "pattern": "Lab 7", "name": "Lab seven", "folder": "", "action": "save"}]}}, "1")
check("rules are shared, and an archive isn't renamed by them", next(i for i in call("items")[1] if i["title"] == "Lab 7")["plan_name"] == "Lab seven"
      and next(i for i in call("items", sem="1")[1] if i["title"] == "Lab 7")["plan_name"] != "Lab seven")
requests.post(BASE + "/_bump", json={"old": f'content{ids[0]}"', "new": f'content{ids[0]}9"'})
requests.post(BASE + "/_bump", json={"old": f"GUC_{ids[0][:3]}_{ids[0][3:]}_", "new": f"GUC_late_{ids[0]}_"})
asked()
code, r = call("semesters/1/late", {}); p = wait()
late = [i for i in call("items", sem="1")[1] if i["content_id"] == ids[0] + "9"]
check("Check once more: finds a late upload, downloads nothing", code == 200 and not p["error"] and late and late[0]["status"] == "pending_new" and tree(five) == files5 and not any(x.endswith("-71") for x in asked()))
check("that one can be downloaded, others can't", call(f"items/{late[0]['content_id']}/download", {}, "1")[0] == 200 and call(f"items/{ids[1]}/download", {}, "1")[0] == 409)
cms("71"); run()
code, r = call("semesters/1/late", {}); p = wait()
check(f"not listed by the CMS any more: says so ({p['error']})", "doesn't list" in p["error"] and not next(x for x in call("state")[1]["semesters"] if x["id"] == "1")["on_cms"])

print("3) backups, archive zip, changes")
frozen = final.read_bytes(); os.utime(final, (time.time() - 90000,) * 2)
backup._looked.clear(); backup.daily_all(server.semesters.settings)
later = final.parent / "Semester 5 backup.zip"
check("the final backup is never written again; notes added later go beside it", final.read_bytes() == frozen and later.exists() and (six / backup.DIR / "Semester 6 backup.zip").exists())
was = later.stat().st_mtime_ns
os.utime(later, (time.time() - 90000,) * 2); backup._looked.clear(); call("settings", {"badge_days": 9}); backup.daily_all(server.semesters.settings)
check("a shared setting isn't a change in the archive", not (final.parent / "Semester 5 backup (previous).zip").exists())
plan = call("semesters/1/archive-zip")[1]
check(f"full archive zip: size first ({plan['files']} files, {plan['size']} bytes)", plan["files"] == len(tree(five)) and plan["path"] == str(TMP / "Semester 5 archive.zip") and plan["free"] > 0)
call("semesters/1/archive-zip", {})
while call("state")[1]["archive_job"]["running"]:
    time.sleep(0.05)
with zipfile.ZipFile(plan["path"]) as z:
    inside = [n.replace("/", os.sep) for n in z.namelist()]
check("it has every file and the data; the folder is unchanged", sorted(n for n in inside if backup.DIR not in n) == tree(five) and f"{backup.DIR}{os.sep}{later.name}" in inside)
check("a second one never replaces it", call("semesters/1/archive-zip")[1]["path"].endswith("Semester 5 archive (2).zip"))
seen = call("backup/inspect", {"path": str(final)})[1]
check("restoring the old semester: only that one", seen["semester"] == "Semester 5" and seen["known"] and not seen["shared"])
real_quit, server._start_again = server.quit_app, lambda port: None
server.quit_app = lambda: None
backup.stage(str(final), server.settings)
pend = json.loads((HOME / "restore" / "settings.json").read_text(encoding="utf-8"))
check("Semester 6, its settings and rules aren't touched", pend["active"] == "2" and pend["semesters"]["2"]["name"] == "Semester 6" and pend["badge_days"] == 9 and pend["semesters"]["1"]["archived"]
      and json.loads((HOME / "restore" / "ready").read_text())["db"] == "cmssync.db" and (five / backup.DIR / backup.SAFETY).exists())
backup.cancel()
call("semesters/1", {"number": 5, "name": "Winter 26"})
check("renamed: so are its backups", (final.parent / "Winter 26 final backup.zip").exists() and not final.exists() and call("state", sem="1")[1]["semester"]["name"] == "Winter 26")
check("the active one can't be deleted", call("semesters/2/delete", {})[0] == 400)
check("make active: they swap", call("semesters/1/archive", {"on": False})[0] == 200 and [(x["id"], x["active"], x["archived"]) for x in call("state")[1]["semesters"]] == [("1", True, False), ("2", False, True)])
check("outside a request (tray, timers) the app follows", server.settings["root_folder"] == str(five) and server.syncer.settings["root_folder"] == str(five))
before6 = tree(six)
check("deleted from the app, not from the disk", call("semesters/2/delete", {})[0] == 200 and len(call("state")[1]["semesters"]) == 1 and tree(six) == before6 and (HOME / "cmssync-2.db").exists())
cms("70,71"); run()
call("semesters/start", {"number": 6, "name": "Semester 6", "folder": str(TMP / "Six")})
check("started again: it doesn't get the deleted one's data", server.settings.sem()["db"] != "cmssync-2.db" and not call("items")[1])
call("semesters/1/archive", {"on": False}); call("semesters/2/delete", {})
check("a second final backup gets its own name", (final.parent / "Winter 26 final backup (2).zip").exists())
cms("70"); requests.post(BASE + "/_reset"); run()

print("4) a renamed or moved folder")
sem = lambda: call("state")[1]
deck = next(i for i in call("items")[1] if i["local_path"])
cache = office.cached_pdf(Path(deck["local_path"])); cache.parent.mkdir(exist_ok=True); cache.write_bytes(b"%PDF preview")
is_office, office.is_office = office.is_office, lambda p: True
files = tree(five); n = len([i for i in call("items")[1] if i["local_path"]])
moved = TMP / "Sem 5"
rename(five, moved)
check("noticed while running", sem()["folder_gone"])
asked(); code, r = call("check", {})
check(f"no check ({r.get('error')})", code == 409 and "rename or move" in r["error"] and not asked())
waiting = next(i["content_id"] for i in call("items")[1] if i["status"] == "pending_new")
code2 = call(f"items/{waiting}/download", {})[0], call("bulk", {"ids": [waiting], "picked": True})[0], call("rescan", {})[0]
res = server.syncer.run(), server.syncer.start_bulk([waiting], True) and server.syncer.run_bulk([waiting], True)
for sp in ("root", "old", "inbox"):
    call("open", {"special": sp})
call("settings", {"root_folder": str(five)}); backup._looked.clear(); backup.daily_all(server.semesters.settings)
check("no download, by any way, and the folder isn't made again", code2 == (409, 409, 409) and res[0].get("error") and not five.exists() and not asked())
check("nothing is called missing", sum(1 for i in call("items")[1] if i["local_path"] and i["status"] == "have") >= n - 1)
(TMP / "Another").mkdir(); (TMP / "Another" / "x.pdf").write_bytes(b"x")
check("found by itself next to the old place", call("semesters/1/moved")[1]["path"] == str(moved))
code, r = call("semesters/1/folder", {"path": str(TMP / "Another"), "what": "relink"})
check(f"a different folder is refused ({r.get('detail')})", code == 400 and sem()["root_folder"] == str(five))
for up, how in ((TMP, "the folder around it"), (TMP.parent, "one two levels up")):
    if up == TMP.parent:            # its own two levels: not the whole temp folder
        up = TMP / "Outer"; (up / "Inner").mkdir(parents=True); rename(moved, up / "Inner" / "Sem 5"); there = up / "Inner" / "Sem 5"
    else:
        there = moved
    counted = call("semesters/1/folder", {"path": str(up), "what": "count"})[1]
    code, r = call("semesters/1/folder", {"path": str(up), "what": "relink"})
    check(f"picked {how}: the right one is offered, nothing is relinked ({r.get('detail')})", counted["better"] == str(there) and code == 400 and sem()["root_folder"] == str(five))
rename(there, moved)
inside = next(p for p in moved.iterdir() if p.is_dir() and p.name == "Stellar Evolution"); (moved / "Archive").mkdir(); rename(inside, moved / "Archive" / inside.name)
r = call("semesters/1/folder", {"path": str(moved), "what": "count"})[1]
check(f"a course folder moved inside it still counts ({r['found']} of {r['total']})", r["found"] == r["total"] == n and not r["better"])
(moved / "Archive" / inside.name).rename(inside)
os.remove(next(moved.rglob("Lecture 15.pdf")))
code, r = call("semesters/1/folder", {"path": str(moved), "what": "count"})
check(f"Found {r['found']} of {r['total']} files", r["total"] == n and r["found"] == n - 1 and sem()["root_folder"] == str(five))
s["backup_folder"] = str(five / "Bk"); (moved / "Bk").mkdir()
code, r = call("semesters/1/folder", {"path": str(moved), "what": "relink"})
st, items = sem(), call("items")[1]
check("relinked: folder, files and backup folder", code == 200 and not st["folder_gone"] and st["root_folder"] == str(moved) and st["backup"]["chosen"] == str(moved / "Bk")
      and all(i["local_path"].startswith(str(moved)) for i in items if i["local_path"]))
check("the deleted file is missing, the rest is there", [i["title"] for i in items if i["status"] == "missing"] == ["Lecture 15"]
      and all(os.path.exists(i["local_path"]) for i in items if i["local_path"] and i["status"] != "missing"))
check("notes, ticks and the preview copy came along", next(i for i in items if i["content_id"] == cid)["studied"] and call(f"items/{cid}/file")[0] == 200
      and office.cached_pdf(Path(next(i["local_path"] for i in items if i["content_id"] == deck["content_id"]))).read_bytes() == b"%PDF preview")
s["backup_folder"] = ""
act = next(a for a in call("activity")[1] if a["action"] == "relinked")
check("in Activity, with Undo", act["can_undo"] and act["old_path"] == str(five) and "of" in act["detail"])
rename(moved, five)
check("Undo goes back to the old name", call(f"undo/{act['id']}", {})[1].get("ok") and sem()["root_folder"] == str(five) and not sem()["folder_gone"] and call(f"items/{cid}/file")[0] == 200)
office.is_office = is_office

rename(five, moved)                                        # a chosen new empty folder
code, r = call("semesters/1/folder", {"path": str(TMP / "Fresh"), "what": "new"})
items = call("items")[1]
check("a different folder: all files wait again, ticks stay, nothing is made or changed on disk", code == 200 and not (TMP / "Fresh").exists() and not any(i["local_path"] for i in items)
      and next(i for i in items if i["content_id"] == cid)["studied"] and tree(moved) == [f for f in files if "Lecture 15" not in f] and not sem()["folder_gone"])
call("settings", {"root_folder": str(moved)}); run()
check("back to the old files: recognised again", sum(1 for i in call("items")[1] if i["status"] == "have") >= n - 3)

real = CMSClient.course_page                              # renamed in the middle of a check
def renames(self, course):
    if moved.exists():
        rename(moved, TMP / "Mid")
    return real(self, course)
CMSClient.course_page = renames
p = run()
CMSClient.course_page = real
check(f"renamed during a check: it stops ({p['error']})", "wasn't found" in p["error"] and not moved.exists() and not any(i["status"] in ("error",) for i in call("items")[1]))

print("   ... and before a start (the real program)")
s["browser"] = "app"
app = subprocess.Popen([sys.executable, "main.py", "--tray", "--no-check", "--port", "8798"], cwd=PROJECT)
for _ in range(60):
    try:
        info = json.loads((HOME / "running.json").read_text())
        requests.get(f"http://127.0.0.1:{info['port']}/", timeout=2); break
    except (OSError, ValueError):
        time.sleep(0.5)
where.update(info)
time.sleep(2)
st = sem()
check("after a start: noticed, nothing made", st["folder_gone"] and not moved.exists() and call("semesters/1/moved")[1]["path"] == str(TMP / "Mid"))
page = requests.get(f"http://127.0.0.1:{info['port']}/", timeout=5).text
check("relinked there too", call("semesters/1/folder", {"path": str(TMP / "Mid"), "what": "relink"})[0] == 200 and not sem()["folder_gone"]
      and all(i["local_path"].startswith(str(TMP / "Mid")) for i in call("items")[1] if i["local_path"] and i["status"] == "have"))
check("no old folder came back", not five.exists() and not moved.exists())
call("quit", {})
app.wait(15)
finish()
