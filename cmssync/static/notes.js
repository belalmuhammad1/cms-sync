// SPDX-License-Identifier: GPL-3.0-or-later
// Writing on PDFs in the viewer: highlight, text, pen, eraser, undo. Uses pdf.js's own annotation editor.
// The PDF is never changed: notes go to the app's database, page by page, and are drawn on top when you open it.
// V (viewer.js) is the open PDF; V.ui is pdf.js's editor manager.
const TOOLS = {highlight: 9, text: 3, pen: 15};             // pdf.js's numbers for these editors
const PARAM = {highlight: 31, text: 12, pen: 21, width: 22}; // ...and for their colour / thickness
let noteTool = null;                                        // highlight | text | pen | erase
let ink = {highlight: "yellow", text: "blue", pen: "red", width: 3};
try { ink = {...ink, ...JSON.parse(localStorage.ink || "{}")}; } catch(e) {}
const savesOnTheWay = new Map();                            // file id -> promise, so reopening it reads the newest

const noteColours = t => t === "highlight" ? S.note_colours : S.pen_colours;
const noteBar = () => `<div class="ptools pnotes" id="pnotes" hidden>
  ${[["highlight","highlighter","Highlight text (or drag over a picture)","Highlight"],["text","type","Write a text note: click where it goes","Text note"],["pen","pen-line","Draw with the pen","Pen"],["erase","eraser","Eraser: click one of your notes, or drag over them","Eraser"]]
    .map(([t, ic, title, label]) => `<button data-tool="${t}" title="${title}" aria-label="${title}" aria-pressed="false" onclick="setTool('${t}')">${icon(ic)}${label}</button>`).join("")}
  <span id="pvInk"></span><i></i>
  <button id="pvUndo" title="Undo (Ctrl+Z)" aria-label="Undo" disabled onclick="noteUndo()">${icon("undo-2")}</button><button id="pvRedo" title="Redo (Ctrl+Y)" aria-label="Redo" disabled onclick="noteUndo(true)">${icon("redo-2")}</button><i></i>
  <button id="pvExport" title="Export annotated copy: a new PDF with your notes, next to the original" aria-label="Export annotated copy" disabled onclick="exportNotes()">${icon("file-output")}Save a copy</button>
  <span class="muted" id="pvSaved" role="status"></span></div>`;

// ----------------------------------------------------------- opening
async function loadNotes(id, old){
  await savesOnTheWay.get(id);
  return api(`items/${id}/notes` + (old ? "?version=" + old : ""));
}
function watchNotes(v, got){     // before the pages are drawn
  Object.assign(v, {sha: got.sha, notes: got.pages, older: got.old, loaded: new Set(), restoring: new Set(), sent: {}, stuck: {}, ui: null});
  const bus = v.bus;
  bus.on("annotationeditoruimanager", e => v.ui = e.uiManager);
  bus.on("annotationlayerrendered", e => {                  // notes that are part of the PDF itself stay as they are
    const own = e.source.annotationLayer?.annotationLayer; if (own) own.getEditableAnnotations = () => [];
  });
  bus.on("annotationeditorlayerrendered", e => { if (!e.error) restorePage(v, e.pageNumber - 1); });
  // with a note selected the colour would go to that note: then wait until it isn't any more
  let waits = false;
  bus.on("annotationeditormodechanged", () => { if (!(waits = v.ui.hasSelection)) applyInk(v); });
  bus.on("editingstateschanged", e => {
    Object.assign(v.states ||= {}, e.details); showNoteBar(); queueNotes(v);
    if (waits && !v.ui.hasSelection){ waits = false; applyInk(v); }
  });
  bus.on("switchannotationeditormode", e => {               // double-click on a note: edit it
    if (v.old) return;
    noteTool = Object.keys(TOOLS).find(t => TOOLS[t] === e.mode) || null;
    v.viewer.annotationEditorMode = {mode: e.mode, editId: e.editId, mustEnterInEditMode: e.mode === TOOLS.text}; showNoteBar();
  });
}
// pdf.js puts a text note it brings back a bit beside the original; move it to exactly where it was
function putBack(ed, d){
  const now = ed.serialize()?.rect, [w, h] = ed.pageDimensions; if (!now) return;
  ed.x += (d.rect[0] - now[0]) / w; ed.y -= (d.rect[1] - now[1]) / h; ed.fixAndSetPosition();
}
async function restorePage(v, n){
  if (v.loaded.has(n) || v.restoring.has(n)) return;
  const saved = v.notes[n] || [], layer = v.ui?.getLayer(n); if (!layer) return;
  v.restoring.add(n);
  const made = [], stuck = [];
  for (const d of saved){
    // isCopy: without it pdf.js brings a text note back without its text
    try { const ed = await layer.deserialize({...structuredClone(d), ...(d.annotationType === TOOLS.text && {isCopy: true})}); ed ? made.push([ed, d]) : stuck.push(d); }
    catch(e){ console.warn("note not drawn", e); stuck.push(d); }      // kept, and saved again with the others
  }
  v.restoring.delete(n);
  if (V !== v && W !== v) return;
  if (v.ui.getLayer(n) !== layer) return restorePage(v, n);            // the page was drawn again meanwhile
  v.ui.addCommands = () => {};                              // bringing back saved notes is not something to undo
  try { for (const [ed, d] of made){
    layer.addOrRebuild(ed); if (d.annotationType === TOOLS.text) putBack(ed, d);
    if (v.old || !TOOLS[noteTool]) ed.disableEditing();
    if (!ed.serialize()){ ed.remove(); stuck.push(d); }     // came back empty: keep what was saved
  } }
  finally { delete v.ui.addCommands; }
  if (made.length) layer.div.hidden = false;
  if (stuck.length) v.stuck[n] = stuck;
  v.loaded.add(n); v.sent[n] = pageNotes(v, n);
}

// ----------------------------------------------------------- saving, as you go
const tidy = (k, x) => ArrayBuffer.isView(x) ? Array.from(x) : typeof x === "number" ? Math.round(x * 1000) / 1000 : x;
// a text note that couldn't be measured gets about the size of its text; without a size pdf.js drops it later
function sized(d){
  const [x, y, x2, y2] = d.rect;
  if (d.annotationType !== TOOLS.text || (x2 - x > 1 && y2 - y > 1)) return d;
  const lines = d.value.split("\n"), w = Math.max(...lines.map(l => l.length)) * d.fontSize * .6 + 4, h = lines.length * d.fontSize * 1.4;
  return {...d, rect: d.rotation % 180 ? [x, y, x + h, y + w] : [x, y2 - h, x + w, y2]};
}
function pageNotes(v, n){        // what this page has now, as text
  const out = [];
  for (const ed of v.ui.getEditors(n)) if (!ed.annotationElementId){ const d = ed.serialize(); if (d) out.push(sized(d)); }
  return JSON.stringify([...out, ...(v.stuck[n] || [])], tidy);
}
function finishNote(v){          // the text or pen stroke you're in the middle of
  if (!v?.ui || v.old) return;
  v.ui.commitOrRemove();
  let drew = false;
  for (const n of v.loaded) drew = v.ui.getLayer(n)?.commitOrRemove() || drew;
  if (drew) v.ui.unselectAll();
}
let penDown = false, notePicked = false;      // notePicked: the selected note was clicked, not just made
function queueNotes(v = V){
  if (!v?.ui || v.old || !v.ready) return;
  clearTimeout(v.noteTimer);
  v.noteTimer = setTimeout(() => {
    if (penDown) return queueNotes(v);
    if (noteTool === "pen") finishNote(v);
    saveNotes(v);
  }, noteTool === "pen" ? 1200 : 500);
}
function saveNotes(v){
  if (!v?.ui || v.old) return Promise.resolve();
  clearTimeout(v.noteTimer);
  const pages = {};
  for (const n of v.loaded){ const now = pageNotes(v, n); if (now !== v.sent[n]){ pages[n] = JSON.parse(now); v.sent[n] = now; v.notes[n] = pages[n]; } }
  if (!Object.keys(pages).length) return savesOnTheWay.get(v.id) || Promise.resolve();
  const say = t => { if (V === v && $("#pvSaved")) $("#pvSaved").textContent = t; };
  say("Saving…");
  const before = savesOnTheWay.get(v.id) || Promise.resolve();
  const job = before.then(() => api(`items/${v.id}/notes`, {sha: v.sha, pages})).then(() => {
    say("Saved");
    const i = ITEMS.find(x => x.content_id === v.id), n = countNotes(v);
    if (i){ const had = !!i.notes; i.notes = n; i.seen_app = Date.now()/1000; if (had !== !!n && tab === "files") renderFiles(); }
  }).catch(e => {
    for (const n in pages) v.sent[n] = "";                 // not saved: try again, also after the next change
    say("Not saved"); toast("⚠ Your notes aren't saved yet: " + e.message);
    if (V === v) v.noteTimer = setTimeout(() => saveNotes(v), 5000);
  }).finally(() => { if (savesOnTheWay.get(v.id) === job) savesOnTheWay.delete(v.id); });
  savesOnTheWay.set(v.id, job); showNoteBar();
  return job;
}
const countNotes = v => Object.values(v.notes).reduce((n, p) => n + p.length, 0);
document.addEventListener("pointerdown", e => { penDown = true; if (e.target.closest(".pdfbox")) notePicked = !!e.target.closest(".annotationEditorLayer > div"); }, true);
for (const e of ["pointerup", "pointercancel", "keyup"]) document.addEventListener(e, () => { if (e !== "keyup") penDown = false; if (V?.states) queueNotes(); }, true);
addEventListener("pagehide", () => { if (V?.ready){ finishNote(V); saveNotes(V); } });

// ----------------------------------------------------------- the tools
function setTool(t){
  const v = V; if (!v?.ready || !v.ui || v.old) return;
  finishNote(v);
  noteTool = noteTool === t ? null : t;
  const mode = TOOLS[noteTool] || 0;
  if (v.viewer.annotationEditorMode !== mode) v.viewer.annotationEditorMode = {mode}; else applyInk(v);
  showNoteBar(); queueNotes(v);
}
function applyInk(v = V){
  if (!v?.ui || !TOOLS[noteTool]) return;
  const set = (type, value) => v.bus.dispatch("switchannotationeditorparams", {source: window, type, value});
  set(PARAM[noteTool], noteColours(noteTool)[ink[noteTool]]);
  if (noteTool === "pen") set(PARAM.width, ink.width);
}
function setInk(k, value){       // changes the note you clicked on, if any, and the ones you make next
  if (noteTool === "pen") finishNote(V);
  ink[k] = value; try { localStorage.ink = JSON.stringify(ink); } catch(e) {}
  if (V.ui.hasSelection && notePicked) applyInk();
  V.ui.unselectAll();
  applyInk(); showNoteBar(); queueNotes();
}
function showNoteBar(){
  const v = V, bar = $("#pnotes"); if (!bar || !v) return;
  bar.hidden = !v.ready || !!v.old || !v.ui;
  bar.querySelectorAll("[data-tool]").forEach(b => { const on = b.dataset.tool === noteTool; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
  v.box.classList.toggle("erasing", noteTool === "erase"); v.box.classList.toggle("penning", noteTool === "pen");
  $("#pvUndo").disabled = !v.states?.hasSomethingToUndo; $("#pvRedo").disabled = !v.states?.hasSomethingToRedo;
  $("#pvExport").disabled = !countNotes(v);
  const key = [noteTool, ink[noteTool], ink.width].join();
  if ($("#pvInk").dataset.key === key) return;
  $("#pvInk").dataset.key = key;
  $("#pvInk").innerHTML = TOOLS[noteTool] ? Object.entries(noteColours(noteTool)).map(([name, c]) =>
      `<button class="ink ${ink[noteTool] === name ? "on" : ""}" style="--c:${c}" title="${name}" aria-label="${name}" aria-pressed="${ink[noteTool] === name}" onclick="setInk('${noteTool}','${name}')"></button>`).join("")
    + (noteTool === "pen" ? `<input type="range" min="1" max="12" value="${ink.width}" title="Thickness" aria-label="Pen thickness" onchange="setInk('width',+this.value)">` : "") : "";
}
function noteUndo(redo){ const v = V; if (!v?.ui || v.old) return; redo ? v.ui.redo() : v.ui.undo(); queueNotes(v); }

// eraser: takes whole notes; hit by their real shape, not by the box around them
function noteAt(v, x, y){
  const page = document.elementsFromPoint(x, y).find(e => e.classList?.contains("page") && v.box.contains(e)); if (!page) return null;
  const n = page.dataset.pageNumber - 1, view = v.viewer.getPageView(n), r = page.getBoundingClientRect();
  const [px, py] = view.viewport.convertToPdfPoint(x - r.left, y - r.top), near = 6 / view.viewport.scale;
  const onLine = (pts, w) => { for (let i = 0; i < pts.length; i += 2){
    const ax = pts[i], ay = pts[i+1], bx = pts[i+2] ?? ax, by = pts[i+3] ?? ay, dx = bx - ax, dy = by - ay;
    const t = Math.max(0, Math.min(1, ((px-ax)*dx + (py-ay)*dy) / (dx*dx + dy*dy || 1)));
    if (Math.hypot(px - ax - t*dx, py - ay - t*dy) <= near + w/2) return true; } return false; };
  const inBox = (a, b, c, d) => px >= Math.min(a, c) && px <= Math.max(a, c) && py >= Math.min(b, d) && py <= Math.max(b, d);
  let hit = null;
  for (const ed of v.ui.getEditors(n)){
    const d = ed.serialize(); if (!d || ed.annotationElementId) continue;
    const q = d.quadPoints;
    if (d.paths ? d.paths.points.some(p => onLine(p, d.thickness))
      : q ? Array.from({length: q.length / 8}, (_, k) => k * 8).some(k => inBox(q[k], q[k+1], q[k+6], q[k+7]) || inBox(q[k+2], q[k+3], q[k+4], q[k+5]))
      : d.outlines ? d.outlines.points.some(p => onLine(p, d.thickness)) : inBox(...d.rect)) hit = ed;      // the top one
  }
  return hit;
}
function erase(v, e){
  const ed = noteAt(v, e.clientX, e.clientY); if (!ed) return;
  v.ui.addCommands({cmd: () => ed.remove(), undo: () => v.ui.rebuild(ed), mustExec: true}); queueNotes(v);
}
function watchEraser(v){
  let on = false;
  v.box.addEventListener("pointerdown", e => { if (noteTool !== "erase" || e.button || v.old || !e.target.closest(".page")) return; e.preventDefault(); e.stopPropagation(); v.box.focus(); on = true; erase(v, e); }, true);
  v.box.addEventListener("pointermove", e => { if (on && e.buttons) erase(v, e); }, true);
  v.box.addEventListener("pointerup", () => on = false, true);
}

// ----------------------------------------------------------- the file was updated on the CMS
function showBanner(v){
  const b = $("#pbanner"); if (!b) return;
  if (v.old){
    b.hidden = false; b.innerHTML = `<span>Old version, from <code>_Old versions</code>. You can read it here, not write on it.</span><button class="link" onclick="showVersion(null)">Back to the new version</button>`;
  } else if (v.older){
    b.hidden = false; b.innerHTML = `<span>This file was updated; your notes were made on the old version.</span>
      ${v.older.file ? `<button class="link" onclick="showVersion('${v.older.sha}')">Show old version</button>` : ""}<button class="link" onclick="keepNotes()">Keep notes on the new version</button><button class="link" onclick="keepNotes(true)">Hide this</button>`;
  } else b.hidden = true;
}
function showVersion(sha){ prevOld = sha; prevKey = ""; refreshPreview(); }
async function keepNotes(dismiss){
  const v = V; finishNote(v); await saveNotes(v);
  const r = await act(() => api(`items/${v.id}/notes/carry`, dismiss ? {from: v.older.sha, dismiss} : {from: v.older.sha, n_pages: v.doc.numPages}));
  if (!dismiss) toast(r.lost ? `Copied ${r.kept} notes. ${r.lost} were on pages the new version doesn't have; they stay with the old one` : "Your notes are on the new version. Check that they're still in the right place");
  if (V === v){ prevKey = ""; refreshPreview(); }
}

// ----------------------------------------------------------- export
async function pdfWithNotes(url, pages){       // a second, hidden copy of the PDF in memory gets all the notes
  const {lib} = await loadPdfLib(), task = lib.getDocument({...pdfSource(url), disableAutoFetch: false});
  try {
    const doc = await task.promise; let k = 0;
    for (const n in pages) for (const d of pages[n]) doc.annotationStorage.setValue("pdfjs_internal_editor_" + k++, structuredClone(d));
    return await doc.saveDocument();
  } finally { task.destroy(); }
}
async function sendPdf(path, bytes){
  const r = await fetch("/api/" + path, {method: "POST", headers: {"X-Token": TOKEN, "X-Semester": SEM, "Content-Type": "application/pdf"}, body: bytes});
  const j = await r.json(); if (!r.ok) throw new Error(j.detail || j.error || "HTTP " + r.status);
  return j;
}
async function exportNotes(overwrite){
  const v = V; if (!v?.ready || v.old) return;
  $("#pvExport").disabled = true;
  finishNote(v);
  try {
    await saveNotes(v);
    const bytes = await pdfWithNotes(v.source.url, (await loadNotes(v.id)).pages);
    const j = await sendPdf(`items/${v.id}/export?sha=${v.sha}${overwrite ? "&overwrite=true" : ""}`, bytes);
    if (j.exists){
      $("#exportText").innerHTML = `<b>${esc(j.exists)}</b> is already there, from an earlier export. Replace it with a new copy?`;
      $("#exportModal").classList.add("show"); $("#exportYes").focus(); return;
    }
    toast(`Saved “${j.name}” next to the original` + (j.flat ? "" : ". Your notes are in it as PDF comments"));
  } catch(e){ toast("⚠ Couldn't export: " + e.message); }
  finally { if (V === v) showNoteBar(); }
}
function exportAgain(){ closeModals(); exportNotes(true); }
