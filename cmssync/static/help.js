// SPDX-License-Identifier: GPL-3.0-or-later
// CMS Sync: the Help page (F1), the short explanation on each page, and the tour. All of it is in the app: no website.
let helpQ = "", TOUR = null, tourNext = false;       // the Help search; the tour's step {n}; start the tour when the open dialog closes

// [id, name, what it does, where it is, when to use it, go there]
const HELP = [
  ["home", "Home", "Shows what's new since your last visit, your next deadline, and a tile for each course with how much you've studied. A gold edge means an exam within a week.", "The first page in the menu.", "Start here each time. The line at the top says what matters most today.", () => showTab("home")],
  ["quick", "Find a file or action", "Finds files by their names, courses, and things the app can do, like “Check now” or “Settings”. Choose with the arrows and press Enter.", "The box at the top of the window, or Ctrl + K.", "When you know what you want and don't feel like looking for it.", () => quickOpen()],
  ["check", "Check now", "Looks for new and changed files on the CMS. It then says what it found in one sentence, and “Show” opens exactly those files. The Windows pop-up says the same: click it.", "The gold button at the top, or Ctrl + R.", "Any time. The app also checks by itself while it's running, if you want that in Settings.", () => showTab("home")],
  ["files", "Courses and their files", "Lists every file of a course, by week or by type, with its state: New, Updated, Waiting or Needs review. A file without a label is on your PC. You can download one file, the ones you tick, or everything that's waiting. “…” has the rest, like Rename.", "Courses in the menu, or a tile on Home.", "When you want to get, open, rename or tick off files.", () => showTab("files")],
  ["viewer", "Reading and writing on PDFs", "Opens PDFs inside the app and remembers your page. You can highlight, type, draw and erase, and save a copy with your notes. Your own file never changes. PowerPoint, Word and Excel files open too if Microsoft Office is installed; without it you see a picture of the first page, and “Open” shows them in another program.", "Click a file to see it next to the list, double-click it for the whole window.", "When you read lectures or solve sheets and want your notes on the page.", () => showTab("files")],
  ["pairs", "Sheet + Solution", "Shows a sheet and its solution next to each other. They're matched by their names, and you can pair any two files yourself.", "Open a sheet and press the two-columns button above the page.", "When you check your answers.", () => showTab("files")],
  ["search", "Search", "Finds words inside all your files, not only in their names. It shows the page and the sentence, and opens right there. A scanned page has no text to search.", "Search in the menu, or Ctrl + Shift + F.", "When you remember a word but not the lecture it was in.", () => showTab("search")],
  ["toolbox", "Export", "Prepares a course for an AI, in the size that AI can take: a zip, PDF parts, plain text or a folder. What suits yours is marked Recommended. It uploads nothing, you do that yourself.", "Export in the menu, or “Prepare” next to a course's deadline. “Save to”, above Make, shows the folder it goes in. “Change…” picks another one, and the app remembers it. If something with that name is there already, you choose: Replace, Keep both or Cancel.", "When you want an AI to explain, summarise or quiz you on your own material.", () => showTab("toolbox")],
  ["bundle", "One PDF for me", "Joins the lectures, sheets and solutions you choose in one PDF, with a table of contents you can click. You can put several slides on a page, add your notes, or take only the pages you wrote on, and give it your own name.", "The last card on the Export page.", "Before an exam, to study or print everything in one file.", () => showTab("toolbox")],
  ["deadlines", "Deadlines and exam dates", "Shows deadlines from your course announcements, and dates you added. When an announcement mentions a quiz or exam, the app asks before it adds it. You can correct everything. CMS Sync only reads your course pages: exam schedules and seat numbers aren't in it.", "At the top of each course. The next one is also on Home.", "When you plan your week.", () => { dlOpen = true; openCourse(Object.keys(S.courses)[0] || "all"); }],
  ["gaps", "Possible gaps", "Points out what seems to be missing, like Sheet 6 when 5 and 7 are there, or a sheet without its solution. It's a guess from the names. “Not a gap” hides one for good.", "On a course's page.", "When you want to be sure you have everything, or to ask your teacher.", () => openCourse(Object.keys(GAPS).find(k => GAPS[k]?.gaps?.length) || Object.keys(S.courses)[0] || "all")],
  ["courses", "Course folders and Auto", "Each course has a folder and a colour. “Look for files” decides if the app checks a course. “Download by itself” (Auto) gets its new files without asking; it's off until you turn it on.", "Settings, Folders & rules.", "When a course should go to another folder, or download by itself.", () => showTab("courses")],
  ["layouts", "Folder layouts", "Decides how folders are arranged: by course, by type, by week, or your own way. You can also move the files you already have. You see every move first, and can undo it.", "Settings, Folders & rules.", "When you want a different order in your folder.", () => showTab("rules")],
  ["rules", "File names and rules", "Decides how files are named, for example “Sheet 7(Solution)” becomes “Sheet 7 Solution”. Try a title first. Under Advanced you can change the patterns and make your own rules. A change is saved at once and can be undone.", "Settings, Folders & rules.", "When you'd like other file names. Files you already have keep theirs.", () => { showTab("rules"); flash($("#tryCard")); }],
  ["semesters", "Semesters", "Keeps each semester apart, with its own folder, files, notes and deadlines. When a new one starts, the old one becomes an archive you can still read.", "The box at the bottom of the menu, and Semesters in Settings.", "When a new semester starts, or to look something up in an old one.", () => { showTab("settings"); flash($("#semCard"), "start"); }],
  ["backups", "Backups", "Saves your notes, studied ticks, deadlines and settings in one small file per semester, once a day. Your password and the course files aren't in it. “Restore from backup” brings them back.", "Backups in Settings.", "Choose a OneDrive or Google Drive folder once, and a broken PC doesn't cost you your notes.", () => { showTab("settings"); flash($("#backupCard"), "start"); }],
  ["activity", "Activity and Undo", "Lists everything the app changed in your folder. Undo puts it back. A file you undo goes to the Recycle Bin, and old versions of updated files are kept.", "The clock at the top of the window.", "When a file isn't where you expect it, or you want something back.", () => showTab("activity")],
  ["settings", "Settings", "Your login, folders, automatic checks, pop-ups, light or dark, text size, your name for the greeting, and what each AI can take. Everything saves by itself.", "At the bottom of the menu.", "When you want the app to behave differently.", () => showTab("settings")],
  ["tray", "The icon near the clock", "Closing the window doesn't stop the app: it stays near the clock and keeps checking. Right-click the icon to check now, pause the checks or quit. Click it to open the window.", "At the right end of the Windows taskbar, maybe behind the small arrow.", "Leave it there to hear about new files. Choose Quit to stop it completely.", () => { showTab("settings"); setOpen("checks"); }],
  ["needs", "What CMS Sync needs", "Windows 10 or 11, 64-bit. The app window is drawn by Microsoft Edge WebView2, which Windows 11 already has; without it the same pages open in your browser. Microsoft Office is optional: it's only needed to show PowerPoint, Word and Excel files as PDFs and to export them as PDFs. You don't need Python.", "Nothing to set up. If something is missing, the app says so where you need it.", "When the app opens in your browser instead of its own window, or a file can't be shown as a PDF.", () => { showTab("settings"); setOpen("about"); }],
  ["remove", "Removing CMS Sync", "Takes away what the app added to Windows: the start with Windows, the shortcuts, the daily task and your saved password. The app's own data goes only if you tick that. Your course files and backups are never touched.", "“Remove CMS Sync from this PC” in Settings, About.", "When you don't want the app any more. Afterwards you delete CMSSync.exe yourself.", () => { showTab("settings"); flash($("#removeCard"), "start"); }],
];
// what suits which AI: from the same list as the Export page
const helpAis = () => `<dl class="hpAis">${Object.values(S.exports.ais).map(a => `<dt>${esc(a.name)}</dt><dd>${useNames(a)}</dd>`).join("")}</dl><p class="hint">${LIMIT_NOTE}</p>`;

// the short explanation on each page; the AI toolbox has its own
const PAGE_HELP = {
  home: ["What's on Home?", "New and changed files, your next deadline and one tile per course. Click a tile to see that course's files. <b>Check now</b> looks for new files on the CMS."],
  files: ["What can I do here?", "Every file on the CMS, by week or by type. <b>New</b> means new on the CMS since your last visit. <b>Waiting</b> means it's not on your PC yet. Tick files and download them, or click one to read it here; a double click fills the window. Tick the circle when you've studied it."],
  search: ["How does Search work?", "Type a word or a few. The app looks inside all your files and shows the page and the sentence. Click a result to open it there. Scanned pages have no text, so they aren't found."],
  toolbox: ["How does Export work?", "Pick the files and your AI. The best way to give them to it is marked Recommended. <b>Make</b> puts everything in the folder next to “Save to” and opens it, and you upload it to the AI yourself. <b>One PDF for me</b> is for studying or printing."],
  settings: ["What's in Settings?", "Your login, automatic checks, folders and file names, how the app looks, backups and more. Everything saves by itself. “Run setup again” in About leads you through the main ones."],
};

// ----------------------------------------------------------- Help
function openHelpAt(id){ helpQ = ""; $("#hpBox")?.blur(); showTab("help"); if (id) flash($("#help-" + id), "start"); else toTop(); }
function renderHelp(){
  if ($("#hpList") && document.activeElement?.id === "hpBox") return;        // you're typing: a check mustn't take the focus
  $("#t-help").innerHTML = `<div class="card"><div class="hpTop"><input type="text" id="hpBox" placeholder="Search in Help…" aria-label="Search in Help" value="${esc(helpQ)}" oninput="helpQ=this.value;helpList()">
      <button class="btn primary" onclick="startTour()">Take the tour</button></div>
    <div class="hpTop"><button class="btn small" onclick="showNews(false)">What's new</button>${locked() ? "" : `<button class="btn small" onclick="openSetup(true)">Run setup again</button>`}<button class="btn small" onclick="showHelp()">Keyboard shortcuts</button>
      <span class="grow"></span><span class="muted" id="hpVersion">CMS Sync ${esc(S.version)}</span></div></div><div id="hpList"></div>`;
  helpList();
}
function helpList(){
  const words = helpQ.toLowerCase().split(/\s+/).filter(Boolean), hits = HELP.filter(h => words.every(w => h.slice(1, 5).join(" ").toLowerCase().includes(w)));
  $("#hpList").innerHTML = hits.map(([id, name, what, where, when]) => `<details class="card hp" id="help-${id}" ${words.length ? "open" : ""}><summary><h2>${name}</h2></summary>
    <p>${what}</p><dl><dt>Where</dt><dd>${where}</dd><dt>When</dt><dd>${when}</dd></dl>${id === "toolbox" ? `<h3>What to give which AI</h3>${helpAis()}` : ""}<button class="btn small" onclick="helpGo('${id}')">Go there</button></details>`).join("") || `<div class="card">${empty("search", "Nothing found", "Try another word, like “notes” or “folder”.")}</div>`;
}
function helpGo(id){ toTop(); HELP.find(h => h[0] === id)[5](); }

// ----------------------------------------------------------- the explanation on each page
function pageHelp(){                   // with every render
  const box = $("#pageHelp"), x = PAGE_HELP[tab], closed = (S.help_closed || []).includes(tab), q = $("#titleHelp");
  const btn = !x || !S.logged_in ? "" : `<button class="helpq" title="${x[0]}" aria-label="${x[0]}" aria-expanded="${!closed}" onclick="pageHelpSet(${closed})">?</button>`;
  if (q.dataset.was !== btn){ q.innerHTML = btn; q.dataset.was = btn; }
  const html = !btn || closed ? "" : `<div class="card"><div class="cardhead"><h2>${x[0]}</h2><button class="link icbtn" title="Close this explanation" aria-label="Close this explanation" onclick="pageHelpSet(false)">${icon("x")}</button></div>
      <p>${x[1]}</p><button class="link" onclick="openHelpAt('${tab}')">More in Help</button></div>`;
  if (box.dataset.was !== html){ box.innerHTML = html; box.dataset.was = html; }
}
async function pageHelpSet(open){
  const t = tab, was = S.help_closed || []; S.help_closed = open ? was.filter(x => x !== t) : [...was, t];
  pageHelp(); $("#titleHelp button")?.focus({preventScroll: true}); await api("settings", {help_closed: S.help_closed}).catch(() => {});
}

// ----------------------------------------------------------- the tour: it only looks, it saves nothing
const TOUR_STEPS = [
  ["home", "#side", "The menu", "Home, your courses, Search and Export. At the bottom: which semester you're in, and Settings."],
  ["home", ".tiles, #t-home .card", "Home", "A tile for each course: what's new, how much you've studied and the next deadline. Click one to see its files."],
  ["home", "#checkBtn", "Check now", "Looks for new files on the CMS and tells you what it found. The app also does this by itself while it's running."],
  ["home", "#findBtn", "Find anything", "Type a file, a course or something to do. Ctrl + K opens it from everywhere."],
  ["files", "#filesTable, #t-files .card", "Your files", "Click a file to read it here, double-click it for the whole window. You can highlight and write on it, and open a sheet next to its solution."],
  ["search", "#t-search .card", "Search", "Finds a word inside all your files and opens the right page."],
  ["toolbox", "#t-toolbox .card", "Export", "Gets a course ready for the AI you use, or makes one PDF for you to study from."],
  ["home", "#actBtn", "Activity", "Everything the app changed in your folder, with Undo."],
];
function startTour(){ closeModals(); setFull(false); TOUR = {n: 0}; tourDraw(); }
function tourEnd(done){ TOUR = null; $("#tour").hidden = true; showTab("home"); toast(done ? "That's it. Press F1 any time for Help." : "Tour closed. You find it in Help (F1)."); }
function tourMove(by){ if (TOUR.n + by >= TOUR_STEPS.length) return tourEnd(true); TOUR.n = Math.max(0, TOUR.n + by); tourDraw(); }
function tourDraw(){
  const [t, , head, text] = TOUR_STEPS[TOUR.n], last = TOUR.n === TOUR_STEPS.length - 1;
  if (tab !== t) showTab(t);
  $("#tour").hidden = false;
  $("#tourCard").innerHTML = `<h2>${head}</h2><p>${text}</p><div class="btns"><span class="muted"><span class="num">${TOUR.n + 1}</span> of <span class="num">${TOUR_STEPS.length}</span></span><span class="grow"></span>
    ${last ? "" : `<button class="link" onclick="tourEnd(false)">Skip</button>`}<button class="btn small" onclick="tourMove(-1)" ${TOUR.n ? "" : "disabled"}>Back</button><button class="btn small primary" id="tourNext" onclick="tourMove(1)">${last ? "Done" : "Next"}</button></div>`;
  TOUR.seen = null; tourPlace(); $("#tourNext").focus({preventScroll: true});
}
const tourTarget = () => TOUR_STEPS[TOUR.n][1].split(", ").map(q => [...document.querySelectorAll(q)].find(e => e.offsetParent && e.offsetHeight)).find(Boolean);
function tourPlace(){                  // also while the page is still filling in
  if (!TOUR) return;
  const el = tourTarget() || $("#content"), W = innerWidth, H = innerHeight, box = $("#tourBox"), card = $("#tourCard");
  const bar = el.closest("#titlebar") ? 0 : $("#titlebar").getBoundingClientRect().bottom;
  if (TOUR.seen !== el){                // each step from the top of its page, then down only as far as needed
    TOUR.seen = el; toTop();
    const r = el.getBoundingClientRect(); if (!el.closest("#side, #titlebar") && r.bottom > H - 16) $("main").scrollBy(0, Math.max(0, Math.min(r.bottom - H + 16, r.top - bar - 16)));
  }
  const r = el.getBoundingClientRect(), x = Math.max(4, r.left - 6), y = Math.max(bar + 4, r.top - 6), w = Math.min(W - 4, r.right + 6) - x, h = Math.max(30, Math.min(H - 4, r.bottom + 6) - y);
  Object.assign(box.style, {left: x + "px", top: y + "px", width: w + "px", height: h + "px"});
  const cw = card.offsetWidth, ch = card.offsetHeight;
  const [cx, cy] = x + w + cw + 24 < W ? [x + w + 12, y] : y + h + ch + 24 < H ? [x, y + h + 12] : y - ch - 12 > 0 ? [x, y - ch - 12] : [W - cw - 24, H - ch - 24];
  card.style.left = Math.max(12, Math.min(cx, W - cw - 12)) + "px"; card.style.top = Math.max(12, Math.min(cy, H - ch - 12)) + "px";
  requestAnimationFrame(tourPlace);
}
document.addEventListener("keydown", e => {            // before the page's own shortcuts
  if (TOUR){
    if (e.key === "Tab"){ const all = [...document.querySelectorAll("#tourCard button:not(:disabled)")], n = all.indexOf(document.activeElement); e.preventDefault(); all[(n + (e.shiftKey ? -1 : 1) + all.length) % all.length].focus(); }
    else if (e.key === "Escape") tourEnd(false);
    else if (e.key === "ArrowRight") tourMove(1);
    else if (e.key === "ArrowLeft") tourMove(-1);
    else if (e.key === "Enter" || e.key === " "){ e.stopPropagation(); return; }         // the button you're on
    e.preventDefault(); e.stopPropagation();
  } else if (e.key === "F1"){
    e.preventDefault(); e.stopPropagation();
    if (!document.querySelector(".modal.show")){ setFull(false); openHelpAt(); }
  }
}, true);
