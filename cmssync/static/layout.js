// SPDX-License-Identifier: GPL-3.0-or-later
// Rules -> Folder layout: presets, your own pattern, and moving the files you already have (after a preview).
let LAY = null, LAYP = null;        // the layout being chosen; the preview of its moves
const LAYOUTS = [["course", "One folder per course", "{course}"], ["course_type", "Course, then type", "{course}\\{type}"], ["course_week", "Course, then week", "{course}\\{week}"],
  ["type_course", "Type, then course", "{type}\\{course}"], ["flat", "Everything in one folder", ""], ["custom", "My own pattern", null]];
const TYPE_FOLDERS = {lecture: "Lectures", tutorial: "Tutorials", sheet: "Sheets", assignment: "Assignments", lab: "Labs", exam: "Exams", project: "Project", other: "Other"};

const layPattern = l => l.preset === "custom" ? l.custom.replace(/\//g, "\\") : LAYOUTS.find(x => x[0] === l.preset)[2];
function layExample(l, pattern){
  const course = courseLabel(Object.keys(S.courses)[0]) || "Physics", p = pattern ?? "";
  const dir = p.replaceAll("{course}", course).replaceAll("{type}", l.types.lecture || "Lectures").replaceAll("{week}", "Week 10");
  return (dir ? dir + "\\" : "") + (p.includes("{course}") ? "" : course + " - ") + "Lecture 10.pdf";
}
function layoutCard(){
  if (!LAY || LAY.sem !== S.semester.id) LAY = {...clone(S.layout), sem: S.semester.id};
  const l = LAY;
  return `<div class="card" id="layoutCard"><h2>Folder layout</h2>
    <p class="hint">How the files of ${esc(S.semester.name)} are arranged in its folder. The next semester starts with the same layout.</p>
    ${LAYOUTS.map(([k, name, p]) => `<label class="row"><input type="radio" name="lay" ${l.preset === k ? "checked" : ""} onchange="LAY.preset='${k}';renderRules()"> <span style="min-width:200px">${name}</span>
      ${k === "custom" ? `<input type="text" id="layCustom" aria-label="Pattern" placeholder="{course}\\{type}\\{week}" value="${esc(l.custom)}" style="width:260px" onfocus="if(LAY.preset!=='custom'){LAY.preset='custom';renderRules();$('#layCustom').focus()}" oninput="LAY.custom=this.value;$('#layEx').textContent=layExample(LAY,layPattern(LAY))">`
        : `<span class="path muted">${pathHtml(layExample(l, p))}</span>`}</label>`).join("")}
    ${l.preset === "custom" ? `<p class="hint">Use <code>{course}</code>, <code>{type}</code> and <code>{week}</code>, with <code>\\</code> between folders. Example: <span class="path" id="layEx">${esc(layExample(l, layPattern(l)))}</span></p>` : ""}
    ${layPattern(l).includes("{type}") ? `<p class="hint" style="margin:12px 0 6px">Names of the type folders:</p><div style="display:flex;gap:8px;flex-wrap:wrap">${Object.entries(TYPE_FOLDERS).map(([k, d]) =>
      `<input type="text" aria-label="Folder for ${d}" title="Folder for ${d}" style="width:120px" value="${esc(l.types[k])}" placeholder="${d}" onchange="LAY.types['${k}']=this.value.trim()||'${d}';renderRules()">`).join("")}</div>` : ""}
    <div style="margin-top:12px"><button class="btn primary" onclick="layAsk()">Use this layout…</button></div></div>`;
}
const layBodyOf = () => ({preset: LAY.preset, custom: LAY.custom, types: LAY.types});
function layAsk(){
  LAYP = null;
  $("#layBody").innerHTML = `<p>Files will be saved like <span class="path"><b>${pathHtml(layExample(LAY, layPattern(LAY)))}</b></span></p>
    <label class="row"><input type="radio" name="layHow" value="new" checked onchange="layHow()"> <span><b>Apply to new files only</b><br><span class="muted">The files you have stay where they are.</span></span></label>
    <label class="row"><input type="radio" name="layHow" value="all" onchange="layHow()"> <span><b>Reorganize my existing files too</b><br><span class="muted">You see every move first. Nothing moves until you agree.</span></span></label>
    <div id="layMoves"></div>`;
  layHow(); $("#layModal").classList.add("show");
}
const layAll = () => document.querySelector("[name=layHow]:checked").value === "all";
function layHow(){
  const all = layAll(), n = LAYP?.moves.length;
  $("#layMoves").innerHTML = all && LAYP ? layMoves() : "";
  $("#layYes").textContent = !all ? "Use for new files" : !LAYP ? "Show the moves" : n ? `Move ${n} file${n === 1 ? "" : "s"}` : "Use this layout";
  $("#layYes").disabled = !!(all && n && S.semester.archived && !$("#layArch")?.checked);
}
function layMoves(){
  const p = LAYP, n = p.moves.length, s = (k, one, many) => k ? `${k} ${k === 1 ? one : many}` : "";
  const rest = [s(p.stay, "course file is already in the right place, or in _Inbox", "course files are already in the right place, or in _Inbox"), s(p.others, "file isn't from the CMS and stays where it is", "files aren't from the CMS and stay where they are")].filter(Boolean);
  return `${n ? `<table style="margin-top:12px"><thead><tr><th style="width:50%">Now</th><th>Will be</th></tr></thead></table><div style="max-height:320px;overflow:auto"><table><tbody>
      ${p.moves.map(m => `<tr><td style="width:50%"><span class="path">${pathHtml(m.from)}</span></td><td><span class="path">${pathHtml(m.to)}</span></td></tr>`).join("")}</tbody></table></div>` : `<p style="margin-top:12px"><b>No files need to move.</b></p>`}
    <p class="hint" style="margin-top:10px">${rest.join(". ")}${rest.length ? "." : ""}${n ? " A backup of the app's data is made first. Folders that end up empty are removed. Activity gets one Undo for all of it." : ""}</p>
    ${p.skipped.length ? `<p><b>Not moved:</b></p>${p.skipped.map(x => `<div class="meta"><span class="path">${pathHtml(x.path)}</span>: ${esc(x.why)}</div>`).join("")}` : ""}
    ${n && S.semester.archived ? `<label class="row"><input type="checkbox" id="layArch" onchange="$('#layYes').disabled=!this.checked"> <b>${esc(S.semester.name)} is archived. Yes, move its files.</b></label>` : ""}`;
}
async function layGo(){
  const b = $("#layYes"), all = layAll();
  if (all && !LAYP){
    b.disabled = true; b.textContent = "Looking at your files…";
    try { LAYP = await act(() => api("layout/preview", {layout: layBodyOf()})); } finally { layHow(); }
    return;
  }
  b.disabled = true; if (all) b.textContent = "Moving…";
  let r;
  try { r = await act(() => api("layout", {layout: layBodyOf(), reorganize: all, sig: LAYP?.sig, archived_ok: !!$("#layArch")?.checked})); }
  catch (e){ LAYP = null; layHow(); return; }
  closeModals(); LAY = null; await load();
  if (r.failed.length) tell("Some files stayed where they were", `<p>${r.moved} moved. These didn't:</p>${r.failed.map(x => `<div class="meta"><span class="path">${pathHtml(x.path)}</span>: ${esc(x.why)}</div>`).join("")}<p>Close them, then use the same layout again to move the rest.</p>`);
  else toast(r.moved ? `${r.moved} file${r.moved === 1 ? "" : "s"} moved. Undo is in Activity.` : "Saved. New files follow this layout.");
}
async function reorgFiles(btn, run){
  const rows = await act(() => api("activity?run=" + run)), short = p => p.replace(S.root_folder || "", "").replace(/^[\\/]/, "");
  btn.parentElement.innerHTML = rows.map(a => `<div><span class="path">${pathHtml(short(a.old_path))}</span> → <span class="path">${pathHtml(short(a.path))}</span>${a.undone ? " (put back)" : ""}</div>`).join("");
}
