// SPDX-License-Identifier: GPL-3.0-or-later
// Semesters: the switcher in the menu, the banners at the top (new semester, folder not found, archive),
// and Settings -> Semesters. The page shows one semester at a time (SEM, "" = the active one): every request says which.
let moved = {};             // semester id -> where its folder seems to be now ({path, backups}), asked once
let semHtml = "", zipWas = false;
const locked = () => S.semester.archived;
// in an archived semester only what "Check once more" found can still be downloaded
const canGet = i => !locked() || (S.semester.late && (i.first_seen >= S.semester.late || i.update_seen >= S.semester.late));

async function saveOpenNotes(){ if (V?.ready){ finishNote(V); await saveNotes(V); } }     // while the page's semester is still the same one
async function viewSemester(id){
  await saveOpenNotes();
  sessionStorage.sem = id === S.semesters.find(x => x.active)?.id ? "" : id;
  location.reload();                    // nothing of the other semester stays behind
}
function semMenu(on){ const m = $("#semMenu"); m.hidden = on === undefined ? !m.hidden : !on; $("#semBtn")?.setAttribute("aria-expanded", !m.hidden); if (!m.hidden) m.querySelector("button")?.focus(); }
document.addEventListener("click", e => { if (!e.target.closest("#semPick") && $("#semMenu") && !$("#semMenu").hidden) semMenu(false); });
document.addEventListener("keydown", e => { if (e.key === "Escape" && $("#semMenu") && !$("#semMenu").hidden){ semMenu(false); $("#semBtn").focus(); e.stopPropagation(); } }, true);

const strip = (text, btns = "", cls = "") => `<div class="card strip ${cls}"><div class="grow">${text}</div><div class="btns">${btns}</div></div>`;
function renderSemesters(){             // with every renderHeader: only touches the page when something changed
  const cur = S.semester, one = S.semesters.length < 2, tag = `<span class="stag">Archived</span>`;
  document.body.classList.toggle("archived", cur.archived);
  $("#t-courses").inert = cur.archived;
  const f = S.new_semester, j = S.archive_job, act = S.semesters.find(x => x.active);
  let out = "";
  if (S.logged_in && cur.number === null && !SU) out += strip(`<b>Which semester are you in?</b> Files, deadlines and notes are kept per semester.`,
    `<input type="number" id="firstNo" min="1" max="20" placeholder="e.g. 5" style="width:90px" aria-label="Semester number" onkeydown="if(event.key==='Enter')firstNumber()"><button class="btn primary" onclick="firstNumber()">Save</button>`);
  if (S.folder_gone){
    const m = moved[cur.id];
    if (!m){ moved[cur.id] = {}; api(`semesters/${cur.id}/moved`).then(r => { moved[cur.id] = r; renderHeader(); }).catch(() => {}); }
    out += strip(`<b>${pathHtml(S.root_folder)} wasn't found.</b> Did you rename or move it?${cur.archived ? "" : " Checks and downloads are paused."}
      ${m?.path ? `<br>Looks like it's now <b>${pathHtml(m.path)}</b>. Use this?` : `<div class="meta">If it's on a drive that isn't connected, plug it in: this goes away by itself.</div>`}`,
      (cur.archived ? "" : `<button class="btn" onclick="newFolder('${cur.id}')">Use a new empty folder</button>`)
      + `<button class="btn ${m?.path ? "" : "primary"}" onclick="locate()">Locate folder…</button>`
      + (m?.path ? `<button class="btn primary" onclick="locate(moved['${cur.id}'].path)">Use this</button>` : ""), "warn");
  } else delete moved[cur.id];
  if (f && !f.hidden && cur.active) out += strip(`<b>New semester found on the CMS</b> (code ${esc(f.cms)}). Which semester number is this? <span class="muted">${f.courses.length} course${f.courses.length === 1 ? "" : "s"}: ${f.courses.map(esc).join(", ")}</span>`,
    `<button class="btn" onclick="notNow()">Not now</button><button class="btn primary" onclick="startDialog()">${f.name ? "Start " + esc(f.name) : "Start it"}…</button>`);
  if (cur.archived) out += strip(`<b>${esc(cur.name)}</b> is archived. You can read everything, write notes and tick files as studied. Nothing is checked or downloaded.`,
    (S.semesters.find(x => x.id === cur.id)?.on_cms && S.logged_in ? `<button class="btn" ${S.progress.running ? "disabled" : ""} onclick="lateCheck()">Check once more for late uploads</button>` : "")
    + (cur.active ? `<button class="btn" onclick="showTab('settings')">Settings</button>` : `<button class="btn primary" onclick="viewSemester('${act.id}')">Back to ${esc(act.name)}</button>`));
  if (j.running) out += strip(`Making the archive zip of <b>${esc(j.name)}</b>… <span class="num">${j.total ? Math.round(100*j.done/j.total) : 0}%</span>`,
    `<button class="btn small" onclick="act(()=>api('semesters/archive-zip/cancel',{}),'Stopping')">Cancel</button>`);
  if (zipWas && !j.running) j.path ? tell("Archive zip ready", `<p>Saved as <b>${pathHtml(j.path)}</b>. The semester's folder is unchanged.</p>${j.skipped ? `<p>${j.skipped === 1 ? "1 file was" : j.skipped + " files were"} open in another program and left out.</p>` : ""}`)
    : toast(j.error ? "⚠ " + j.error : "Cancelled. No archive zip was made.");
  zipWas = j.running;
  if (out !== semHtml && !($("#semBox").contains(document.activeElement) && document.activeElement.matches("input"))) $("#semBox").innerHTML = semHtml = out;
  const pick = `<button id="semBtn" aria-haspopup="true" aria-expanded="false" onclick="semMenu()" title="${esc(cur.name)}">${icon("graduation-cap")}<span>${cur.number === null && cur.cms ? "New semester" : esc(cur.name)}</span>${cur.archived ? tag : ""}${icon("chevron-down")}</button>
    <div id="semMenu" hidden>${S.semesters.map(x => `<button class="${x.id === cur.id ? "on" : ""}" onclick="viewSemester('${x.id}')"><span>${esc(x.name)}</span>${x.archived ? tag : ""}</button>`).join("")}
    <button class="more" onclick="semMenu(false);showTab('settings');flash($('#semCard'))">Manage semesters…</button></div>`;
  if ($("#semPick").dataset.h !== pick && (one || !$("#semMenu") || $("#semMenu").hidden)){ $("#semPick").innerHTML = pick; $("#semPick").dataset.h = pick; }
}
async function firstNumber(){ const n = +$("#firstNo").value; await act(() => api(`semesters/${S.semester.id}`, {number: n, name: "Semester " + n}), "Saved"); document.activeElement.blur(); await load(); }
async function notNow(){ await act(() => api("semesters/later", {}), "OK. You can start it any time in Settings, Semesters"); await load(); }
async function lateCheck(){ await act(() => api(`semesters/${S.semester.id}/late`, {}), "Checking the CMS once…"); wasRunning = true; S.progress.running = true; S = {...S, ...await api("state")}; renderHeader(); }

// ----------------------------------------------------------- one dialog for all of these
let semYes = null;
function ask(title, html, yes, label = "OK", danger = false){
  $("#semHead").textContent = title; $("#semBody").innerHTML = html;
  const b = $("#semYes"); b.textContent = label; b.disabled = false; b.className = "btn " + (danger ? "danger" : "primary"); semYes = yes;
  $("#semNo").hidden = !yes; if (!yes){ b.textContent = "Close"; b.className = "btn"; }
  $("#semModal").classList.add("show"); $("#semBody input")?.focus();
}
const tell = (title, html) => ask(title, html, null);
async function semGo(){
  if (!semYes){ closeModals(); return; }
  const b = $("#semYes"), fn = semYes; b.disabled = true;
  try { const stay = await fn(); if (!stay) closeModals(); } catch(e){ toast("⚠ " + e.message); }     // stays open: fix it and try again
  b.disabled = false;
}
const semField = (label, id, value, type = "text", more = "") => `<label class="row" style="display:block">${label}<input type="${type}" id="${id}" value="${esc(value ?? "")}" style="width:100%" ${more}></label>`;
const pathField = (label, id, value) => `<label class="row" style="display:block">${label}</label><div style="display:flex;gap:6px"><input type="text" id="${id}" value="${esc(value || "")}" aria-label="${label}"><button class="btn" onclick="browseTo('${id}')">Browse…</button></div>`;
async function browseTo(id){ const r = await act(() => api("browse-folder", {what: "any"})); if (r.path) $("#" + id).value = r.path; else if (r.error) toast("⚠ " + r.error); }

function startDialog(){
  const f = S.new_semester, old = S.semesters.find(x => x.active);
  ask("New semester found on the CMS", `<p class="hint">CMS code ${esc(f.cms)}. Courses: ${f.courses.map(esc).join(", ") || "none yet"}.</p>
    ${semField("Which semester number is this?", "ssNo", f.number, "number", `min="1" max="20" oninput="startNumber(this.value)"`)}${semField("Name", "ssName", f.name)}${pathField("Main folder", "ssFolder", f.folder)}
    <p class="hint" style="margin-top:10px">The folder is made when the first file downloads. If it already exists, your course folders in it are recognised. Courses start with Auto off.<br><b>${esc(old.name)}</b> is archived: everything in it stays, and its backup becomes final.</p>`,
    async () => {
      await saveOpenNotes();
      const r = await api("semesters/start", {number: +$("#ssNo").value, name: $("#ssName").value, folder: $("#ssFolder").value});
      sessionStorage.sem = ""; sessionStorage.askZip = r.old; if (r.warning) sessionStorage.say = r.warning;
      location.reload(); return true;
    }, "Start " + (f.name || "semester"));
}
function startNumber(n){
  const f = $("#ssFolder"), old = $("#ssName").value; $("#ssName").value = "Semester " + n; $("#semYes").textContent = "Start Semester " + n;
  if (/Semester \d+$/i.test(f.value)) f.value = f.value.replace(/\d+$/, n);
}
async function afterReload(){           // the question that follows starting a new semester
  const id = sessionStorage.askZip, say = sessionStorage.say; delete sessionStorage.askZip; delete sessionStorage.say;
  if (say) toast("⚠ " + say);
  hitAfterReload();
  if (id) await zipDialog(id);
}
async function zipDialog(id){
  const s = S.semesters.find(x => x.id === id), p = await act(() => api(`semesters/${id}/archive-zip`));
  ask(`Also make a full archive zip of ${s.name}?`, `<p>All course files plus your notes and data, in one zip: <b><span class="num">${p.files}</span> files, up to <span class="num">${fmtSize(p.size)}</span></b>.</p>
    <p>Saved as <b>${pathHtml(p.path)}</b> (${fmtSize(p.free)} free there). The semester's folder stays as it is.</p>`,
    async () => { await api(`semesters/${id}/archive-zip`, {}); zipWas = true; S.archive_job = {...S.archive_job, running: true, name: s.name, done: 0, total: p.size}; renderHeader(); }, "Make the zip");
}

// ----------------------------------------------------------- a folder that was renamed or moved
async function locate(path, id = S.semester.id){
  if (!path){ const r = await act(() => api("browse-folder", {what: "any"})); if (r.error) toast("⚠ " + r.error); path = r.path; }
  if (!path) return;
  toast("Comparing the files…");
  const r = await act(() => api(`semesters/${id}/folder`, {path, what: "count"}));
  if (r.better) return ask("One folder too high", `<p>Your files aren't directly in ${pathHtml(r.path)}. They're in <b>${pathHtml(r.better)}</b>. Use this?</p>`, async () => { await locate(r.better, id); return true; }, "Use this");
  if (r.total && r.found * 2 <= r.total) return tell("That doesn't look like the same folder", `<p>Found <b>${r.found} of ${r.total}</b> files in ${pathHtml(r.path)}. Choose the folder that has your course folders in it.</p>`);
  ask("Is this the folder?", `<p><b>Found ${r.found} of ${r.total} files</b> in ${pathHtml(r.path)}.</p><p class="hint">The app will use the new name everywhere: files, notes, activity and backups. Nothing on your disk changes, and you can undo it in Activity.</p>`,
    async () => { await api(`semesters/${id}/folder`, {path: r.path, what: "relink"}); delete moved[id]; await load(); toast("Done. The app now uses " + r.path); }, "Use this folder");
}
function newFolder(id){
  const s = S.semesters.find(x => x.id === id);
  ask("Start using a different folder", `${pathField("New main folder", "nfPath", s.folder)}
    <p class="hint" style="margin-top:10px">All <b>${s.files}</b> files will count as not downloaded yet, and downloads go to the new folder (it's made by the first one). Your notes, ticks and deadlines stay. The old folder and its files aren't touched.</p>
    <p class="hint">This can't be undone in Activity. If you only renamed or moved the folder, use <b>Locate folder…</b> instead.</p>`,
    async () => { await api(`semesters/${id}/folder`, {path: $("#nfPath").value, what: "new"}); delete moved[id]; await load(); toast("Saved. Nothing is downloaded until you ask or a check runs"); }, "Use this folder");
}
function changeFolder(id){
  const s = S.semesters.find(x => x.id === id);
  ask("Change folder: " + s.name, `<p class="hint">Now: ${pathHtml(s.folder || "none")}</p>
    <label class="row"><input type="radio" name="cf" value="moved" checked> <span><b>I renamed or moved this folder</b><br><span class="muted">Pick where it is now. Nothing on your disk changes.</span></span></label>
    ${s.archived ? "" : `<label class="row"><input type="radio" name="cf" value="new"> <span><b>Start using a different folder</b><br><span class="muted">A new, empty place for this semester's files.</span></span></label>`}`,
    async () => { const w = document.querySelector("[name=cf]:checked").value; if (w === "new") newFolder(id); else { closeModals(); await locate("", id); } return true; }, "Next");
}

// ----------------------------------------------------------- Settings -> Semesters
function semestersCard(){
  const f = S.new_semester, b = (label, js, cls = "") => `<button class="link ${cls}" onclick="${js}">${label}</button>`;
  return `<div class="card" id="semCard"><h2>Semesters</h2><p class="hint">Each semester has its own folder, courses, files, deadlines, notes and activity. Rules and the other settings are shared.</p>
  ${f ? `<p><b>New semester on the CMS</b> (code ${esc(f.cms)}): ${f.courses.map(esc).join(", ")} <button class="btn small primary" onclick="startDialog()">Start it…</button></p>` : ""}
  <table><thead><tr><th style="width:50px">No.</th><th>Name</th><th style="width:80px">CMS code</th><th>Folder</th><th style="width:60px">Files</th><th style="width:300px"></th></tr></thead><tbody>
  ${S.semesters.map(x => `<tr><td class="num">${x.number ?? "?"}</td><td><b>${esc(x.name)}</b> ${x.archived ? `<span class="stag">Archived</span>` : `<span class="stag on">Active</span>`}</td><td class="num">${esc(x.cms || "none")}</td>
    <td><span class="path">${pathHtml(x.folder || "not chosen")}</span></td><td class="num">${x.files}</td>
    <td>${[x.id !== S.semester.id && b("Open", `viewSemester('${x.id}')`), b("Rename", `editSemester('${x.id}')`), b("Change folder", `changeFolder('${x.id}')`),
      x.archived ? b("Make active", `setArchived('${x.id}',false)`) : b("Archive", `setArchived('${x.id}',true)`), x.archived && x.folder && b("Archive zip…", `zipDialog('${x.id}')`),
      !x.active && b("Delete", `deleteSemester('${x.id}')`)].filter(Boolean).join(" ")}</td></tr>`).join("")}</tbody></table>
  ${S.logged_in ? `<button class="btn" style="margin-top:10px" onclick="lookSemester()">Look for a new semester on the CMS</button>` : ""}</div>`;
}
async function lookSemester(){ await act(() => api("semesters/look", {})); await load(); if (!S.new_semester) toast("The CMS has no new semester yet"); }
function editSemester(id){
  const s = S.semesters.find(x => x.id === id);
  ask("Rename " + s.name, semField("Semester number", "esNo", s.number, "number", `min="1" max="20"`) + semField("Name", "esName", s.name) + `<p class="hint">The folder on your disk keeps its name.</p>`,
    async () => { await api(`semesters/${id}`, {number: +$("#esNo").value, name: $("#esName").value}); await load(); }, "Save");
}
function setArchived(id, on){
  const s = S.semesters.find(x => x.id === id), act_ = S.semesters.find(x => x.active);
  ask(on ? `Archive ${s.name}?` : `Make ${s.name} the active semester?`, on ? `<p>Its backup becomes the final one. Checks and downloads stop until you start a new semester or make it active again. Your files stay as they are.</p>`
    : `<p>Checks and downloads are for ${esc(s.name)} again.${act_.id !== id && !act_.archived ? ` <b>${esc(act_.name)}</b> is archived.` : ""}</p>`,
    async () => { await saveOpenNotes(); await api(`semesters/${id}/archive`, {on}); if (!on) sessionStorage.sem = ""; else sessionStorage.askZip = id; location.reload(); return true; }, on ? "Archive" : "Make active");
}
function deleteSemester(id){
  const s = S.semesters.find(x => x.id === id);
  ask(`Delete ${s.name} from the app?`, `<p>The app forgets its courses, notes, ticks, deadlines and activity. A backup is made first. <b>No file in ${pathHtml(s.folder || "its folder")} is deleted.</b></p>`, async () => {
    ask(`Really delete ${s.name}?`, `<p>Type <b>${esc(s.name)}</b> to delete it from the app.</p>${semField("Name", "dsName", "")}`, async () => {
      if ($("#dsName").value.trim().toLowerCase() !== s.name.toLowerCase()) throw new Error("That isn't its name.");
      await api(`semesters/${id}/delete`, {}); if (id === S.semester.id){ sessionStorage.sem = ""; location.reload(); return true; } await load(); toast(s.name + " was deleted from the app. Its files are still there"); }, "Delete", true);
    return true; }, "Delete…", true);
}
