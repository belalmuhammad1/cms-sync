// SPDX-License-Identifier: GPL-3.0-or-later
// Settings -> Backups (one zip per semester): the folder, "Back up now", and "Restore from backup…".
// Only what isn't on the CMS is in a backup: notes, ticks, deadlines, activity, settings. Never the password.
let RST = null;     // the backup being looked at in the restore dialog

function backupCard(){
  const b = S.backup;
  if (b.gone && moved.bk === undefined){ moved.bk = ""; api(`semesters/${S.semester.id}/moved`).then(r => { moved.bk = r.backups; if (tab === "settings") renderSettings(); }).catch(() => {}); }
  return `<div class="card" id="backupCard"><h2>Backups</h2>
    <p class="hint">Each semester has one small zip with your notes, studied ticks, deadlines, exam dates, activity, rules and settings. It's updated once a day if something changed, and the version before is kept too. When a semester is archived, its zip becomes final. Your password and the course files aren't in it.</p>
    ${b.chosen ? `<p style="margin:0 0 6px"><b>${pathHtml(b.chosen)}</b></p>` : ""}<div style="display:flex;gap:6px"><input type="text" id="bkIn" onchange="saveBackupFolder()" aria-label="Backup folder" value="${esc(b.chosen)}" placeholder="${esc(b.chosen ? "In each semester's folder" : b.folder || "In each semester's folder")}"><button class="btn" onclick="browseBackup()">Browse…</button></div>
    <label class="row"><input type="checkbox" ${b.auto ? "checked" : ""} onchange="saveSetting({backup_auto:this.checked}, this.checked ? 'Daily backups on' : 'Daily backups off. Back up now still works.')"> Back up once a day by itself</label>
    <p class="hint">${b.chosen ? "The backups of all semesters go here. Clear the box to keep each one in its semester's folder again." : "Tip: pick a Google Drive or OneDrive folder and your backups survive a broken PC."}</p>
    ${b.gone ? `<p><b>${pathHtml(b.chosen)} wasn't found.</b> Did you rename or move it?${moved.bk ? ` Looks like it's now <b>${pathHtml(moved.bk)}</b>.` : ""}</p><div style="display:flex;gap:8px;margin-bottom:10px"><button class="btn" onclick="locateBackups()">Locate folder…</button>${moved.bk ? `<button class="btn primary" onclick="useBackups(moved.bk)">Use this</button>` : ""}</div>` : ""}
    <p>${b.gone ? "" : b.error ? `<b>The last backup failed.</b> ${esc(b.error)}` : b.last ? `Last backup of ${esc(S.semester.name)}: <b>${ago(b.last)}</b>` : "No backup yet."}</p>
    <div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn" onclick="pickBackup()">Restore from backup…</button>
    ${b.last ? `<button class="btn" onclick="act(()=>api('open',{special:'backups'}))">Open folder</button>` : ""}<button class="btn primary" onclick="backupNow()" ${b.folder && !b.gone ? "" : "disabled"}>Back up now</button></div></div>`;
}
async function backupNow(replace){
  let r;
  try { r = await api("backup", {replace: !!replace}); }
  catch(e){
    if (/earlier installation/.test(e.message)) return ask("Replace the backup that's there?", `<p>${esc(e.message)}</p><p>The one that's there is kept as “(previous)” until the next backup.</p>`, () => backupNow(true), "Replace it", true);
    toast("⚠ " + e.message); await load(); return;
  }
  toast(r.made ? "Backed up: " + r.name : "Nothing changed since the last backup"); await load();
}
async function useBackups(path){ await act(() => api("settings", {backup_folder: path}), "Backups go to " + path); delete moved.bk; await load(); }
async function locateBackups(){ const r = await act(() => api("browse-folder", {what: "backup"})); if (r.path) await useBackups(r.path); else if (r.error) toast("⚠ " + r.error); }
async function browseBackup(){ const r = await act(() => api("browse-folder", {what: "backup"})); if (r.path){ $("#bkIn").value = r.path; await saveBackupFolder(); } else if (r.error) toast("⚠ " + r.error); }
async function saveBackupFolder(){
  const old = S.backup.folder;
  await act(() => api("settings", {backup_folder: $("#bkIn").value}), "Saved. New backups go there" + (old ? "; earlier ones stay where they are" : ""));
  await load();
}
async function pickBackup(){
  const r = await act(() => api("browse-backup", {}));
  if (r.path) await showRestore(r.path); else if (r.error) toast("⚠ " + r.error);
}
async function showRestore(path){
  RST = await act(() => api("backup/inspect", {path}));
  const row = (label, k) => `<tr><td>${label}</td><td>${RST.backup[k]}</td><td>${RST.now[k]}</td></tr>`;
  $("#rsWhat").innerHTML = `<p><b>${esc(RST.semester)}</b>. Made <b>${new Date(RST.made * 1000).toLocaleString([], {dateStyle: "full", timeStyle: "short"})}</b> (${ago(RST.made)}).</p>
    <table><thead><tr><th></th><th>In the backup</th><th>Now</th></tr></thead><tbody>
    ${row("Files the app knows", "files")}${row("Notes on PDFs", "notes")}${row("Studied ticks", "studied")}${row("Deadlines", "deadlines")}${row("Exam dates", "exams")}${row("Activity entries", "activity")}</tbody></table>
    <p class="hint" style="margin-top:10px">Courses: ${RST.courses.map(esc).join(", ") || "none"}<br>Main folder: ${pathHtml(RST.root_folder || "not set")}<br>${RST.shared ? "Your rules and settings are replaced too." : RST.known ? "Only this semester is replaced. Your other semesters, rules and settings stay as they are." : "The app doesn't have this semester: it's added as an archived one."} Your password isn't in it.</p>
    <p class="hint">What you have now is backed up first. Then the app restarts with the backup. Your course files aren't touched.</p>`;
  $("#restoreModal").classList.add("show");
}
async function doRestore(){
  const b = $("#rsBtn"); b.disabled = true;
  try { await act(() => api("backup/restore", {path: RST.path})); }
  catch (e) { b.disabled = false; return; }
  document.body.innerHTML = '<main><div class="card"><h2>Restoring your backup…</h2><p class="hint">CMS Sync is restarting. It opens again by itself in a few seconds, and you can close this page if it stays.</p></div></main>';
}
