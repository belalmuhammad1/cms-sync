# SPDX-License-Identifier: GPL-3.0-or-later
"""A made-up semester for the pictures in README.md: invented courses, invented PDFs drawn here, a temporary folder.
It never opens your own settings, database, password or files, and never asks the CMS.

    .venv\\Scripts\\python tools\\make_demo_semester.py --pictures docs     make it, take the pictures, delete it again
    .venv\\Scripts\\python tools\\make_demo_semester.py --keep D:\\demo      make it in a new folder and leave it there
"""
import argparse
import math
import os
import shutil
import sys
import tempfile
import threading
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# key: (code, name, folder, what the lectures are about)
COURSES = {
    "1-900": ("ROBO1", "Intro to Robotics", "Robotics", ["What a robot is", "Wheels and turning", "Arms and joints", "Sensors", "Finding the way", "Keeping balance", "Grippers", "Robots together"]),
    "2-900": ("WAVE1", "Signals Basics", "Signals", ["What a signal is", "Waves", "Adding waves", "Noise", "Filters", "Sampling"]),
    "3-900": ("TREE1", "Data Structures 101", "Data Structures", ["Lists", "Stacks", "Queues", "Trees", "Searching a tree"]),
}


# ---------------------------------------------------------------- PDFs, drawn with a few lines of code

class Pdf:
    """Pages with text, lines and circles; measures are points from the top left corner."""

    def __init__(self, width=640, height=440):
        self.w, self.h, self.pages = width, height, []

    def page(self):
        self.pages.append([])
        return self

    def _add(self, x):
        self.pages[-1].append(x)

    def text(self, x, y, text, size=14, font="F1", colour=(0, 0, 0)):
        safe = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        self._add(f"{colour[0]} {colour[1]} {colour[2]} rg BT /{font} {size} Tf {x} {self.h - y} Td ({safe}) Tj ET")

    def path(self, points, colour=(0.15, 0.35, 0.65), width=2):
        go = " ".join(f"{x:.1f} {self.h - y:.1f} {'l' if i else 'm'}" for i, (x, y) in enumerate(points))
        self._add(f"{colour[0]} {colour[1]} {colour[2]} RG {width} w {go} S")

    def circle(self, x, y, r, **how):
        self.path([(x + r * math.cos(a / 20 * math.pi), y + r * math.sin(a / 20 * math.pi)) for a in range(41)], **how)

    def bytes(self) -> bytes:
        objs = ["<</Type/Catalog/Pages 2 0 R>>", "", *(f"<</Type/Font/Subtype/Type1/BaseFont/{f}/Encoding/WinAnsiEncoding>>" for f in ("Helvetica", "Helvetica-Bold", "Times-Italic"))]
        kids = []
        for page in self.pages:
            body = "\n".join(page)
            objs.append(f"<</Length {len(body.encode('cp1252'))}>>stream\n{body}\nendstream")
            objs.append(f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 {self.w} {self.h}]/Resources<</Font<</F1 3 0 R/F2 4 0 R/F3 5 0 R>>>>/Contents {len(objs)} 0 R>>")
            kids.append(f"{len(objs)} 0 R")
        objs[1] = f"<</Type/Pages/Kids[{' '.join(kids)}]/Count {len(kids)}>>"
        out, at = b"%PDF-1.4\n", []
        for i, o in enumerate(objs, 1):
            at.append(len(out))
            out += f"{i} 0 obj{o}endobj\n".encode("cp1252")
        start = len(out)
        out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{a:010} 00000 n \n".encode() for a in at)
        return out + f"trailer<</Size {len(objs) + 1}/Root 1 0 R>>\nstartxref\n{start}\n%%EOF".encode()


def drawing(p: Pdf, course: str, x: int, y: int, n: int = 3):
    grey = (0.45, 0.45, 0.45)
    if course == "1-900" and n not in (3, 7):   # a robot on wheels that looks at a wall
        p.path([(x - 40, y + 120), (x + 190, y + 120)], colour=grey)
        p.path([(x - 20, y + 95), (x - 20, y + 45), (x + 60, y + 45), (x + 60, y + 95), (x - 20, y + 95), (x - 20, y + 80)], width=4)
        for a in (0, 40):
            p.circle(x + a, y + 107, 12, colour=(0.3, 0.3, 0.3), width=4)
        p.circle(x + 60, y + 60, 6, colour=(0.75, 0.2, 0.15), width=3)
        p.path([(x + 180, y + 10), (x + 180, y + 120)], colour=grey, width=6)
        for a in range(74, 170, 16):
            p.path([(x + a, y + 60), (x + a + 8, y + 60)], colour=(0.75, 0.2, 0.15))
    elif course == "1-900":                     # an arm with two joints
        p.path([(x, y + 110), (x + 60, y + 40), (x + 140, y + 20)], width=6)
        for a, b in ((x, y + 110), (x + 60, y + 40)):
            p.circle(a, b, 8, colour=(0.75, 0.2, 0.15), width=3)
        p.path([(x - 40, y + 120), (x + 160, y + 120)], colour=grey)
        p.text(x + 12, y + 70, "a", 13, "F3"); p.text(x + 100, y + 18, "b", 13, "F3")
    elif course == "2-900":                     # a wave
        p.path([(x - 20, y + 65), (x + 180, y + 65)], colour=grey, width=1)
        p.path([(x - 20 + t, y + 65 - 45 * math.sin(t / 15)) for t in range(0, 200, 3)])
    else:                                       # a tree
        dots = {(80, 10): "8", (30, 60): "3", (130, 60): "12", (5, 110): "1", (55, 110): "5"}
        for a, b in (((80, 10), (30, 60)), ((80, 10), (130, 60)), ((30, 60), (5, 110)), ((30, 60), (55, 110))):
            p.path([(x + a[0], y + a[1] + 14), (x + b[0], y + b[1] - 14)], colour=grey, width=1)
        for (a, b), n in dots.items():
            p.circle(x + a, y + b, 14); p.text(x + a - 4 * len(n), y + b + 5, n, 12)


# what each lecture says on its second page: three sentences and a rule
LECTURES = {
    "1-900": [
        (["A robot looks, decides and moves. Then it starts again.", "Without a decision it's only a machine.", "The loop runs many times in a second."], "look > decide > move"),
        (["Two wheels are enough to go anywhere.", "One wheel faster than the other makes a curve.", "Opposite directions turn the robot on the spot."], "way = turns x wheel"),
        (["Each joint adds one angle to the arm.", "Two joints reach every point inside a circle.", "Long arms reach far, short arms are strong."], "reach = a + b"),
        (["A sensor turns light, sound or touch into a number.", "The number jumps a little, even when nothing moves.", "A sensor is never exact. Measure twice and take the average."], "mean = (a + b) / 2"),
        (["A map is a grid of free and blocked squares.", "The shortest way isn't always the fastest one.", "Trust the map more than one sensor, and correct it with the average error."], "cost = steps + turns"),
        (["A robot falls when its weight leaves its feet.", "Small corrections early are better than big ones late.", "The lower the weight, the calmer the robot."], "push = tilt x gain"),
        (["Two fingers hold a box, three hold a ball.", "Too much force breaks an egg, too little drops it.", "Soft fingers forgive a bad guess."], "hold = force x grip"),
        (["Many small robots can carry one big thing.", "They share where they are, not everything they see.", "If one stops, the others close the gap."], "speed = slowest robot"),
    ],
    "2-900": [
        (["A signal is a value that changes with time.", "Your voice, a heartbeat and the tide are signals.", "Draw time to the right and the value upwards."], "x = value at time t"),
        (["A wave repeats itself after one period.", "High notes have short periods.", "Loud notes have tall waves."], "f = 1 / T"),
        (["Two waves in step make a taller one.", "Two waves out of step can cancel each other.", "Every sound is a sum of simple waves."], "sum = x + y"),
        (["Noise is everything you didn't want to measure.", "It goes up as often as it goes down.", "So the average of ten sensor values is calmer than one."], "error = 1 / root of n"),
        (["A filter lets some waves pass and stops others.", "Slow changes pass, quick ones stay outside.", "Every filter is also a little late."], "out = old + part of new"),
        (["A computer looks at a wave only now and then.", "Look at least twice in every period.", "Too few looks show a wave that isn't there."], "looks > 2 x f"),
    ],
    "3-900": [
        (["A list keeps things in order.", "Adding at the end is quick.", "Adding in front moves everything else."], "last = length - 1"),
        (["A stack works like a pile of plates.", "The last one in is the first one out.", "Undo buttons are stacks."], "top = newest"),
        (["A queue is fair: first come, first served.", "Printers and ticket desks use one.", "Two ends are enough, the middle can wait."], "next = oldest"),
        (["A tree starts at one root and branches down.", "Every branch is a smaller tree.", "Folders on your disk are a tree."], "edges = dots - 1"),
        (["Smaller values go left, bigger ones go right.", "Each step down leaves about half to look at.", "A tree that leans to one side is only a list."], "steps = levels"),
    ],
}


def foot(p: Pdf, left: str, n: int, of: int):
    p.path([(40, p.h - 40), (p.w - 40, p.h - 40)], colour=(0.8, 0.8, 0.8), width=1)
    p.text(40, p.h - 22, left, 10, colour=(0.4, 0.4, 0.4)); p.text(p.w - 70, p.h - 22, f"{n} / {of}", 10, colour=(0.4, 0.4, 0.4))


def lecture(course: str, n: int, topic: str) -> bytes:
    p, (facts, formula) = Pdf(), LECTURES[course][n - 1]
    name = COURSES[course][1]
    p.page(); p.text(40, 70, f"Lecture {n}: {topic}", 26, "F2"); p.text(40, 100, name, 14, colour=(0.4, 0.4, 0.4))
    for i, x in enumerate(("The idea in one picture", "A rule to remember", "Try it yourself")):
        p.text(60, 150 + i * 28, f"{i + 1}.  {x}", 16)
    drawing(p, course, 400, 200, n); foot(p, name, 1, 3)
    p.page(); p.text(40, 65, topic, 22, "F2")
    for i, x in enumerate(facts):
        p.text(40, 110 + i * 30, x, 15)
    p.text(40, 240, "The rule:", 15); p.text(130, 240, formula, 20, "F3"); drawing(p, course, 400, 230, n); foot(p, name, 2, 3)
    p.page(); p.text(40, 65, "Try it yourself", 22, "F2"); p.text(40, 110, f"Explain “{topic.lower()}” to a friend in two sentences.", 15)
    p.text(40, 140, "Then draw it without looking at the picture.", 15); foot(p, name, 3, 3)
    return p.bytes()


def sheet(course: str, n: int, topic: str, solved: bool) -> bytes:
    p, a, b = Pdf(560, 640), 2 + n, 1 + n
    name = COURSES[course][1]
    p.page(); p.text(40, 65, f"Sheet {n}{' Solution' if solved else ''}", 24, "F2"); p.text(40, 92, f"{name}: {topic}", 13, colour=(0.4, 0.4, 0.4))
    tasks = [(f"1.  An arm has two parts, a = {a} and b = {b}. How far does it reach?", f"reach = a + b = {a} + {b} = {a + b}"),
             ("2.  Both parts point up. Where is the hand?", f"Straight above the foot, {a + b} high."),
             ("3.  The second part folds back. How far is the hand now?", f"a - b = {a} - {b} = {a - b}")]
    for i, (task, answer) in enumerate(tasks):
        y = 140 + i * 85
        p.text(40, y, task, 13.5)
        if solved:
            p.text(62, y + 30, answer, 16, "F3", (0.1, 0.4, 0.2))
        else:
            p.path([(62, y + 42), (480, y + 42)], colour=(0.8, 0.8, 0.8), width=1)
    drawing(p, course, 200, 420)
    foot(p, name, 1, 1)
    return p.bytes()


# ---------------------------------------------------------------- the semester in the app

def make(folder: Path):
    """The app's data and the files, both inside `folder`. Returns the app's server module."""
    os.environ["APPDATA"], os.environ["CMSSYNC_HOME"] = str(folder / "AppData"), str(folder / "AppData" / "CMSSync")    # before the app is loaded
    from cmssync import server, store, version
    if folder not in store.app_dir().parents:
        raise SystemExit("This isn't the temporary folder. Stopped, nothing was changed.")
    s, db, _ = server.semesters.get("")
    root, now = folder / "Semester 1", time.time()
    server._logged_in = lambda: True            # no login, no password, no CMS
    s["base_url"] = "http://127.0.0.1:9"
    s["setup"], s["username"], s["display_name"], s["seen_version"], s["theme"] = "done", "demo.student", "Sam", version.VERSION, "dark"
    s["root_folder"], s["last_sync"], s["help_closed"] = str(root), now - 120, list(server.HELP_PAGES)
    s["auto_check"] = s["check_on_open"] = s["backup_auto"] = False
    s.sem().update(number=1, name="Semester 1", cms="900")
    s["courses"] = {k: {"code": c, "name": n, "folder": f, "folder_mode": "manual"} for k, (c, n, f, _) in COURSES.items()}

    def add(cid, course, title, week, data=None, studied=False, age=20):
        f = root / COURSES[course][2] / f"{title}.pdf"
        if data:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
        db.x("INSERT INTO items (content_id,course_key,title,category,week,ext,status,local_path,upload_ts,first_seen,studied,plan_name) VALUES (?,?,?,'',?,'.pdf',?,?,?,?,?,?)",
             (cid, course, title, f"Week {week}", "have" if data else "pending_new", str(f) if data else "", (date.today() - timedelta(age)).isoformat(), now - age * 86400, now if studied else None, title))
    for c, (_, _, _, topics) in COURSES.items():
        k = c[0]
        for w, t in enumerate(topics, 1):
            age = 62 - w * 7
            add(f"{k}l{w}", c, f"Lecture {w}", w, lecture(c, w, t), w < len(topics) - 1, age)
            if c == "1-900" and w < len(topics):
                add(f"{k}s{w}", c, f"Sheet {w}", w, sheet(c, w, t, False), w < 5, age - 1)
                add(f"{k}x{w}", c, f"Sheet {w} Solution", w, sheet(c, w, t, True), False, age - 3)
    add("new1", "1-900", "Sheet 8", 8, age=1); add("new2", "1-900", "Project description", 8, age=1); add("new3", "2-900", "Lecture 7", 7, age=1)
    for key, c, title, days, kind in (("a", "1-900", "Quiz 2", 9, "exam"), ("b", "2-900", "Final Exam", 30, "exam"), ("c", "3-900", "Mini project", 5, "deadline")):
        db.x("INSERT INTO deadlines (key,course_key,title,due,text,kind,source,created) VALUES (?,?,?,?,'',?,'you',?)", (key, c, title, (date.today() + timedelta(days)).isoformat(), kind, now))
    return server


# ---------------------------------------------------------------- the pictures

def pictures(server, out: Path):
    import uvicorn
    from cmssync import search
    from tests.edge import Page
    reader = search.Watcher(server.semesters)
    reader.start()
    srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(0.05)
    p = Page(f"http://127.0.0.1:{srv.servers[0].sockets[0].getsockname()[1]}/")

    def size(w, h):
        p.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1.4, mobile=False)

    # the temporary folder's path has the Windows user in it: every redraw shows a made-up one instead, also after the page asks the app again
    p.js(r"window.realHeader = renderHeader; renderHeader = (...a) => { S.root_folder = 'D:\\Uni\\Semester 1'; return realHeader(...a); }; 0")

    def private():
        return p.js(f"(t => [{str(ROOT.anchor + 'Users')!r}, '\\\\Users\\\\', 'AppData', {Path.home().name!r}].some(x => t.includes(x)))(document.body.innerText)")

    def shot(name):
        p.js("document.querySelector('#toast').classList.remove('show'); renderHeader()")
        time.sleep(0.6)
        before = private()
        p.shot(out / name)
        if before or private():
            (out / name).unlink()
            raise SystemExit(f"{name} would show a real folder path. Not saved.")
        print("wrote", out / name)

    def mouse(kind, x, y, buttons=0):
        p.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left" if kind != "mouseMoved" or buttons else "none", buttons=buttons, clickCount=1 if kind != "mouseMoved" else 0)

    def drag(points):
        mouse("mouseMoved", *points[0]); mouse("mousePressed", *points[0], 1)
        for x in points[1:]:
            mouse("mouseMoved", *x, 1); time.sleep(0.02)
        mouse("mouseReleased", *points[-1]); time.sleep(0.4)

    def line(words, page=2):                    # where these words are on the screen
        p.until(f"[...document.querySelectorAll('.page[data-page-number=\"{page}\"] .textLayer span')].some(x => x.textContent.includes({words!r}))")
        return p.js(f"(r => [r.left, r.top, r.right, r.bottom])([...document.querySelectorAll('.page[data-page-number=\"{page}\"] .textLayer span')].find(x => x.textContent.includes({words!r})).getBoundingClientRect())")

    p.js("document.body.classList.add('app');")
    size(1200, 760); p.js("showTab('home')"); shot("home.png")

    p.js("openCourse('1-900')"); p.js("showFile('1l4')"); p.until("V?.ready && V.id==='1l4'"); time.sleep(1)
    p.js("setFull(true)"); time.sleep(1.5); p.js("V.viewer.currentPageNumber = 2"); time.sleep(1.5)
    p.js("setTool('highlight')"); time.sleep(0.6)
    x, y, x2, y2 = line("A sensor is never exact")
    drag([(x + 2 + (x2 - x - 4) * i / 12, (y + y2) / 2) for i in range(13)])
    p.js("setTool('pen')"); time.sleep(0.6)
    x, y, x2, y2 = line("mean = (a + b)")
    mx, my, rx, ry = (x + x2) / 2, (y + y2) / 2, (x2 - x) * 0.62, (y2 - y) * 1.1
    drag([(mx + rx * math.cos(a / 16 * math.pi), my + ry * math.sin(a / 16 * math.pi)) for a in range(-8, 26)])
    p.js("setTool('text')"); time.sleep(0.6)
    at = (x - 60, y2 + 60)
    mouse("mouseMoved", *at); mouse("mousePressed", *at, 1); mouse("mouseReleased", *at); time.sleep(0.5)
    p.call("Input.insertText", text="Ask about this in the tutorial!"); time.sleep(0.4)
    p.js("finishNote(V)"); p.js("noteTool && setTool(noteTool)"); time.sleep(0.5); p.js("V.ui.unselectAll()"); time.sleep(1)
    n = p.js("[...V.loaded].map(k => JSON.parse(pageNotes(V, k)).length).reduce((a, b) => a + b, 0)")
    print("notes on the page:", n)
    mouse("mouseMoved", 5, 5); shot("annotate.png")
    p.js("setFull(false)"); time.sleep(3)                                  # the notes are saved; opened again, none is selected
    p.js("showFile('1l2')"); p.until("V?.ready && V.id==='1l2'"); p.js("showFile('1l4')"); p.until("V?.ready && V.id==='1l4'"); time.sleep(2.5); shot("files.png")

    p.js("openPreview('1s3','1x3')"); time.sleep(3); p.js("setFull(true)"); size(1200, 760); time.sleep(2); shot("side-by-side.png")

    p.js("setFull(false); showTab('search')")
    end = time.time() + 60
    while time.time() < end and search.status(server.settings, server.db)["waiting"]:
        time.sleep(0.3)
    p.js("(i => { i.value='sensor average'; i.dispatchEvent(new Event('input', {bubbles:true})); })(document.querySelector('#sqBox'))")
    p.until("document.querySelectorAll('[data-pages]').length > 1"); shot("search.png")
    p.js("openHit(S.semester.id, '1l5', 2)"); p.until("V?.ready && V.id==='1l5'"); p.js("setFull(true)"); time.sleep(3); shot("search-open.png")
    p.js("setFull(false); S.help_closed = ['toolbox']; S.exports.ai = 'claude'; openToolbox('1-900')"); p.until("document.querySelector('#tbx-zip')?.innerText"); p.js("S.exports.folder = 'D:\\\\Uni\\\\Exports'; drawMake(); $('main').scrollTop = 330"); shot("export.png")
    errors = p.errors
    p.close(); reader.stop(); srv.should_exit = True
    if errors or n != 3:
        print("Look at the pictures:", errors or f"{n} notes instead of 3")
        return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pictures", metavar="FOLDER", help="save the README pictures there")
    ap.add_argument("--keep", metavar="NEW_FOLDER", help="make the semester in this new folder and leave it there")
    a = ap.parse_args()
    if not a.pictures and not a.keep:
        ap.error("choose --pictures or --keep")
    if a.keep and Path(a.keep).exists():
        ap.error(f"{a.keep} exists already. Choose a new folder.")
    folder = Path(a.keep).resolve() if a.keep else Path(tempfile.mkdtemp(prefix="demo-")).resolve()
    server, code = make(folder), 0
    if a.pictures:
        code = pictures(server, Path(a.pictures).resolve())
    if a.keep:
        print("made", folder)
    else:
        server.db.conn.close()
        shutil.rmtree(folder, ignore_errors=True)
    sys.stdout.flush()
    os._exit(code)


if __name__ == "__main__":
    main()
