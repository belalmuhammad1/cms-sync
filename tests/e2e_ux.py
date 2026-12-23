# SPDX-License-Identifier: GPL-3.0-or-later
"""The dashboard's look and feel (version 1.1.0), in a hidden Edge window with a made-up semester. No CMS, temp folders.

1. messages: errors stay longer and can be closed, Undo works, a failed check can be tried again
2. Files: filters, the row's menu, the list next to a preview
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

import keyring
import keyring.backend

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]


class Ring(keyring.backend.KeyringBackend):         # never the real Credential Manager
    priority, kept = 1, {}

    def set_password(self, a, b, c):
        self.kept[a, b] = c

    def get_password(self, a, b):
        return self.kept.get((a, b))

    def delete_password(self, a, b):
        self.kept.pop((a, b), None)


keyring.set_keyring(Ring())
import make_demo_semester  # noqa: E402

TMP = Path(tempfile.mkdtemp())
server = make_demo_semester.make(TMP)
import uvicorn  # noqa: E402
from cmssync import office, paths, store  # noqa: E402
from tests.edge import Page  # noqa: E402

assert store.app_dir().is_relative_to(TMP)
opened = []
os.startfile = lambda *a, **k: opened.append(a)
paths.reveal = lambda p: opened.append(p)
office.can_convert = lambda p: False
sem, db, sy = server.semesters.get("")
ok = True


def check(label, cond, more=""):
    global ok
    ok &= bool(cond)
    print(("OK  " if cond else "BAD ") + label + ("" if cond else f"  {more}"))


srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, log_level="error"))
threading.Thread(target=srv.run, daemon=True).start()
while not srv.started:
    time.sleep(0.05)
P = Page(f"http://127.0.0.1:{srv.servers[0].sockets[0].getsockname()[1]}/", 1280, 720)
js = P.js
P.until("S && ITEMS.length")
js("suOffered = true; closeModals(); 0")
one = db.one("SELECT * FROM items WHERE status='have' ORDER BY content_id")
wait_ = db.one("SELECT * FROM items WHERE status='pending_new' ORDER BY content_id")

try:
    print("1) messages")
    js("toast('Saved'); 0")
    check("a normal message has no button", js("!document.querySelector('#toast button') && document.querySelector('#toast')._ms === 3500"))
    js("toast('⚠ It broke'); 0")
    check("a problem stays longer, is red and can be closed", js("(t => t._ms === 8000 && t.classList.contains('bad') && t.getAttribute('role') === 'alert')(document.querySelector('#toast'))"))
    js("document.querySelector('#toast .xbtn').click(); 0")
    check("closed", not js("document.querySelector('#toast').classList.contains('show')"))
    js("dlOpen = true; openCourse(DL[0].course_key); 0")
    n = js("DL.length")
    js("deleteDeadline(DL[0].id); 0")
    P.until(f"DL.length === {n - 1} && document.querySelector('#toast .link')")
    js("document.querySelector('#toast .link').click(); 0")
    P.until(f"DL.length === {n}")
    check("Undo brings the deadline back", True)
    sy.progress.update(running=False, kind="", error="The CMS didn't answer.")
    js("api('state').then(s => { S = {...S, ...s}; renderHeader(); }); 0")
    up = lambda: js("(t => t.classList.contains('show') && t.classList.contains('bad') && t.innerText)(document.querySelector('#toast'))")
    P.until("S.progress.error")
    js("toastEnd(); renderHeader(); 0")
    P.until("document.querySelector('#toast').matches('.show.bad')")
    check("a failed check: a red message with Try again", "didn't answer" in (up() or "") and js("document.querySelector('#toast .checktoo').innerText") == "Try again")
    check("it stays until you close it", js("document.querySelector('#toast')._stay") is True)
    js("toast('Saved'); 0")
    check("another message goes first", not up())
    js("toastEnd(); renderHeader(); 0")
    P.until("document.querySelector('#toast').matches('.show.bad')")
    check("then it's back", bool(up()))
    js("document.querySelector('#toast .xbtn').click(); renderHeader(); 0")
    check("closed, and it stays closed", not up())
    sy.progress["error"] = ""

    print("1b) what a check found")
    from cmssync import desktop, found
    f = lambda c, t, k="new", note="": {"id": t, "course": c, "title": t, "kind": k, "note": note}
    names = {"a": "Robotics", "b": "Signals", "c": "Maths", "d": "Lab"}
    check("the sentence", found.say([f("a", "Sheet 1"), f("a", "Sheet 2"), f("b", "Lecture 3", "updated", "now 32 pages, was 28")], names) ==
          "2 new in Robotics, 1 updated in Signals (Lecture 3: now 32 pages, was 28)")
    check("many courses, review and errors", found.say([f("a", "1"), f("a", "2"), f("a", "3", "updated"), f("b", "4"), f("c", "5"), f("d", "6")], names, 1, 2) ==
          "2 new and 1 updated in Robotics, 1 new in Signals (4), 1 new in Maths (5), 1 more in other courses. 1 needs review. 2 couldn't be downloaded")
    began = time.time()
    a, b = TMP / "now.pdf", TMP / "was.pdf"
    a.write_bytes(make_demo_semester.lecture("3-900", 5, "Lists"))
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter()
    w.add_page(PdfReader(a).pages[0])
    w.write(b)
    it = db.one("SELECT content_id, course_key, status, change, changed_at FROM items WHERE status='have' AND first_seen<?", (began,))
    db.x("UPDATE items SET change='updated', changed_at=? WHERE content_id=?", (began + 1, it["content_id"]))
    n = db.log("replaced", it["content_id"], str(a), str(b), "x", "uxrun")
    got = found.collect(db, began, "uxrun")
    check("only what changed since the check began, with its pages counted", [g["id"] for g in got] == [it["content_id"]] and got[0]["note"] == f"now {len(PdfReader(a).pages)} pages, was 1", got)
    db.x("UPDATE items SET change=?, changed_at=? WHERE content_id=?", (it["change"], it["changed_at"], it["content_id"]))
    db.x("DELETE FROM activity WHERE id=?", (n,))
    import pystray
    from PIL import Image
    from pystray._util import win32
    tray, went = desktop.DesktopApp.__new__(desktop.DesktopApp), []
    tray.icon, tray._popup_go, tray.show = pystray.Icon("test", Image.new("RGBA", (16, 16))), "found", lambda go="": went.append(go)
    tray._popup_clicks()
    tray.icon._message_handlers[win32.WM_NOTIFY](0, desktop.NIN_BALLOONUSERCLICK)
    time.sleep(0.2)
    check("a click on the Windows pop-up opens the app on those files", went == ["found"], went)
    two = db.q("SELECT content_id, title, course_key FROM items WHERE status='have' LIMIT 2")
    one_c = two[0]["course_key"]
    sy.progress.update(running=True, kind="check", step="Checking Robotics…", done=1, total=3, error="", summary=None)
    js("api('state').then(s => { S = {...S, ...s}; wasRunning = true; renderHeader(); }); 0")
    P.until("document.querySelector('#progStep').innerText.includes('Checking Robotics')")
    check("while it runs: the course it reads, and a bar", js("document.querySelector('#prog').offsetParent !== null && parseInt(document.querySelector('#progBar').style.width)") == 33)
    sy.progress.update(running=False, step="", found=[two[0]["content_id"]], summary={"new": 0, "updated": 1, "review": 0, "same": 0, "errors": 0, "fresh": 0, "first": False,
                       "found": [two[0]["content_id"]], "counts": "1 updated", "text": "1 updated in <b>Robotics</b> (Lecture 3: now 32 pages, was 28)"})
    P.until("document.querySelector('#toast .link')?.innerText === 'Show'")
    check("then what it found, as plain text", "now 32 pages, was 28" in js("document.querySelector('#toast').innerText") and js("!document.querySelector('#toast b')"))
    js("document.querySelector('#toast .link').click(); 0")
    P.until("tab === 'files' && fStatus === 'found'")
    check("Show: exactly those files, in their course", js("shownIds.join()") == two[0]["content_id"] and js("fCourse") == one_c, js("shownIds"))
    js("filt('status', 'all'); 0")
    check("the filter goes away again", js("!document.querySelector('[data-f=\"s:found\"]')"))
    P.go(js("location.origin") + "/?again#found")
    P.until("fStatus === 'found'")
    check("the pop-up opens a browser on them too", js("shownIds.join()") == two[0]["content_id"] and js("location.hash") == "")
    sy.progress.update(found=[], summary=None)
    js("suOffered = true; fStatus = 'all'; 0")

    print("2) Files")
    js("dlOpen = false; fCourse = 'all'; showTab('files'); 0")
    P.until("document.querySelector('#filesTable tr[data-id]')")
    chips = js("[...document.querySelectorAll('[data-f^=\"s:\"]')].map(x => x.dataset.f.slice(2))")
    counts = js("Object.fromEntries(STATUS_FILTERS.map(([k]) => [k, ITEMS.filter(i => inFilter(i, k)).length]))")
    check("only the usual filters, and those with files", all(k in ("all", "new", "updated", "waiting", "unstudied") or counts[k] for k in chips) and {"all", "new", "updated", "waiting", "unstudied"} <= set(chips), chips)
    js("(b => { b.focus(); b.click(); })(document.querySelector('[data-f=\"s:waiting\"]')); 0")
    check("a filter is a button, and keeps the focus", js("document.activeElement.dataset.f === 's:waiting' && document.activeElement.getAttribute('aria-pressed') === 'true'"))
    check("it filters", js("shownIds.length") == counts["waiting"])
    js(f"fStatus = 'all'; openCourse('{one['course_key']}'); 0")
    check("one course: its name isn't on every row", js("!document.querySelector('#filesTable tr[data-id] .ctag')"))
    row = f"document.querySelector('tr[data-id=\"{one['content_id']}\"]')"
    check("no path in the row, but in the name's tooltip", js(f"!{row}.querySelector('.path') && {row}.querySelector('.ft').title.includes('In your folder: ')"))
    js(f"{row}.scrollIntoView({{block: 'center'}}); 0")
    time.sleep(0.3)
    spot = js(f"(r => [r.left + 60, r.top + r.height / 2])({row}.getBoundingClientRect())")
    def click(n):
        for t in ("mousePressed", "mouseReleased"):
            P.call("Input.dispatchMouseEvent", type=t, x=spot[0], y=spot[1], button="left", clickCount=n)
    click(1)
    P.until("V?.ready")
    check("one click: the preview at the side, without the writing tools", js("prevId") == one["content_id"] and not js("isFull()") and js("!document.querySelector('#pnotes').offsetParent && !!document.querySelector('#pvFull').offsetParent"))
    check("its page, how many there are, and the time as an estimate", js("/^Page \\d+ of \\d+ · \\d+ pages?, about \\d+ min$/.test(document.querySelector('#pfPage').innerText)"), js("document.querySelector('#pfPage').innerText"))
    was = js("!!fileOf(prevId).studied")
    js("document.querySelector('#pstudy button').click(); 0")
    P.until(f"!!fileOf(prevId).studied === {str(not was).lower()} && document.querySelector('#pstudy button').innerText.trim() === '{'Mark as studied' if was else 'Studied'}'")
    js("document.querySelector('#pstudy button').click(); 0")
    P.until(f"!!fileOf(prevId).studied === {str(was).lower()}")
    js("closePreview(); 0")
    time.sleep(0.8)
    js(f"{row}.scrollIntoView({{block: 'center'}}); 0")
    time.sleep(0.3)
    spot = js(f"(r => [r.left + 60, r.top + r.height / 2])({row}.getBoundingClientRect())")
    click(1)
    click(2)
    P.until("isFull() && V?.ready")
    check("two clicks: the full view of that file, with named tools", js("prevId") == one["content_id"] and js("['Highlight', 'Text note', 'Pen', 'Eraser', 'Save a copy'].every(t => document.querySelector('#pnotes').innerText.includes(t))"))
    js("setTool('pen'); document.querySelector('#pvBack').click(); 0")
    check("Back: the preview at the side again, and the pen is put away", not js("isFull()") and js("prevId") == one["content_id"] and js("noteTool") is None)
    more = "document.querySelector('#pfoot [aria-haspopup=menu]')"
    js(f"{more}.click(); 0")
    check("the file's menu", js("[...document.querySelectorAll('#pop button')].map(b => b.innerText).join()") == "Open in its own program,Rename…,Ignore,Copy path,Details")
    P.key("ArrowDown", 40)
    check("arrows move in it", js("document.activeElement.innerText") == "Rename…")
    P.key("Escape", 27)
    check("Esc closes it and goes back to the button", js(f"!document.querySelector('#pop') && document.activeElement === {more}"))
    js(f"{more}.click(); document.querySelectorAll('#pop button')[1].click(); 0")
    check("Rename opens the dialog", js("document.querySelector('#renameModal').classList.contains('show')"))
    js("closeModals(); closePreview(); setBy('type'); 0")
    check("By type: grouped by type, and kept for this course only", js("document.querySelector('#filesTable .wk button').innerText.startsWith('Lectures')") and js("JSON.parse(localStorage.byType)[fCourse] === 1 && Object.keys(byType).length === 1"))
    check("no file is lost by it", js("shownIds.length === ITEMS.filter(i => i.course_key === fCourse && inFilter(i, 'all')).length"))
    js("setBy('week'); 0")
    check("the weeks' button switches", js("document.querySelector('#wkAll').innerText") == "Close all")
    js("allWeeks(); 0")
    check("all closed", js("document.querySelector('#wkAll').innerText") == "Open all" and js("shownIds.length") == 0)
    js("allWeeks(); document.querySelector('main').scrollTop = 300; 0")
    ids = js("shownIds")
    mid = ids[len(ids) // 2]
    js(f"selectRow('{mid}'); 0")
    y = js("document.querySelector('tr.sel').getBoundingClientRect().top")
    js(f"openPreview('{mid}'); 0")
    y2 = js("document.querySelector('tr.sel').getBoundingClientRect().top")
    check("opening a file: its row stays where it is", abs(y - y2) < 3, (y, y2))
    check("half the room for the file", js("(p => Math.abs(p.offsetWidth / document.querySelector('#content').offsetWidth - .5) < .04)(document.querySelector('#prev'))"))
    check("the list and the file don't overlap", js("document.querySelector('#filesMain').getBoundingClientRect().right <= document.querySelector('#prev').getBoundingClientRect().left"))
    check("a week's row is as wide as the list", js("(t => Math.abs(t.querySelector('.wk td[data-span]').offsetWidth - t.offsetWidth) < 4)(document.querySelector('#filesTable table'))"))
    js(f"showFile('{wait_['content_id']}'); 0")
    check("a waiting file: one Download, in the middle", js("[...document.querySelectorAll('#prev button')].filter(b => b.innerText === 'Download' && b.offsetParent).length === 1 && !!document.querySelector('#pview .btn.primary')"))
    js("closePreview(); fCourse = 'all'; fSearch = 'zebra'; renderFiles(); 0")
    js("document.querySelector('#filesTable .btn').click(); 0")
    check("no such name: Search looks inside", js("tab === 'search' && document.querySelector('#sqBox').value === 'zebra'"))
    print("3) Home")
    js("closePreview(); fSearch = ''; showTab('home'); 0")
    n = js("(n => n.added.length + n.updated.length)(newsSince())")
    check("a tile per course", js("document.querySelectorAll('#t-home .tiles:not(#lastFiles) .tile').length === Object.keys(S.courses).length"))
    k = js("Object.keys(S.courses).find(k => ITEMS.some(i => i.course_key === k && isNew(i)))")
    t = f"document.querySelector('[data-h=\"c{k}\"]').innerText"
    check("it says how many are new, how much is studied and the next deadline", js(f"(t => t.includes(ITEMS.filter(i => i.course_key === '{k}' && isNew(i)).length + ' new') && / of \\d+ studied/.test(t) && /\\d%/.test(t) && (t.includes('No deadlines found') || t.includes(upcoming().find(d => d.course_key === '{k}')?.title)))({t})"), js(t))
    check("the chips count the same as the tiles", js("(x => (x('new') || '').startsWith(newsSince().added.length + ' new'))(h => document.querySelector(`[data-h=${h}]`)?.innerText)"))
    js("document.querySelector('[data-h=new]').click(); 0")
    check("the chip opens exactly the new files", js("tab === 'files' && fCourse === 'all' && shownIds.length === newsSince().added.length && shownIds.every(x => isNew(ITEMS.find(i => i.content_id === x)))"))
    js(f"ITEMS.forEach(i => i.seen_app = i.last_page = null); (i => {{ i.seen_app = 5; i.last_page = 2; }})(ITEMS.find(i => i.content_id === '{one['content_id']}')); showTab('home'); 0")
    P.until("document.querySelector('#lastFiles small')?.innerText.includes(' of ')")
    check("Continue studying: the file and its page", js("document.querySelectorAll('#lastFiles .tile').length") == 1 and "page 2 of " in js("document.querySelector('#lastFiles').innerText"))
    js("document.querySelector('#lastFiles .tile').click(); 0")
    P.until("V?.ready")
    check("it opens at that page", js("prevId") == one["content_id"] and js("V.viewer.currentPageNumber") == 2)
    js("closePreview(); ITEMS.forEach(i => i.seen_app = null); showTab('home'); 0")
    check("nothing opened yet: no empty row", js("!document.querySelector('#lastFiles')"))
    print("   Export")
    server.settings["ai"], server.settings["ai_chosen"] = "gemini_free", True
    js("api('state').then(s => { S = {...S, ...s}; return 0; })")
    js(f"openToolbox('{one['course_key']}'); 0")
    P.until("tab === 'toolbox' && document.querySelector('#tbxAll')?.innerText")
    badge = lambda k: js(f"document.querySelector('#t-toolbox .tool:has([data-k=tool-{k}])').innerText")
    best = {}
    for ai in ("claude", "notebooklm", "gemini_free", "chatgpt_free", "gemini_plus", "gemini_pro", "chatgpt_paid"):
        js(f"T.ownTools = false; pickAi('{ai}'); 0")
        best[ai] = [k for k in ("zip", "pdf", "text", "folder", "one") if "Recommended" in badge(k)], js("[...T.tools].join()")
    want = {"claude": "zip", "notebooklm": "folder", "gemini_free": "text", "chatgpt_free": "text", "gemini_plus": "pdf", "gemini_pro": "pdf", "chatgpt_paid": "pdf"}
    check("each AI: one thing is recommended, and ticked", best == {k: ([v], v) for k, v in want.items()}, best)
    js("pickAi('claude'); 0")
    check("Claude: PDF parts second", "Also good" in badge("pdf"))
    js("T.tools = new Set(['one']); T.ownTools = true; drawToolbox(); 0")
    P.until("document.querySelector('#tbx-one').innerText.includes('pages')")
    check("one PDF for me: no AI prompt, but Make is there", js("!document.querySelector('#promptBtn') && !document.querySelector('#tbxGo').disabled && document.querySelector('#tbxSum b').innerText === 'One PDF for me'"))
    check("Make is always in view", js("(r => r.bottom <= innerHeight && r.top > 0)(document.querySelector('#tbxGo').getBoundingClientRect())"))
    js("(x => { x.value = 'My summary'; x.oninput(); })(document.querySelector('#oneName')); 0")
    check("its own name, if you want one; the automatic one shows in the empty field", js("toolBody(T).name") == "My summary" and js("document.querySelector('#oneName').placeholder").startswith(js("courseLabel(T.key)")))
    print("   Save to")
    place = Path(tempfile.mkdtemp()) / "Chosen"; place.mkdir()
    folder_of = lambda: js("document.querySelector('#tbxTo .path').innerText")
    default, asked = folder_of(), []
    picker, server._pick_folder = server._pick_folder, lambda title: asked.append(title) or {"path": str(place)}
    js("document.querySelector('#tbxToGo').click(); 0"); P.until("document.querySelector('#tbxTo .path').innerText.endsWith('Chosen')")
    check("Change: the folder picker, and the folder shows above Make", asked == ["Choose where the export is saved"] and folder_of() == str(place) and js("document.activeElement.id") == "tbxToGo", (asked, folder_of()))
    server._pick_folder = lambda title: {"path": ""}
    js("document.querySelector('#tbxToGo').click(); 0"); time.sleep(.4)
    check("closing the picker changes nothing", folder_of() == str(place))
    server._pick_folder = lambda title: {"path": server.settings["root_folder"]}
    js("document.querySelector('#tbxToGo').click(); 0"); P.until("document.querySelector('#toast').matches('.show.bad')")
    check("a refused folder: the reason in plain words, and the old choice stays", "inside a semester's folder" in js("document.querySelector('#toast').innerText") and folder_of() == str(place))
    server._pick_folder = picker
    opened, start = [], server.os.startfile; server.os.startfile = opened.append
    reveal, server.paths.reveal = server.paths.reveal, opened.append
    make = lambda b="#tbxGo": js(f"document.querySelector('{b}').click(); 0")
    make(); P.until("document.querySelector('#tbxDone')?.innerText.includes('Ready')")
    pdfs = lambda: sorted(p.relative_to(place).as_posix() for p in place.rglob("*") if p.is_file())
    check("made there, with your name", len(pdfs()) == 1 and pdfs()[0].endswith("My summary/My summary.pdf"), pdfs())
    n = len(opened); js("[...document.querySelectorAll('#tbxDone .btn')].find(b => b.innerText === 'Show file').click(); 0"); time.sleep(.5)
    check("Open folder, Show file and Open the PDF in the result", js("[...document.querySelectorAll('#tbxDone .btn')].map(b => b.innerText).join()") == "Open folder,Show file,Open the PDF" and [Path(x).name for x in opened[n:]] == ["My summary.pdf"], opened)
    make(); P.until("document.querySelector('#tbxReplace')")
    check("the name is there already: Cancel, Replace or Keep both", js("[...document.querySelectorAll('#tbxMake > .btn')].map(b => b.innerText).join()") == "Cancel,Replace,Keep both" and "is already there" in js("document.querySelector('#tbxSum').innerText"))
    js("document.querySelector('#tbxMake > .btn').click(); 0")
    check("Cancel: nothing happens", js("!document.querySelector('#tbxReplace')") and len(pdfs()) == 1)
    make(); P.until("document.querySelector('#tbxReplace')"); js("window.oldResult = T.result; 0"); make(); P.until("T.result && T.result !== oldResult && !T.step")
    check("Keep both: a second one with a number", len(pdfs()) == 2 and any("(2)/" in x for x in pdfs()), pdfs())
    make(); P.until("document.querySelector('#tbxReplace')"); toolbox_trash, server.toolbox._trash = server.toolbox._trash, os.remove
    js("window.oldResult = T.result; 0"); make("#tbxReplace"); P.until("T.result && T.result !== oldResult && !T.step")
    check("Replace: still two", len(pdfs()) == 2, pdfs()); server.toolbox._trash = toolbox_trash
    server.os.startfile, server.paths.reveal = start, reveal
    js("document.querySelector('#tbxTo .link').click(); 0"); P.until("!document.querySelector('#tbxTo .link')")
    check("Reset to default", folder_of() == default)
    js("T.result = null; T.name = ''; drawToolbox(); 0")
    js("document.querySelector('[data-k=scope-weeks]').click(); 0")
    check("Choose weeks shows the weeks", js("!!document.querySelector('#t-toolbox [data-k=from]')"))
    js("""(async () => { window.keepAi = [S.exports.ai, T]; S.exports.ai = ''; T = toolChoice(T.key, T, {}); drawToolbox(); })(); 0""")
    time.sleep(0.3)
    check("nobody asked which AI yet: none is chosen for you, and nothing is recommended", js("!document.querySelector('.ais .on') && !document.querySelector('.b-best') && document.querySelector('#tbxAi').innerText.includes('Choose yours once')"))
    js("pickTool('one'); 0")
    P.until("!document.querySelector('#tbxGo').disabled")
    check("one PDF for yourself needs no AI", js("!document.querySelector('#tbxSum').innerText.includes('Choose your AI')") and js("!document.querySelector('#tbxGo').disabled"))
    js("pickTool('zip'); 0")
    check("a file for an AI does", js("document.querySelector('#tbxSum').innerText.includes('Choose your AI') && document.querySelector('#tbxGo').disabled"))
    js("[S.exports.ai, T] = keepAi; clearTimeout(toolSave); toolSave = 0; drawToolbox(); 0")
    js("document.querySelector('[data-k=scope-all]').click(); 0")
    check("Whole course: every week, and no lists for them", js("!document.querySelector('#t-toolbox [data-k=from]') && T.from === T.nums[0] && T.to === T.nums.at(-1)"))
    js("clearTimeout(toolSave); 0")
    print("4) the same everywhere")
    names = {}
    for t in ("home", "files", "search", "toolbox", "settings", "help"):
        js(f"showTab('{t}'); 0")
        time.sleep(0.5)
        if js("document.querySelector('#pageTitle').offsetParent === null || document.querySelector('#pageTitle').innerText !== pageTitle()"):
            names[t] = "no title"
        bad = js("nameless()") if js("typeof nameless !== 'undefined'") else js("""window.nameless = () => [...document.querySelectorAll('main :is(input, select, textarea), .modal :is(input, select, textarea)')].filter(f => f.type !== 'hidden' && !f.getAttribute('aria-label') && !f.labels?.length && !f.title).map(f => f.outerHTML.slice(0, 120)); nameless()""")
        if bad:
            names[t] = bad
    check("every page has its title, and every field a name", not names, names)
    js("showTab('files'); 0")
    check("New is the same on Home and in Files", js("(fCourse = 'all', fStatus = 'new', renderFiles(), shownIds.length)") == js("newsSince().added.length") > 0)
    check("also when it still waits for a download", js("ITEMS.some(i => isNew(i) && isWaiting(i))") and js("!!document.querySelector('#filesTable .fline .b-new')"))
    js("fStatus = 'all'; renderFiles(); (b => { b.focus(); b.click(); })(document.querySelector('#bulkBar .btn')); 0")
    time.sleep(0.2)
    check("a dialog takes the keyboard", js("document.querySelector('#bulkModal').contains(document.activeElement)"))
    js("inDialog(document.querySelector('#bulkModal')).at(-1).focus(); 0")
    P.key("Tab", 9)
    check("Tab stays inside", js("document.querySelector('#bulkModal').contains(document.activeElement)"))
    P.key("Escape", 27)
    time.sleep(0.2)
    check("and gives it back", js("document.activeElement === document.querySelector('#bulkBar .btn')"))
    js("showTab('rules'); resetRules(); 0")
    check("Reset asks in the app's own dialog", js("document.querySelector('#semModal.show') !== null"))
    js("closeModals(); 0")
    print("4b) Settings and a course's deadlines")
    cats = js("SET_CATS.map(c => c[0])")
    shown = {}
    for c in cats:
        js(f"document.querySelector('#setNav [data-set={c}]').click(); 0")
        time.sleep(0.1)
        shown[c] = js("[[...document.querySelectorAll('#setMain [data-cat]')].filter(x => !x.hidden).map(x => x.dataset.cat), document.querySelectorAll('#setMain .card').length > 0, document.activeElement.dataset.set, nameless()]")
    check("eight categories, one at a time, and the keyboard stays on its name", len(cats) == 8 and all(v == [[c] * len(v[0]), True, c, []] and v[0] for c, v in shown.items()), shown)
    check("no Save buttons left: only actions have a button", js("[...document.querySelectorAll('#t-settings button')].filter(b => /^Save/.test(b.innerText || b.textContent)).length") == 0)
    js("flash(document.querySelector('#limitsCard')); 0")
    check("a link to one part opens its category, unfolded", js("setCat === 'ai' && document.querySelector('#limitsCard').open"))
    st = server.settings
    js("setOpen('checks'); (t => { t.value = '19:30'; t.onchange(); })(document.querySelector('#dTime')); (d => { d.checked = true; d.onchange(); })(document.querySelector('#dEn')); 0")
    P.until("S.daily_enabled")
    check("the daily check saves at once, with Saved", st["daily_enabled"] and st["daily_time"] == "19:30" and "Saved" in js("document.querySelector('#toast').innerText"))
    js("setOpen('account'); (n => { n.focus(); n.value = 'Sam'; n.onchange(); })(document.querySelector('#pfName')); 0")
    P.until("S.profile.name === 'Sam'")
    check("your name too, and you stay in the box", st["display_name"] == "Sam" and js("document.activeElement.id") == "pfName")
    js("document.querySelector('#lgUser') && (document.querySelector('#lgUser').value = 'half.typed'); renderSettings(); 0")
    check("what you were typing stays when the page is drawn again", js("!document.querySelector('#lgUser') || document.querySelector('#lgUser').value === 'half.typed'"))
    js("showTab('courses'); (a => { a.checked = !a.checked; a.onchange(); })(document.querySelector('#t-courses [data-f=enabled]')); 0")
    P.until("Object.values(S.courses)[0].enabled === false")
    check("a course's tick saves at once", list(st["courses"].values())[0]["enabled"] is False and js("tab === 'settings' && setCat === 'folders'"))
    js("(a => { a.checked = true; a.onchange(); })(document.querySelector('#t-courses [data-f=enabled]')); 0")
    P.until("Object.values(S.courses)[0].enabled === true")
    before = js("JSON.stringify(S.rules)")
    js("rulesOpen = true; renderRules(); (i => { i.value = 'Deck {n}'; i.onchange(); })([...document.querySelectorAll('#rulesMore table input[type=text]')].find(i => /onchange/.test(i.outerHTML))); 0")
    P.until("document.querySelector('#toast .link')?.innerText === 'Undo' && document.querySelector('#previewBox').innerText")
    check("a rule saves at once and says what it changes", js("JSON.stringify(S.rules)") != before and "Deck {n}" in json.dumps(server.settings["rules"]), server.settings["rules"])
    js("document.querySelector('#toast .link').click(); 0")
    P.until(f"JSON.stringify(S.rules) === {json.dumps(before)}")
    check("Undo puts the rule back", "Deck {n}" not in json.dumps(server.settings["rules"]))
    import datetime
    day = (datetime.date.today() + datetime.timedelta(9)).isoformat()
    key = js("Object.keys(S.courses)[0]")
    db.x("INSERT INTO deadlines (key,course_key,title,due,text,kind,source,created) VALUES ('ux-maybe',?,'Quiz 7',?,'Quiz 7 will be on that day','maybe','page',0)", (key, day))
    js("dlOpen = false; load().then(() => openCourse(Object.keys(S.courses)[0])); 0")
    P.until("document.querySelector('[data-maybe]')")
    check("an exam in an announcement asks first, and isn't a deadline yet", js("!DL.some(d => d.title === 'Quiz 7') && document.querySelector('[data-maybe] .btn').innerText.startsWith('Add as Quiz 7')"))
    js("document.querySelector('[data-maybe] .btn').click(); 0")
    P.until("DL.some(d => d.title === 'Quiz 7' && d.kind === 'exam')")
    check("Add makes it an exam of yours, and the question goes away", js("!document.querySelector('[data-maybe]')") and db.one("SELECT edited FROM deadlines WHERE key='ux-maybe'")["edited"] == 1)
    js("goDeadline(DL.find(d => d.title === 'Quiz 7').id); 0")
    check("a deadline on Home opens its course with the list open", js("tab === 'files' && !!document.querySelector('#courseDl .flash')"))
    db.x("DELETE FROM deadlines WHERE key='ux-maybe'")
    js("dlOpen = false; reloadDeadlines(); 0")

    print("5) the frame: colours, text size, menu, side panel")
    root = lambda k: js(f"document.documentElement.dataset.{k}")
    look = lambda c: P.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": c}, {"name": "prefers-reduced-motion", "value": "no-preference"}])
    settings = server.settings
    look("light"); settings["theme"] = "system"; P.go(P.js("location.href"))
    js("suOffered = true; 0")
    check("like Windows: light", root("theme") == "light" and js("getComputedStyle(document.body).backgroundColor") == "rgb(243, 243, 243)")
    look("dark")
    time.sleep(0.3)
    check("Windows goes dark: the open page too", root("theme") == "dark" and js("getComputedStyle(document.body).backgroundColor") == "rgb(32, 32, 32)")
    js("showTab('settings'); (s => { s.value = 'light'; s.onchange(); })(document.querySelector('#set_look')); 0")
    P.until("document.querySelector('#toast').innerText.includes('Saved')")
    check("your choice wins, and is kept", root("theme") == "light" and settings["theme"] == "light")
    js("setTheme('nonsense')")
    check("nothing else is accepted", settings["theme"] == "system")
    px = lambda: js("parseFloat(getComputedStyle(document.querySelector('nav button')).fontSize)")
    was = px()
    P.call("Input.dispatchKeyEvent", type="keyDown", key="+", code="Equal", windowsVirtualKeyCode=187, modifiers=2)
    time.sleep(0.3)
    check("Ctrl and +: larger text", px() > was and settings["text_size"] == "large" and js("document.querySelector('#set_size').value") == "large", px())
    js("setDensity('compact')")
    P.go(P.js("location.href"))
    js("suOffered = true; showTab('files'); 0")
    check("text size and lists stay after a restart", root("size") == "large" and root("density") == "compact" and px() > was)
    check("compact rows are lower", js("document.querySelector('#filesTable tr[data-id]').offsetHeight") < 44)
    for t in ("home", "files", "toolbox", "settings"):
        js(f"showTab('{t}'); 0")
        check(f"large text fits: {t}", js("document.querySelector('main').scrollWidth <= document.querySelector('main').clientWidth + 1 && document.documentElement.scrollWidth <= innerWidth"))
    P.call("Input.dispatchKeyEvent", type="keyDown", key="0", code="Digit0", windowsVirtualKeyCode=48, modifiers=2)
    time.sleep(0.3)
    check("Ctrl and 0: normal again", px() == was and settings["text_size"] == "normal")
    js("setDensity('comfortable')")
    check("the menu: four pages, the courses, Settings", js("[...document.querySelectorAll('#side [data-t]')].map(b => b.innerText.trim()).join()") == "Home,Courses,Search,Export,Settings" and js("document.querySelectorAll('#navCourses button').length === Object.keys(S.courses).length"))
    js("document.querySelector('#navCourses button').click(); 0")
    check("a course in it opens that course", js("tab === 'files' && fCourse === Object.keys(S.courses)[0] && document.querySelector('#pageTitle').innerText === courseLabel(fCourse)"))
    js("document.querySelector('#side [data-t=files]').click(); 0")
    check("Courses: all of them", js("fCourse") == "all")
    js("document.querySelector('#menuBtn').click(); 0")
    P.until("document.querySelector('#side').offsetWidth === 56")
    time.sleep(0.3)
    check("folded to icons, and kept", settings["menu_small"] is True and js("!document.querySelector('#navCourses').offsetParent && !!document.querySelector('#semBtn').offsetParent"))
    js("document.querySelector('#semBtn').click(); 0")
    check("the semesters open inside the window", js("(r => r.top >= 0 && r.left >= 0 && r.bottom <= innerHeight && r.width > 200)(document.querySelector('#semMenu').getBoundingClientRect())"))
    P.key("Escape", 27)
    js("document.querySelector('#menuBtn').click(); 0")
    P.call("Emulation.setDeviceMetricsOverride", width=760, height=520, deviceScaleFactor=1, mobile=False)
    time.sleep(0.3)
    check("a narrow window folds it by itself", js("document.querySelector('#side').offsetWidth") == 56)
    check("and everything in the title bar fits", js("(b => b.scrollWidth <= b.clientWidth && document.querySelector('#actBtn').getBoundingClientRect().right <= innerWidth)(document.querySelector('#titlebar'))"))
    js("document.querySelector('#menuBtn').click(); 0")
    check("there it opens over the page", js("document.querySelector('#side').classList.contains('over')"))
    P.key("Escape", 27)
    check("Esc folds it again", not js("document.querySelector('#side').classList.contains('over')"))
    P.call("Emulation.setDeviceMetricsOverride", width=1280, height=720, deviceScaleFactor=1, mobile=False)
    js("document.querySelector('#actBtn').click(); 0")
    check("the clock opens Activity next to the page", js("!document.querySelector('#panel').hidden && document.querySelector('#panelTitle').innerText === 'Activity' && document.querySelector('#panel').contains(document.activeElement)"))
    P.key("Escape", 27)
    check("Esc closes it, the clock has the keyboard again", js("document.querySelector('#panel').hidden && document.activeElement.id === 'actBtn'"))
    P.call("Input.dispatchKeyEvent", type="keyDown", key="k", code="KeyK", windowsVirtualKeyCode=75, modifiers=2)
    P.until("document.querySelector('#quickModal.show') && document.activeElement.id === 'quickBox'")
    names = lambda: js("[...document.querySelectorAll('#quickList .qname')].map(x => x.innerText)")
    check("Ctrl and K: Quick open, with the usual actions", {"Export", "Settings", "Open AI prompt list"} <= set(names()), names())
    typed = lambda q: js(f"(b => {{ b.value = {json.dumps(q)}; b.dispatchEvent(new Event('input')); }})(document.querySelector('#quickBox')); 0")
    typed(one["title"].lower())
    check("a file by its name", one["title"] in names(), names())
    check("a number is that number", js("quickScore(['4'], 'lecture 4', '') > 0 && !quickScore(['4'], 'lecture 14', '') && !quickScore(['4'], 'lecture 40', '') && quickScore(['4'], 'lecture 04', '') > 0"))
    check("the letters of a course and a file together", js("(i => quickFind(courseLabel(i.course_key).slice(0, 3) + ' ' + i.title).some(r => r.name === i.title))(ITEMS.find(i => i.status !== 'ignored'))"))
    P.key("ArrowDown", 40)
    check("arrows choose, also for a screen reader", js("(o => o.id === 'q1' && o.classList.contains('on') && document.querySelector('#quickBox').getAttribute('aria-activedescendant') === 'q1')(document.querySelector('#quickList [aria-selected=true]'))"))
    P.key("ArrowUp", 38)
    P.key("ArrowUp", 38)
    check("the last one: look inside the files", js("document.querySelector('.qrow.on .qname').innerText.includes('inside your files')"))
    typed("settings")
    P.key("Enter", 13)
    P.until("tab === 'settings'")
    check("Enter opens it and closes the box", js("!document.querySelector('.modal.show')"))
    js("quickOpen(); 0")
    typed("zebra <b>")
    check("no match: only the search inside files, as plain text", len(names()) == 1 and js("!document.querySelector('#quickList b')"), names())
    P.key("Escape", 27)
    check("Esc closes it, and nothing happened", js("!document.querySelector('.modal.show') && tab === 'settings'"))
    js("showTab('search'); SQ.course = Object.keys(S.courses)[0]; document.querySelector('#sqBox').value = SQ.q = 'zebra crossing'; sqGo(); 0")
    P.until("document.querySelector('#sqList').innerText.includes('No matches')")
    check("no match in Search: what to try", js("(t => t.includes('fewer words') && t.includes('all courses'))(document.querySelector('#sqList').innerText)"), js("document.querySelector('#sqList').innerText"))
    js("document.querySelector('#sqList .btn').click(); 0")
    check("the button takes the filters off", js("SQ.course === '' && SQ.kind === ''"))
    js(f"openFull('{one['content_id']}'); 0")
    P.until("isFull() && V?.ready")
    check("the full view also opens from another page", js("tab === 'files' && prevId") == one["content_id"])
    js("setFull(false); closePreview(); 0")
    js("showTab('files'); document.querySelector('.tbtn').focus(); 0")
    P.key("End", 35)
    check("End scrolls the page", js("document.querySelector('main').scrollTop") > 0)
    P.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
    js("document.querySelector('#actBtn').click(); showTab('files'); document.querySelector('#actBtn').click(); 0")
    check("reduce motion: nothing moves", js("document.getAnimations().length") == 0)
    js("panelEnd(); 0")
    check("no errors on the page", not P.errors, P.errors)
finally:
    P.close()
    srv.should_exit = True
    time.sleep(0.5)
    db.conn.close()
    shutil.rmtree(TMP, ignore_errors=True)
print("\nALL GOOD" if ok else "\nSOME CHECKS FAILED")
sys.exit(0 if ok else 1)
