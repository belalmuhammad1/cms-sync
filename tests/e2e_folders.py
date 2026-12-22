# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end test of automatic course folders, against the fake CMS (start tests/fake_cms.py 9100 first).

1. a student whose main folder already has course folders with their own names
   (like a student's own, including folders that belong to no course)
2. a new student with an empty main folder
3. two folders that look alike (decided by files), a hand-typed folder, "back to automatic"
Nothing may be created on disk while folders are being picked.
"""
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
from cmssync.cms import CMSClient  # noqa: E402
from cmssync.store import Settings, DB, save_password  # noqa: E402
from cmssync.sync import Syncer  # noqa: E402

requests.post(BASE + "/_reset")
save_password(USER, PASS, remember=False)
ok = True
heads = []


def check(label, cond):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label)


def setup(name: str, folders: dict[str, dict[str, bytes]]):
    """A fresh app (own settings + database) with a main folder containing `folders`."""
    home = TMP / name / "appdata"
    home.mkdir(parents=True)
    os.environ["CMSSYNC_HOME"] = str(home)
    root = TMP / name / "Semester 5"
    root.mkdir(parents=True)
    for folder, files in folders.items():
        (root / folder).mkdir(parents=True, exist_ok=True)
        for fn, data in files.items():
            (root / folder / fn).write_bytes(data)
    s = Settings()
    s["username"], s["root_folder"], s["base_url"] = USER, str(root), BASE
    sy = Syncer(s, DB())

    def client():
        c = CMSClient(USER, PASS, base=BASE, delay=0)
        orig = c.head_size
        c.head_size = lambda u: (heads.append(u), orig(u))[1]
        return c
    sy.client_factory = client
    return s, sy, root


def listing(root: Path):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


def folders_of(s):
    return {c["code"]: (c["folder"], c.get("folder_reason", "")) for c in s["courses"].values()}


def show(s):
    for code, (f, why) in sorted(folders_of(s).items()):
        print(f"      {code:8} {f:28} {why}")


ASTR503_L1 = "/Uploads/70/203/1/GUC_203_0_2026-11-01T10_00_00.pdf"     # the fake ASTR503 page's two files
ASTR503_L2 = "/Uploads/70/203/1/GUC_203_1_2026-11-02T10_00_00.pdf"
STAT502_SH7 = "/Uploads/70/201/1/GUC_201_2_2026-11-03T10_00_00.pdf"    # fake STAT502 "Sheet 7 (Solution)"

# ---------------------------------------------------------------- 1) folders like a student's own
print("1) existing folders with the student's own names")
s, sy, root = setup("existing", {
    "Engines & Power": {"notes.pdf": b"x" * 11},
    "CO": {"Lecture 1.pdf": b"y" * 13},
    "Telescopes": {"lec 1 stars.pdf": content_for(ASTR503_L1),     # name says nothing; the files do
                 "Orbits.pdf": content_for(ASTR503_L2), "my notes.txt": b"n" * 23},
    "Col Theory": {},
    "Stat 5": {},
    "Digital Images & Vision": {},
    "Telephone Bills": {"report.docx": b"z" * 17},
    "Old Stuff (Last Year)": {"old.pdf": b"w" * 19},
})
(root / "logo picture.png").write_bytes(b"png")
before = listing(root)
heads.clear()
sy.refresh_courses()             # what logging in / "Reload course list" does
show(s)
got = {k: v[0] for k, v in folders_of(s).items()}
check("every course found its own folder", got == {
    "ENGR501": "Engines & Power", "CSEN407": "CO", "ASTR503": "Telescopes",
    "ARTS502": "Col Theory", "STAT502": "Stat 5", "FILM504": "Digital Images & Vision"})
check("Telescopes was matched by its files", "Matched by files" in folders_of(s)["ASTR503"][1])
check("CO was found by name", folders_of(s)["CSEN407"][1] == "Found your existing folder 'CO'")
check("course names were read", s["courses"]["61-70"]["name"] == "Compiler Optimization and Program Analysis")
check(f"only the unclear course's files were sized ({len(heads)} HEAD)", len(heads) == 2)
check("nothing created, renamed or moved", listing(root) == before)
heads.clear()
sy.refresh_courses()
check("reloading again asks no sizes (cached)", len(heads) == 0)

# a normal check with auto off: files are just listed, folders still untouched
res = sy.run()
check("check with auto off downloads nothing", res.get("new") == 0 and listing(root) == before)

# ---------------------------------------------------------------- 2) new student, empty main folder
print("2) empty main folder")
s, sy, root = setup("empty", {})
heads.clear()
sy.refresh_courses()
show(s)
got = {k: v[0] for k, v in folders_of(s).items()}
check("new folders named after the courses", got == {
    "ENGR501": "Power Engines", "CSEN407": "Compiler Optimization and Program Analysis",
    "ASTR503": "Stellar Evolution", "ARTS502": "Colour Theory", "STAT502": "Statistics V",
    "FILM504": "Digital Images and Vision"})
check("reason says new folder", all(v[1] == "New folder from course name" for v in folders_of(s).values()))
check("no size requests for an empty folder", len(heads) == 0)
check("no folders created yet", listing(root) == [])
# folders appear only when something downloads
s["courses"] = {k: {**v, "auto": v["code"] == "ARTS502"} for k, v in s["courses"].items()}
sy.run()
check("folder created on first download", (root / "Colour Theory").is_dir()
      and not (root / "Power Engines").exists())

# ---------------------------------------------------------------- 3) look-alike folders, manual folder, back to auto
print("3) ambiguous folders, Change, Back to automatic")
s, sy, root = setup("ambiguous", {"Stat 5": {}, "Stats 5": {"sheet 7 sol.pdf": content_for(STAT502_SH7)}})
sy.refresh_courses()
f, why = folders_of(s)["STAT502"]
print(f"      STAT502  {f:28} {why}")
check("look-alike folders decided by files", f == "Stats 5" and "Matched by files" in why)
check("one same-size file is not enough for an unrelated course", folders_of(s)["CSEN407"][0] != "Stats 5")
# the student types a folder: it is kept on every reload
key = next(k for k, c in s["courses"].items() if c["code"] == "STAT502")
s["courses"] = {**s["courses"], key: {**s["courses"][key], "folder": "Stat 5", "folder_mode": "manual",
                                      "folder_reason": "You chose this folder"}}
sy.refresh_courses()
check("hand-typed folder survives a reload", folders_of(s)["STAT502"][0] == "Stat 5")
check("folders never shared", len({v[0].lower() for v in folders_of(s).values()}) == len(s["courses"]))
# back to automatic
s["courses"] = {**s["courses"], key: {**s["courses"][key], "folder_mode": "auto"}}
sy.assign_folders(sy.client_factory(), [key])
check("back to automatic picks again", folders_of(s)["STAT502"][0] == "Stats 5")
# older settings (before this feature): folder == code means automatic, anything else was typed
s2 = {**s["courses"]}
for k in s2:
    s2[k] = {kk: vv for kk, vv in s2[k].items() if kk not in ("folder_mode", "folder_reason")}
    s2[k]["folder"] = s2[k]["code"]
s2[key]["folder"] = "My Stats"
s["courses"] = s2
sy.refresh_courses()
check("old settings: typed folder kept, code folder re-picked",
      folders_of(s)["STAT502"][0] == "My Stats" and folders_of(s)["ARTS502"][0] == "Colour Theory")

print("\nALL GOOD" if ok else "\nSOME CHECKS FAILED")
import gc; gc.collect()   # close the SQLite files so Windows can delete them  # noqa: E702
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if ok else 1)
