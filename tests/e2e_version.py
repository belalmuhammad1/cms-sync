# SPDX-License-Identifier: GPL-3.0-or-later
"""The version, "What's new", and the logo and icons in the page. Runs on its own: no CMS, temp folders."""
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
os.environ["CMSSYNC_HOME"] = tempfile.mkdtemp()

import requests  # noqa: E402
import uvicorn  # noqa: E402

from cmssync import backup, server, shortcuts, version  # noqa: E402

ok = True


def check(label, cond):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label)


srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=8796, log_level="warning"))
threading.Thread(target=srv.run, daemon=True).start()
while not srv.started:
    time.sleep(0.05)


class web:
    get = staticmethod(lambda p: requests.get("http://127.0.0.1:8796" + p, headers={"X-Token": server.TOKEN}, timeout=10))
    post = staticmethod(lambda p: requests.post("http://127.0.0.1:8796" + p, json={}, headers={"X-Token": server.TOKEN}, timeout=10))


s = server.settings
state = lambda: web.get("/api/state").json()

print("1) CHANGELOG.md")
all_ = version.changes()
check(f"the version at the top is the app's version ({version.VERSION})", all_ and all_[0]["version"] == version.VERSION)
check("newest first, each with a date and bullets", [c["version"] for c in all_] == sorted((c["version"] for c in all_), key=version.number, reverse=True)
      and all(c["date"] and c["groups"] and all(g["items"] for g in c["groups"]) for c in all_))
check("the exe gets it", 'CHANGELOG.md;.' in (PROJECT / "build.bat").read_text())
built = [re.search(r"-m PyInstaller (.*?main\.py)", (PROJECT / f).read_text(encoding="utf-8"), re.S)[1].replace("^", " ").split() for f in ("build.bat", ".github/workflows/build.yml")]
check("GitHub builds it with the same settings as build.bat", len(built[0]) > 20 and built[0] == built[1])

print("2) shown once per version")
check("someone new sees no What's new", state()["whats_new"] is False)
s["username"] = "student.test"
st = state()
check("someone who used the app before does", st["whats_new"] is True and st["version"] == version.VERSION)
check("it stays until it's closed", state()["whats_new"] is True and web.get("/api/changelog").json()["unseen"] == [c["version"] for c in all_])
web.post("/api/changelog/seen")
check("closed: not again", state()["whats_new"] is False and web.get("/api/changelog").json()["changes"] == all_)
real, version.FILE = version.FILE, Path(os.environ["CMSSYNC_HOME"]) / "log.md"
version.FILE.write_text("# x\n\n## 1.10.0 (2027-02-01)\n- Ten\n\n## 1.9.0 (2027-01-01)\n### Files\n- Nine\n\n## 1.0.0 (2026-12-22)\n- One\n", encoding="utf-8")
version.VERSION, was = "1.10.0", version.VERSION
check("a later version shows every version you skipped, 1.10 after 1.9", version.unseen("1.0.0") == ["1.10.0", "1.9.0"] and version.unseen("1.9.0") == ["1.10.0"] and version.unseen("1.10.0") == [])
check("an older app doesn't announce newer ones", version.unseen("2.0") == [])
version.FILE.write_text("## 1.1.0 (2027-02-01)\n- New\n\n## 1.1.0-beta.1 — test version (2027-01-01)\n- Test\n\n## 1.0.1 (2026-12-22)\n- One\n", encoding="utf-8")
version.VERSION = "1.1.0"
check("a test version comes before its final one, so testers see What's new again", version.unseen("1.1.0-beta.1") == ["1.1.0"] and version.unseen("1.0.1") == ["1.1.0", "1.1.0-beta.1"])
version.FILE = Path("nowhere.md")
check("no file: no dialog, no crash", version.unseen("") == [] and version.changes() == [])
version.FILE, version.VERSION = real, was
check("reading it isn't a reason for a new backup", "seen_version" in backup.CHANGES_ANYWAY)

print("3) logo and icons")
page = web.get("/").text
code = page + "".join(web.get(u).text for u in re.findall(r'<script src="([^"]+)"', page))
have = set(re.findall(r'<symbol id="i-([^"]+)"', page))
used = set(re.findall(r'href="#i-([a-z0-9-]+)"', code)) | set(re.findall(r'\bicon\("([a-z0-9-]+)"', code))
check(f"every icon is in the page itself ({len(used)} used)", used and used <= have and "/icons.svg" not in code)
pics = set(re.findall(r'(?:src|href)="(/[\w./-]+\.(?:svg|png|ico))"', page))
check(f"every picture the page asks for is there ({len(pics)})", len(pics) >= 5 and all(web.get(p).status_code == 200 for p in pics))
check("the title bar has the S, the sync arrows are only in the tray", "icon-mini" not in code and page.count("/brand/mark.svg") == 1 and page.count("/brand/mark-dark.svg") == 1)
check("nothing else is given out", web.get("/brand/secret.svg").status_code == 404 and web.get("/logo.svg").status_code == 404)
full = [(server.STATIC / "brand" / f"logo-full{d}.svg").read_text(encoding="utf-8") for d in ("", "-dark")]
check("the full logo's text is outlines", all("<text" not in x and "font" not in x and x.count("<path") == 9 for x in full))
from PIL import Image  # noqa: E402
sizes = {n for n, _ in Image.open(server.STATIC / "icon.ico").info["sizes"]}
check(f"icon.ico has 16 to 256 px ({sorted(sizes)})", {16, 24, 32, 48, 256} <= sizes and Path(shortcuts.target()[3]).name == "icon.ico")

print("4) the page's scripts")
import collections  # noqa: E402
static = Path(__file__).resolve().parent.parent / "cmssync" / "static"
page = (static / "index.html").read_text(encoding="utf-8")
used = re.findall(r'<script src="/(\w+\.js)">', page)
code = [(static / n).read_text(encoding="utf-8") for n in used] + re.findall(r"<script>(.*?)</script>", page, re.S)
top = collections.Counter(n for c in code for n in {m for m in re.findall(r"^(?:async )?(?:function|let|const|class) +([\w$]+)", c, re.M)})
check(f"no name is used by two of the {len(code)} scripts (that would stop the page)", len(used) > 8 and not [n for n, k in top.items() if k > 1])

print("5) errors in plain words, and a log without whole paths")
import io  # noqa: E402
import requests  # noqa: E402
from cmssync.errors import Log, Refused, plain  # noqa: E402
locked = PermissionError(13, "Permission denied", r"C:\Users\Some One\Uni\Lecture 1.pdf")
said = [plain(e) for e in (locked, requests.ConnectionError("HTTPSConnectionPool(host='x')"), KeyError("cid"), OSError(28, "No space left"), Refused("Choose your main folder first."))]
check(f"no paths, class names or technical words: {said}", "“Lecture 1.pdf”" in said[0] and not any(re.search(r"Error|Users|Pool|Errno|cid", x) for x in said) and said[3] == "The disk is full." and said[4] == "Choose your main folder first.")
log = Log(io.StringIO())
print(f'[x] {locked} File "C:\\Users\\Some One\\app\\main.py", line 3, at http://127.0.0.1:1/a', file=log)
check(f"the log keeps file names, not folders: {log.getvalue().strip()}", all(x in log.getvalue() for x in ("Lecture 1.pdf", "main.py\", line 3", "http://127.0.0.1:1/a")) and not re.search("Some One|Users", log.getvalue()))

print("\nALL GOOD" if ok else "\nSOME CHECKS FAILED")
sys.stdout.flush()
os._exit(0 if ok else 1)
