// SPDX-License-Identifier: GPL-3.0-or-later
// CMS Sync: the setup for somebody new, one step at a time (firstrun.py decides when it shows). The first time each step
// is saved when you go on. "Run setup again" (Settings) only collects your answers in SU.d and saves them at Finish.
let SU = null;             // {step, again, d: your answers so far, busy, find: folders found, ways}; null: closed
let suOffered = false;     // opens by itself once per start, until it's finished
const SU_STEPS = [["welcome", "Welcome to CMS Sync"], ["login", "Log in"], ["semester", "Your semester and its folder"], ["layout", "Folders and file names"],
  ["courses", "Your courses"], ["check", "The first check"], ["running", "Automatic checks and backups"], ["finish", "All set"]];
const SU_OLD = {folder: "semester", names: "layout", backup: "running", ai: "finish"};      // steps of version 1.0, if you stopped half way
const suName = () => SU_STEPS[SU.step][0];
const suGo = name => { SU.step = SU_STEPS.findIndex(x => x[0] === name); suDraw(true); };
const suVal = (k, now) => k in SU.d ? SU.d[k] : now;       // your answer, else how it is now
const suNumber = () => suVal("number", S.semester.number);
const suFolderFixed = () => !!S.root_folder && (SU.again || !!S.last_sync || S.progress.running);

function offerSetup(){                 // after every load
  if (suOffered || S.setup === "done" || locked()) return;
  suOffered = true; openSetup(false);
}
function openSetup(again){
  SU = {step: again ? 0 : Math.max(0, SU_STEPS.findIndex(x => x[0] === (SU_OLD[S.setup] || S.setup))), again, d: {}, busy: false, find: null, ways: ""};
  $("#setupModal").classList.add("show"); suDraw(true);      // shown first: a hidden button can't be focused
}
function suClosed(){                   // Esc or the X, from closeModals
  if (!SU) return;
  toast(SU.again ? "Closed. Nothing was changed." : "The setup goes on from here next time, or press Continue the setup.");
  SU = null; renderHeader(); render();
}
function suClose(){ if (!SU?.busy) closeModals(); }
function suStay(){ if (!SU.again){ S.setup = suName(); api("settings", {setup: suName()}).catch(() => {}); } }     // closed half way: it goes on from here
function suMove(by){ if (SU.busy) return; SU.step += by; suDraw(true); suStay(); }
async function suNext(){
  if (SU.busy) return;
  const me = SU, name = suName();
  suBusy(true);
  try {
    if (name === "finish") return await suFinish();
    if (SU_TEST[name] && await SU_TEST[name]() === false) return;
    if (!SU.again && SU_SAVE[name]){ await SU_SAVE[name](); await load(); }
  } catch(e){ return; }                // act() already said why
  finally { if (SU === me) suBusy(false); }
  if (SU === me && suName() === name) suMove(1);
}
function suBusy(on){ SU.busy = on; $("#suBtns").inert = $("#suBody").inert = on; $("#suBusy").textContent = on ? "One moment…" : ""; }
async function suFinish(){
  for (const name of SU.again ? Object.keys(SU_SAVE) : ["finish"]){       // stops at the first problem, at its own step
    try { await SU_SAVE[name](); } catch(e){ await load(); suGo(name); throw e; }
    await load();
  }
  await act(() => api("settings", {setup: "done"}));
  const tour = suVal("tour", !SU.again);
  S.setup = "done"; SU = null; closeModals(); await load(); showTab("home");
  if (!tour) return toast("All set");
  if (S.whats_new) tourNext = true; else startTour();        // the welcome dialog first
}

// ----------------------------------------------------------- checks before going on. false: stay here
const suAsksLogin = () => !(S.logged_in && !SU.d.relogin) && !SU.d.tested;
const suRoot = () => suVal("root", S.root_folder || SU.find?.found?.[0]?.path || SU.find?.path || "");      // the folder you have already comes first
const SU_TEST = {
  async login(){
    if (!suAsksLogin()) return true;
    if (!$("#suUser").value.trim() || !$("#suPass").value){ toast("Type your username and password, or press Later."); return false; }
    return await suLogin();
  },
  async semester(){
    const n = SU.d.number;
    if (n !== undefined && !(Number.isInteger(n) && n >= 1 && n <= 20)){ toast("Type your semester's number, from 1 to 20."); return false; }
    if (suFolderFixed()) return;
    const f = suRoot();
    if (!f.trim()){ toast("Choose or type a folder."); return false; }
    SU.d.root = (await act(() => api("setup/folder", {path: f}))).path;
  },
};
async function suLogin(){               // a real login; nothing is downloaded. true: it worked
  const b = {username: $("#suUser").value, password: $("#suPass").value, remember: true}, out = $("#suLogin");
  suBusy(true); out.innerHTML = `<p class="muted">Logging in to the CMS…</p>`;
  try {
    const r = await api("login", SU.again ? {...b, test: true} : b);
    if (SU.again) Object.assign(SU.d, {login: b, tested: r.courses});        // only in this page's memory, until Finish
    else { SU.d.tested = r.courses; delete SU.d.relogin; await load(); }
    if (r.warning || r.saved === false) toast(r.warning ? "⚠ " + r.warning : "Windows couldn't save the password: you'll need to log in each time.");
    return true;
  } catch(e){ out.innerHTML = `<div class="err" role="alert">${esc(e.message)}</div>`; return false; }
  finally { if (SU) suBusy(false); }
}

// ----------------------------------------------------------- saving, only what's different from now
const suSettings = async b => { const out = Object.fromEntries(Object.entries(b).filter(([, v]) => v !== undefined)); if (Object.keys(out).length) await act(() => api("settings", out)); };
const suForget = (...keys) => keys.forEach(k => delete SU.d[k]);
const SU_SAVE = {
  async login(){
    if (!SU.d.login) return;
    const r = await act(() => api("login", SU.d.login)); suForget("login", "relogin");
    if (r.warning || r.saved === false) toast(r.warning ? "⚠ " + r.warning : "Windows couldn't save the password: you'll need to log in each time.");
  },
  async semester(){
    const n = SU.d.number;
    if (n !== undefined && n !== S.semester.number) await act(() => api(`semesters/${S.semester.id}`, {number: n, name: "Semester " + n}));
    suForget("number");
    if (suFolderFixed() || SU.d.root === undefined) return;
    if (SU.d.root !== S.root_folder){
      await act(() => api("settings", {root_folder: SU.d.root}));
      const r = await act(() => api("rescan", {}));
      if (r.hashed) toast(`${r.hashed} files found in it. They'll be recognised.`);
    }
    suForget("root");
  },
  async layout(){
    if (SU.d.layout !== undefined && SU.d.layout !== S.layout.preset){ await act(() => api("layout", {layout: {preset: SU.d.layout, custom: S.layout.custom, types: S.layout.types}})); LAY = null; }
    suForget("layout");
  },
  async courses(){
    const out = {};
    for (const [k, v] of Object.entries(SU.d.courses || {})){
      const c = S.courses[k], x = {}; if (!c) continue;
      if (v.folder?.trim() && v.folder.trim() !== (c.folder || c.code)) x.folder = v.folder.trim();
      if (v.auto !== undefined && v.auto !== (c.auto === true)) x.auto = v.auto;
      if (Object.keys(x).length) out[k] = x;
    }
    if (Object.keys(out).length) await act(() => api("courses", out));
    suForget("courses");
  },
  async running(){ await suSettings({start_with_windows: SU.d.start, auto_check: SU.d.auto, check_every_hours: SU.d.hours, check_on_open: SU.d.open, notify_new: SU.d.notify}); 
    await suSettings({backup_auto: SU.d.bkOn, backup_folder: SU.d.bk}); suForget("start", "auto", "hours", "open", "notify", "bkOn", "bk"); },
  async finish(){ await suSettings({display_name: SU.d.name}); suForget("name"); },
};

// ----------------------------------------------------------- the steps: [why it's asked, what's shown]
const suBox = (key, now, label) => `<label class="row"><input type="checkbox" ${suVal(key, now) ? "checked" : ""} onchange="SU.d.${key}=this.checked"> ${label}</label>`;
const suCourse = (k, x) => ((SU.d.courses = SU.d.courses || {})[k] = {...SU.d.courses[k], ...x});
const suMissing = (name, text) => `<p>${text} <button class="link" onclick="suGo('${name}')">Go to that step</button></p>`;
const SU_PAGE = {
  welcome: () => ["", `<ul class="sulist"><li>It gets your course files from the GUC CMS and gives them clear names.</li><li>It puts them in the right folder and tells you when something is new.</li><li>You read, search and study them here.</li></ul>
    <div class="sunote">It runs only on this PC, and nothing downloads until you choose it. Your password stays in Windows Credential Manager and is only sent to the CMS.</div>
    <p class="hint">${SU.again ? "Your current choices are filled in. Nothing changes until you press Finish." : "About three minutes. You can change everything later in Settings."}</p>
    ${SU.again ? "" : `<button class="link" onclick="suNever()">I'll set it up myself: don't show this again</button>`}`],
  login: () => ["The CMS only shows your courses after you log in.", S.logged_in && !SU.d.relogin
    ? `<p>${icon("circle-check")} Logged in as <b>${esc(S.username)}</b>${Object.keys(S.courses).length ? `, ${plural(Object.keys(S.courses).length, "course")} found` : ""}.</p>${SU.again ? `<p class="hint">For another account, log out in Settings first.</p>` : `<button class="link" onclick="SU.d.relogin=true;suDraw(true)">Use another account</button>`}`
    : SU.again && SU.d.tested ? `<p>${icon("circle-check")} The login works. It's saved when you press Finish.</p><button class="link" onclick="suForget('tested','login');suDraw(true)">Type it again</button>`
    : `<label class="row" style="display:block">GUC username<input type="text" id="suUser" value="${esc(S.username)}" autocomplete="username"></label>
      <label class="row" style="display:block">Password<input type="password" id="suPass" style="width:100%" autocomplete="current-password"></label>
      <p class="hint">Use your normal GUC login. The password is kept in Windows Credential Manager, never in a file. Logging in downloads nothing.</p><div id="suLogin" style="margin-top:10px"></div>`],
  semester: () => ["Each semester has its own folder, files, notes and deadlines.", `<label class="row">Which semester are you in? <input type="number" id="suNo" min="1" max="20" style="width:90px" value="${suNumber() ?? ""}" oninput="suNoTyped(this.value)">${S.semester.cms ? ` <span class="muted">The CMS calls it ${esc(S.semester.cms)}.</span>` : ""}</label>
    <div id="suFolders">${suFolders()}</div>`],
  layout: () => { const now = suVal("layout", S.layout.preset); return ["So you find a file where you'd look for it.", `<div class="grid2"><div>${LAYOUTS.filter(([k]) => k !== "custom" || S.layout.preset === "custom").map(([k, name]) =>
      `<label class="row"><input type="radio" name="suLay" ${now === k ? "checked" : ""} onchange="SU.d.layout='${k}';$('#suTree').textContent=suTree('${k}')"> ${name}</label>`).join("")}</div><pre id="suTree">${esc(suTree(now))}</pre></div>
    <p class="hint">For files that download from now on. Files you have stay where they are, with the names you gave them.</p>${suNames()}`]; },
  courses: () => { const keys = Object.keys(S.courses); return ["So the files of each course go to the right folder. If you had one already, it is filled in.", !keys.length ? suMissing("login", "Your courses appear here after you log in.")
    : `<table><thead><tr><th>Course</th><th>Folder</th><th>Auto</th></tr></thead><tbody>${keys.map(k => { const c = S.courses[k], d = SU.d.courses?.[k] || {}; return `<tr><td><b>${esc(c.code)}</b><div class="muted">${esc(c.name || "")}</div></td>
      <td><input type="text" aria-label="Folder for ${esc(c.code)}" value="${esc(d.folder ?? (c.folder || c.code))}" oninput="suCourse('${k}',{folder:this.value})"><div class="muted">${esc(c.folder_reason || "")}</div></td>
      <td><input type="checkbox" class="switch" role="switch" aria-label="Auto for ${esc(c.code)}" ${(d.auto ?? c.auto === true) ? "checked" : ""} onchange="suCourse('${k}',{auto:this.checked})"></td></tr>`; }).join("")}</tbody></table>
    <p class="hint"><b>Auto</b> means new files of that course download by themselves. While it's off they're listed as Waiting until you press Download.</p>`]; },
  check: () => {
    const why = "To see what's on the CMS and which files you already have.";
    if (!S.logged_in) return [why, suMissing("login", "The first check needs your login.")];
    if (!S.root_folder) return [why, suMissing("semester", "The first check needs your main folder.")];
    if (SU.again) return [why, `<div id="suCheck"></div><p class="hint">Press Check now any time to look again.</p>`];
    return [why, `<div id="suCheck"></div>${S.last_sync && !S.progress.running ? "" : `<p class="hint">This check only looks: it downloads nothing. It also reads the deadlines in your course announcements. It can't see exam schedules or seats, so you add exam dates yourself.</p>`}`];
  },
  running: () => ["So you hear about new files without looking for them.", `${S.can_shortcut ? suBox("start", S.shortcuts.startup, "Start with Windows (quietly, near the clock)") + `<p class="hint subhint">${START_NOTE}</p>` : ""}
    <div style="display:flex;align-items:center;gap:8px"><label class="row"><input type="checkbox" ${suVal("auto", S.auto_check) ? "checked" : ""} onchange="SU.d.auto=this.checked;suDraw()"> Check while it's running, every</label> <select aria-label="How often" ${suVal("auto", S.auto_check) ? "" : "disabled"} onchange="SU.d.hours=+this.value">${S.check_hours.map(h => `<option value="${h}" ${h === suVal("hours", S.check_every_hours) ? "selected" : ""}>${h} hour${h > 1 ? "s" : ""}</option>`).join("")}</select></div>
    ${suBox("open", S.check_on_open !== false, "Check when the app opens")}${suBox("notify", S.notify_new, "Windows pop-up when new files arrive")}
    <p class="hint">Closing the window doesn't stop the app: it stays near the clock. Right-click its icon to quit.</p>
    <h3>Backups</h3><p class="hint">Your notes, studied ticks and deadlines exist only on this PC.</p>${suBox("bkOn", S.backup.auto, "Make a small backup once a day")}
    <label class="row" for="suBk">Where</label><div style="display:flex;gap:6px"><input type="text" id="suBk" value="${esc(suVal("bk", S.backup.chosen))}" placeholder="In your semester folder" oninput="SU.d.bk=this.value"><button class="btn" onclick="suBrowse('bk','suBk')">Browse…</button></div>
    <p class="hint">Leave it empty to keep them in your semester folder. A OneDrive or Google Drive folder survives a broken PC. Your password and the course files aren't in it.</p>`],
  finish: () => {
    const yes = (ok, text, name) => `<li>${icon(ok ? "circle-check" : "circle")}<span>${text}</span><button class="link" onclick="suGo('${name}')">Change</button></li>`;
    const n = suNumber(), root = suFolderFixed() ? S.root_folder : suVal("root", S.root_folder), auto = Object.entries(S.courses).filter(([k, c]) => SU.d.courses?.[k]?.auto ?? c.auto === true).length;
    return [SU.again ? "Look it over. Finish saves it." : "Look it over. You can change everything later.", `<ul class="sudone">
      ${yes(S.logged_in || SU.d.tested, S.logged_in ? `Logged in as ${esc(S.username)}` : SU.d.tested ? "The login works" : "Not logged in yet", "login")}
      ${yes(n !== null, n !== null ? `Semester ${n}` : "No semester number yet", "semester")}
      ${yes(!!root, root ? pathHtml(root) : "No main folder yet", "semester")}
      ${yes(true, LAYOUTS.find(x => x[0] === suVal("layout", S.layout.preset))[1], "layout")}
      ${yes(!!Object.keys(S.courses).length, `${plural(Object.keys(S.courses).length, "course")}, Auto on for ${auto}`, "courses")}
      ${yes(!!S.last_sync, S.progress.running ? "Checking or downloading right now" : S.last_sync ? "First check done" : "No check yet", "check")}
      ${yes(suVal("auto", S.auto_check), suVal("auto", S.auto_check) ? `Checks every ${suVal("hours", S.check_every_hours)} hours while it's running` : "No automatic checks", "running")}
      ${yes(suVal("bkOn", S.backup.auto), suVal("bkOn", S.backup.auto) ? "Daily backup" : "No daily backup", "running")}</ul>
      <label class="row">What should we call you? (optional) <input type="text" id="suWho" maxlength="40" style="width:180px" placeholder="${esc(S.profile.auto)}" value="${esc(suVal("name", S.profile.name))}" oninput="SU.d.name=this.value"></label>
      <label class="row"><input type="checkbox" ${suVal("tour", !SU.again) ? "checked" : ""} onchange="SU.d.tour=this.checked"> Take a short tour of the app now</label>`];
  },
};
async function suNever(){ await act(() => api("settings", {setup: "done"})); S.setup = "done"; SU = null; closeModals(); render(); toast("OK. Settings has “Run setup again” if you want it."); }

// ----------------------------------------------------------- folder, tree, title, check
async function suBrowse(key, id){ const r = await act(() => api("browse-folder", {what: "any"})); if (r.path && SU){ SU.d[key] = r.path; const i = $("#" + id); if (i) i.value = r.path; if (key === "root") suRootTyped(r.path); } else if (r.error) toast("⚠ " + r.error); }
let suNoTimer = 0;
function suNoTyped(v){ SU.d.number = v === "" ? undefined : +v; SU.find = null; clearTimeout(suNoTimer); suNoTimer = setTimeout(() => { if (SU && !suFolderFixed()) suFind(); }, 400); }
function suFolders(){                   // the folder part of the semester step: drawn again when folders were found
  const why = `<h3>Main folder</h3><p class="hint">Everything you download goes in here, sorted by course.</p>`;
  if (suFolderFixed()) return `${why}<p><b>${pathHtml(S.root_folder)}</b></p><p class="hint">Your files are already in it. To use another folder, choose Settings → Folders & rules.</p>`;
  const f = suRoot(), found = SU.find?.found || [], fresh = SU.find?.path, all = [...found.map(x => x.path), ...(fresh ? [fresh] : [])];
  const pick = (path, text) => `<label class="row suPath"><input type="radio" name="suRootPick" ${f === path ? "checked" : ""} value="${esc(path)}" onchange="suPickRoot(this.value)"><span>${text}</span></label>`;
  return `${why}${found.map(x => pick(x.path, `<b>${pathHtml(x.path)}</b><br><span class="muted">You have this one already: ${plural(x.files, "file")}${x.folders.length ? ` in ${x.folders.map(esc).join(", ")}` : ""}. They're recognised, none are moved or renamed.</span>`)).join("")}
    ${fresh && found.length ? pick(fresh, `A new folder: <b>${pathHtml(fresh)}</b>`) : ""}
    <label class="row" for="suRoot">${found.length ? "Or another folder" : "Folder"}</label><div style="display:flex;gap:6px"><input type="text" id="suRoot" value="${esc(found.length && all.includes(f) ? "" : f)}" oninput="suRootTyped(this.value)"><button class="btn" onclick="suBrowse('root','suRoot')">Browse…</button></div>
    <p id="suLook" class="hint" role="status"></p>${found.length ? "" : `<p class="hint">Already have a semester folder with course files? Choose that one, and nothing is downloaded twice.</p>`}`;
}
function suRootTyped(v){                // a folder of your own instead of the ones above; empty: back to the first
  if (v.trim()) SU.d.root = v; else delete SU.d.root;
  document.querySelectorAll("[name=suRootPick]").forEach(x => x.checked = x.value === suRoot()); suLookSoon();
}
function suPickRoot(path){ SU.d.root = path; $("#suRoot").value = ""; $("#suLook").textContent = ""; }
function suNames(){
  const codes = [...new Set(Object.values(S.courses).map(c => c.code))];
  return `<h3>File names</h3><p>Titles on the CMS are messy, so files get short, clear names: <code>Sheet 7(Solution) [Updated]</code> becomes <b>Sheet 7 Solution.pdf</b>. Try one:</p>
    <div style="display:flex;gap:6px">${codes.length ? `<select id="suTryC" aria-label="Course" style="width:auto;min-width:110px;flex:none">${codes.map(c => `<option>${esc(c)}</option>`).join("")}</select>` : ""}<input type="text" id="suTry" aria-label="A title from the CMS" value="Sheet 7(Solution) [Updated]"><button class="btn" onclick="suTryIt()">Try</button></div>
    <p id="suTryOut" class="path" role="status"></p>`;
}
async function suFind(){                // once per number: a folder to suggest, and ones you may have already
  const me = SU; SU.find = {path: "", found: []};
  const r = await api("setup/folders?number=" + (suNumber() ?? 1)).catch(() => null);
  if (r && SU === me){ SU.find = r; if ($("#suFolders") && !(document.activeElement?.id === "suRoot" && $("#suRoot").value)){ const at = document.activeElement?.id; $("#suFolders").innerHTML = suFolders(); if (at === "suRoot") $("#suRoot").focus(); suLook(); } }
}
let suTimer = 0;
function suLookSoon(){ $("#suLook").textContent = ""; clearTimeout(suTimer); suTimer = setTimeout(suLook, 500); }
async function suLook(){
  const box = $("#suLook"), f = $("#suRoot")?.value; if (!box || !f?.trim()) return;
  let t; try { const r = await api("setup/folder", {path: f}); t = !r.exists ? "This folder will be made." : r.files ? `${r.files} files in it. They'll be recognised; none are moved or renamed.` : "This folder is there, without course files."; } catch(e){ t = e.message; }
  if ($("#suLook") === box && $("#suRoot").value === f) box.textContent = t;
}
function suTree(preset){                // a few files, as this layout would put them
  const names = Object.keys(S.courses).slice(0, 2).map(courseLabel), pattern = preset === "custom" ? layPattern(S.layout) : LAYOUTS.find(x => x[0] === preset)[2], tree = {};
  for (const c of names.length === 2 ? names : ["Physics", "Statistics"]) for (const [type, f] of [["lecture", "Lecture 1.pdf"], ["sheet", "Sheet 1.pdf"]]){
    let at = tree;
    for (const d of pattern.replaceAll("{course}", c).replaceAll("{type}", S.layout.types[type] || TYPE_FOLDERS[type]).replaceAll("{week}", "Week 1").split("\\").filter(Boolean)) at = at[d] = at[d] || {};
    at[(pattern.includes("{course}") ? "" : c + " - ") + f] = null;
  }
  const draw = (t, pad) => Object.entries(t).map(([k, v], n, all) => { const end = n === all.length - 1; return pad + (end ? "└ " : "├ ") + k + "\n" + (v ? draw(v, pad + (end ? "   " : "│  ")) : ""); }).join("");
  return `Semester ${suNumber() || 5}\n` + draw(tree, "");
}
async function suTryIt(){
  const r = await act(() => api("rules/test", {title: $("#suTry").value, course: $("#suTryC")?.value || "", rules: S.rules}));
  if ($("#suTryOut")) $("#suTryOut").innerHTML = r.status === "ignore" ? "It won't be downloaded." : r.status === "review" ? "The app isn't sure about this one. It would wait for you under Needs review." : `<b>${esc(r.name)}.pdf</b>`;
}
async function suCheckNow(){ await act(() => api("check", {dry_run: true})); wasRunning = true; S.progress = {...S.progress, running: true, kind: "check", step: "Starting…", error: ""}; renderHeader(); suDraw(true); }
const suWaiting = k => ITEMS.filter(i => isWaiting(i) && canGet(i) && (!k || i.course_key === k));
async function suGet(ids){
  if (!ids.length) return toast("Tick a course first.");
  await act(() => api("bulk", {ids}), "Downloading. You can go on with the setup.");
  SU.ways = "started"; wasRunning = true; S.progress = {...S.progress, running: true, kind: "download", step: "Starting…"}; renderHeader(); suDraw(true);
}
const suState = () => [S.progress.running, S.last_sync, S.logged_in, S.progress.error, ITEMS.length].join();
function suTick(){                      // with every renderHeader: how the check is going
  if (!SU || SU.busy || !$("#setupModal").classList.contains("show")) return;
  if (["check", "finish"].includes(suName()) && SU.shown !== suState()) return suDraw(suName() === "check");
  const box = $("#suCheck"); if (!box) return;
  const p = S.progress, all = ITEMS.filter(i => i.status !== "ignored"), have = all.filter(i => i.status === "have" || i.status === "pending_update").length, wait = suWaiting().length, unsure = ITEMS.filter(toReview).length;
  const dates = DL.filter(d => d.source !== "you").length;
  const result = `<div class="sudonecheck">${icon("circle-check")}<div><p class="sures">Found <span class="num">${have}</span> file${have === 1 ? "" : "s"} you already have and <span class="num">${wait}</span> new one${wait === 1 ? "" : "s"}.</p>
    <p class="muted">${dates ? `Also ${plural(dates, "deadline")} in your course announcements. ` : ""}${unsure ? unsure === 1 ? "1 file waits under Needs review: you choose its name." : `<span class="num">${unsure}</span> files wait under Needs review: you choose their names.` : ""}</p></div></div>`;
  const html = p.running ? `<div class="bar"><div style="width:${p.total ? 100 * p.done / p.total : 15}%"></div></div><p class="muted">${esc(p.step || "Checking…")}</p>`
    : p.error ? `<div class="err" role="alert">${esc(p.error)}</div>` : !S.last_sync ? "" : result + (SU.again || SU.ways === "started" || !wait ? "" : SU.ways === "courses"
      ? `<div>${Object.keys(S.courses).filter(k => suWaiting(k).length).map(k => `<label class="row"><input type="checkbox" class="suPick" value="${k}"> ${esc(courseLabel(k))} <span class="muted">${suWaiting(k).length} waiting</span></label>`).join("")}</div><button class="btn" onclick="SU.ways='';suDraw(true)">Back to the choices</button> <button class="btn primary" onclick="suGet([...document.querySelectorAll('.suPick:checked')].flatMap(x=>suWaiting(x.value).map(i=>i.content_id)))">Download these</button>`
      : `<div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn" onclick="SU.ways='courses';suDraw(true)">Choose per course</button><button class="btn primary" onclick="suGet(suWaiting().map(i=>i.content_id))">Download all <span class="num">${wait}</span> now</button></div>`);
  if (box.dataset.was !== html){ box.innerHTML = html; box.dataset.was = html; }
}

function suDraw(focus){
  const name = suName(), n = SU.step, [why, html] = SU_PAGE[name](), first = name === "check" && !SU.again && S.logged_in && S.root_folder && !S.last_sync;
  const ask = name === "login" && suAsksLogin(), wait = name === "check" && !SU.again && S.last_sync && !S.progress.running && SU.ways !== "started" && suWaiting().length;       // Download is the main thing now
  if (name === "semester" && !SU.find && !suFolderFixed()) suFind();
  $("#suDots").innerHTML = SU_STEPS.map((_, i) => `<i class="${i === n ? "on" : i < n ? "was" : ""}"></i>`).join("");
  $("#suDots").setAttribute("aria-label", `Step ${n + 1} of ${SU_STEPS.length}`);
  $("#suHead").textContent = SU_STEPS[n][1]; $("#suWhy").textContent = why; $("#suWhy").hidden = !why; $("#suBody").innerHTML = html;
  $("#suBtns").innerHTML = `<span class="muted">Step <span class="num">${n + 1}</span> of <span class="num">${SU_STEPS.length}</span></span><span class="grow muted" id="suBusy" role="status"></span>
    <button class="btn" onclick="suMove(-1)" ${n ? "" : "disabled"}>Back</button>${first && !S.progress.running ? `<button class="btn" onclick="suMove(1)">Later</button><button class="btn primary" id="suYes" onclick="suCheckNow()">Check now</button>`
    : `${ask ? `<button class="btn" onclick="suMove(1)">Later</button>` : ""}<button class="btn ${wait ? "" : "primary"}" id="suYes" onclick="suNext()">${name === "finish" ? "Finish" : ask ? "Log in" : wait ? "Not now" : "Next"}</button>`}`;
  SU.shown = suState(); suTick(); if (name === "semester") suLook(); if (name === "layout") suTryIt();
  if (focus){ $("#suBody").scrollTop = 0; ($("#suBody input[type=radio][name=suLay]:checked, #suBody input[type=number]") || $("#suBody input[type=text], #suBody input[type=password], #suBody input[type=number], #suBody select") || $("#suYes")).focus(); }
}
document.getElementById("setupModal").addEventListener("keydown", e => {
  if (e.key === "Enter" && !e.target.closest("button, select, a") && !SU?.busy){ e.preventDefault(); e.target.id === "suTry" ? suTryIt() : $("#suYes").click(); }
  if (e.key === "Tab"){                 // stay in the dialog
    const all = [...$("#setupModal").querySelectorAll("button, input, select, a")].filter(x => !x.disabled && x.offsetParent), end = e.shiftKey ? all[0] : all.at(-1);
    if (document.activeElement === end){ e.preventDefault(); (e.shiftKey ? all.at(-1) : all[0]).focus(); }
  }
});
