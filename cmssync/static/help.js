// SPDX-License-Identifier: GPL-3.0-or-later
// CMS Sync: the Help page (F1 or the ? at the top), the short explanation on each page, and the tour. All of it is in the app: no website.
let helpQ = "", TOUR = null, tourNext = false;       // the Help search; the tour's step {n}; start the tour when the open dialog closes

// [id, name, what it does, where it is, when to use it, go there]
const HELP = [
  ["home", "Home", "Shows what's new since your last visit, your next deadlines, and a card for each course with what's waiting and how much you've studied.", "The first page in the sidebar.", "Start here each time. The line at the top says what matters most today.", () => showTab("home")],
  ["files", "Files", "Lists every file on the CMS by course and week, with its state: New, Updated, Waiting, Needs review or Have it. You can download one file, the ones you tick, or everything that's waiting.", "Files in the sidebar. A course card on Home opens it for that course.", "When you want to get, open, rename or tick off files.", () => showTab("files")],
  ["viewer", "Reading and writing on PDFs", "Opens PDFs inside the app and remembers your page. You can highlight, type, draw and erase, and save a copy with your notes. Your own file never changes. PowerPoint, Word and Excel files open too if Microsoft Office is installed.", "Click a file in Files.", "When you read lectures or solve sheets and want your notes on the page.", () => showTab("files")],
  ["search", "Search", "Finds words inside all your files, not only in their names. It shows the page and the sentence, and opens right there. A scanned page has no text to search.", "Search in the sidebar, or Ctrl + Shift + F.", "When you remember a word but not the lecture it was in.", () => showTab("search")],
  ["pairs", "Sheet + Solution", "Shows a sheet and its solution next to each other. They're matched by their names, and you can pair any two files yourself.", "Open a sheet in Files and press the two-columns button above the page.", "When you check your answers.", () => showTab("files")],
  ["bundle", "Exam bundle", "Makes one PDF from the lectures, sheets and solutions you choose, with a table of contents you can click. You can put several slides on a page to print less.", "“Make exam bundle” in Files, or “Make bundle” on a Home card with an exam coming.", "Before an exam, to study or print everything in one file.", () => showTab("files")],
  ["toolbox", "AI toolbox", "Prepares a course for Gemini, ChatGPT, Claude or NotebookLM in the size that AI can take: PDFs, plain text, a folder or a zip. It uploads nothing, you do that yourself.", "AI toolbox in the sidebar.", "When you want an AI to explain, summarise or quiz you on your own material.", () => showTab("toolbox")],
  ["deadlines", "Deadlines", "Collects deadlines and exam dates from your courses' announcements. You can correct them and add your own.", "Deadlines in the sidebar. The next ones are also on Home.", "When you plan your week.", () => showTab("deadlines")],
  ["gaps", "Possible gaps", "Points out what seems to be missing, like Sheet 6 when 5 and 7 are there, or a sheet without its solution. It's a guess from the names. “Not a gap” hides one for good.", "On the course cards on Home, and in Files when you choose one course.", "When you want to be sure you have everything, or to ask your teacher.", () => showTab("home")],
  ["courses", "Courses", "Lists your courses with their folder and colour. “Check” decides if the app looks at a course. “Auto” lets its new files download by themselves; it's off until you turn it on.", "Courses in the sidebar.", "When a course should go to another folder, or download by itself.", () => showTab("courses")],
  ["rules", "Rules", "Decides how files are named, for example “Sheet 7(Solution)” becomes “Sheet 7 Solution”. You can change the patterns, make your own rules, and try a title first.", "Rules in the sidebar.", "When you'd like other file names. Files you already have keep theirs.", () => showTab("rules")],
  ["layouts", "Folder layouts", "Decides how folders are arranged: by course, by type, by week, or your own way. You can also move the files you already have. You see every move first, and can undo it.", "At the top of Rules.", "When you want a different order in your folder.", () => { showTab("rules"); flash($("#layoutCard"), "start"); }],
  ["semesters", "Semesters", "Keeps each semester apart, with its own folder, files, notes and deadlines. When a new one starts, the old one becomes an archive you can still read.", "The box at the top of the sidebar, and Semesters in Settings.", "When a new semester starts, or to look something up in an old one.", () => { showTab("settings"); flash($("#semCard"), "start"); }],
  ["backups", "Backups", "Saves your notes, studied ticks, deadlines and settings in one small file per semester, once a day. Your password and the course files aren't in it. “Restore from backup” brings them back.", "Backups in Settings.", "Choose a OneDrive or Google Drive folder once, and a broken laptop doesn't cost you your notes.", () => { showTab("settings"); flash($("#backupCard"), "start"); }],
  ["activity", "Activity and Undo", "Lists everything the app changed in your folder. Undo puts it back. A file you undo goes to the Recycle Bin, and old versions of updated files are kept.", "Activity in the sidebar.", "When a file isn't where you expect it, or you want something back.", () => showTab("activity")],
  ["settings", "Settings", "Your login, main folder, automatic checks, pop-ups, the light or dark look, your name for the greeting, and what each AI can take.", "Settings, the last page in the sidebar.", "When you want the app to behave differently.", () => showTab("settings")],
  ["tray", "The icon near the clock", "Closing the window doesn't stop the app: it stays near the clock and keeps checking. Right-click the icon to check now, pause the checks or quit. Click it to open the window.", "At the right end of the Windows taskbar, maybe behind the small arrow.", "Leave it there to hear about new files. Choose Quit to stop it completely.", () => { showTab("settings"); window.scrollTo(0, 0); }],
  ["remove", "Removing CMS Sync", "Takes away what the app added to Windows: the start with Windows, the shortcuts, the daily task and your saved password. The app's own data goes only if you tick that. Your course files and backups are never touched.", "“Remove CMS Sync from this PC” near the end of Settings.", "When you don't want the app any more. Afterwards you delete CMSSync.exe yourself.", () => { showTab("settings"); flash($("#removeCard"), "start"); }],
];

// the short explanation on each page; the AI toolbox has its own
const PAGE_HELP = {
  home: ["What's on Home?", "New and changed files, your next deadlines and one card per course. Click a card to see that course's files. <b>Check now</b> looks for new files on the CMS."],
  files: ["What can I do in Files?", "Every file on the CMS, by week. <b>Waiting</b> means it's not on your laptop yet. Tick files and download them, or click one to read it here. Tick the circle when you've studied it."],
  search: ["How does Search work?", "Type a word or a few. The app looks inside all your files and shows the page and the sentence. Click a result to open it there. Scanned pages have no text, so they aren't found."],
  deadlines: ["Where do these dates come from?", "From your courses' announcements on the CMS. Dates can be wrong or missing there, so correct them with the pencil and add your own."],
  activity: ["What is Activity?", "Everything the app changed in your folder, newest first. <b>Undo</b> puts it back."],
  rules: ["What are Rules for?", "At the top you choose how folders are arranged. Below that, how files are named. The defaults work for most courses, so you only need this page if you want something else."],
  courses: ["What can I change here?", "The folder and colour of each course, and whether the app checks it. With <b>Auto</b> on, a course's new files download by themselves. With Auto off they wait for you."],
  settings: ["What's in Settings?", "Your login, folder, automatic checks, backups, how the app looks and what it calls you. “Run setup again” near the end leads you through the main ones."],
};

// ----------------------------------------------------------- Help
function openHelpAt(id){ helpQ = ""; $("#hpBox")?.blur(); showTab("help"); if (id) flash($("#help-" + id), "start"); else window.scrollTo(0, 0); }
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
  $("#hpList").innerHTML = hits.map(([id, name, what, where, when]) => `<div class="card hp" id="help-${id}"><div class="cardhead"><h2>${name}</h2><span class="grow"></span><button class="btn small" onclick="helpGo('${id}')">Go there</button></div>
    <p>${what}</p><dl><dt>Where</dt><dd>${where}</dd><dt>When</dt><dd>${when}</dd></dl></div>`).join("") || `<div class="card">${empty("search", "Nothing found", "Try another word, like “notes” or “folder”.")}</div>`;
}
function helpGo(id){ window.scrollTo(0, 0); HELP.find(h => h[0] === id)[5](); }

// ----------------------------------------------------------- the explanation on each page
function pageHelp(){                   // with every render
  const box = $("#pageHelp"), x = PAGE_HELP[tab], closed = (S.help_closed || []).includes(tab);
  const html = !x || !S.logged_in ? "" : closed ? `<button class="helpq" title="${x[0]}" aria-label="${x[0]}" onclick="pageHelpSet(true)">?</button>`
    : `<div class="card"><div class="cardhead"><h2>${x[0]}</h2><button class="link icbtn" title="Close this explanation" aria-label="Close this explanation" onclick="pageHelpSet(false)">${icon("x")}</button></div>
      <p>${x[1]}</p><button class="link" onclick="openHelpAt('${tab}')">More in Help</button></div>`;
  box.className = closed ? "closed" : "";
  if (box.dataset.was !== html){ box.innerHTML = html; box.dataset.was = html; }
}
async function pageHelpSet(open){
  const t = tab, was = S.help_closed || []; S.help_closed = open ? was.filter(x => x !== t) : [...was, t];
  pageHelp(); await api("settings", {help_closed: S.help_closed}).catch(() => {});
}

// ----------------------------------------------------------- the tour: it only looks, it saves nothing
const TOUR_STEPS = [
  ["home", "#side", "The sidebar", "All pages are here. At the top you see which semester you're in."],
  ["home", ".courses, #newsCard, #t-home .card", "Home", "What's new, and a card for each course. Click a card to see its files."],
  ["home", "#checkBtn", "Check now", "Looks for new files on the CMS. The app also does this by itself while it's running."],
  ["files", "#filesMain .chips, #t-files .card", "Files", "Every file on the CMS. Choose a course, or show only what's new or waiting."],
  ["files", "#filesTable, #t-files .card", "Reading files", "Click a file to read it right here. You can highlight and write on it, and open a sheet next to its solution."],
  ["search", "#t-search .card", "Search", "Finds a word inside all your files and opens the right page."],
  ["toolbox", "#tbxAi, #t-toolbox .card", "AI toolbox", "Gets a course ready for the AI you use, in the right size."],
  ["settings", "#t-settings .card", "Settings", "Your login, folder, checks and backups. You can run the setup again here."],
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
  tourTarget()?.scrollIntoView({block: "nearest"}); tourPlace(); $("#tourNext").focus({preventScroll: true});
}
const tourTarget = () => TOUR_STEPS[TOUR.n][1].split(", ").map(q => [...document.querySelectorAll(q)].find(e => e.offsetParent && e.offsetHeight)).find(Boolean);
function tourPlace(){                  // also while the page is still filling in
  if (!TOUR) return;
  const el = tourTarget() || $("#content"), r = el.getBoundingClientRect(), W = innerWidth, H = innerHeight, box = $("#tourBox"), card = $("#tourCard");
  const x = Math.max(4, r.left - 6), y = Math.max(4, r.top - 6), w = Math.min(W - 4, r.right + 6) - x, h = Math.max(30, Math.min(H - 4, r.bottom + 6) - y);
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
