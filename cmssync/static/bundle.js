// SPDX-License-Identifier: GPL-3.0-or-later
// The exam bundle dialog: one PDF from a course's files (bundle.py; choosing them: picker.js).
// B is your choice, with {per, marked, notes, named: you typed a name, replace, size: the last estimate}
let B = null, bundleAsk = 0, bundleTimer = 0, bundleMaking = false;

async function openBundle(key, exam){
  if (bundleMaking){ $("#bundleModal").classList.add("show"); return; }
  const keys = Object.keys(S.courses); if (!keys.length) return;
  key = keys.includes(key) ? key : keys[0];
  if (V?.ready){ finishNote(V); await saveNotes(V); }          // what you just wrote counts too
  const got = await act(() => api("bundle/" + key));
  B = newPick(key, got, {set: "bundleSet", open: "openBundle", named: false, replace: false, size: null, marked: false, notes: false, per: B?.per || 1,
    kinds: B?.kinds || new Set(["lecture","tutorial","sheet","assignment","exam","solution"])});
  const soon = exam ?? nextExam(key)?.id;
  if (soon) pickExam(B, soon);
  drawBundle(); $("#bundleModal").classList.add("show");
}
function bundleSet(change){ pickRedraw($("#bnBody"), open => { change(B); drawBundle(open); }); }
function bundleOnly(kind, from, to){ B.exam = ""; B.named = false; if (kind) B.kinds = new Set([kind]); else { B.from = from; B.to = to; B.none = false; } }
const bundleName = () => `${courseLabel(B.key)} - ${pickWhen(B)}${B.kinds.size === 1 ? " " + kindName(B, [...B.kinds][0]) : ""}${B.marked ? " (my notes)" : ""}`;
function drawBundle(open = false){
  const typed = B.named ? $("#bnName")?.value : null, noted = pickedShown(B).filter(f => f.marked && !f.why).length;
  $("#bnHead").textContent = "Make an exam bundle";
  $("#bnBody").innerHTML = `<p class="hint">One PDF with the files you pick, in order, with a table of contents you can click. Your own files stay as they are.</p>
    ${pickerHtml(B, open)}
    ${B.files.length ? `<div class="row" style="margin-top:10px"><label>Slides on each page, for lectures <select data-k="per" onchange="bundleSet(p=>p.per=+this.value)">${[1, 2, 4, 6].map(n => `<option ${n === B.per ? "selected" : ""}>${n}</option>`).join("")}</select></label></div>
    <label class="row"><input type="checkbox" data-k="marked" ${B.marked ? "checked" : ""} ${noted || B.marked ? "" : "disabled"} onchange="bundleSet(p=>{p.marked=this.checked;if(p.marked)p.notes=true})"> Only pages I wrote on or highlighted <span class="muted">${noted ? `(in <span class="num">${noted}</span> file${noted === 1 ? "" : "s"})` : "(none in these files)"}</span></label>
    <label class="row"><input type="checkbox" data-k="notes" ${B.notes ? "checked" : ""} ${noted || B.notes ? "" : "disabled"} onchange="bundleSet(p=>p.notes=this.checked)"> Include my highlights and notes</label>
    <div class="estimate" id="bnSize" role="status">${B.size || `<span class="muted">Counting the pages…</span>`}</div>
    <label class="row" style="display:block">Name<input type="text" id="bnName" maxlength="120" oninput="B.named=true;bundleReplace('')" onkeydown="if(event.key==='Enter'&&!$('#bnGo').disabled)makeBundle()"></label>
    <p class="muted path">Saved in ${pathHtml(B.folder)}</p>
    <p class="hint" id="bnExists" hidden></p>` : ""}`;
  if ($("#bnName")) $("#bnName").value = typed ?? bundleName();
  $("#bnBtns").innerHTML = `<button class="btn" onclick="closeModals()">Cancel</button><button class="btn primary" id="bnGo" ${pickFiles(B).some(B.usable) ? "" : "disabled"} onclick="makeBundle()">Make bundle</button>`;
  B.replace = false;
  clearTimeout(bundleTimer); if (B.files.length) bundleTimer = setTimeout(countBundle, 120);
}
const bundleBody = () => ({course: B.key, ids: pickFiles(B).map(f => f.id), per: B.per, marked: B.marked});
async function countBundle(){    // how many pages, how big: counted by the app, the same way as it's made
  const b = B, run = ++bundleAsk; let r;
  try { r = await api("bundle", {...bundleBody(), ask: "size"}); } catch(e){ if (run === bundleAsk && $("#bnSize")) $("#bnSize").innerHTML = `<span class="muted">${esc(e.message)}</span>`; return; }
  if (run !== bundleAsk || b !== B || bundleMaking || !$("#bnSize")) return;
  b.size = r.files ? `<div class="big">about <b class="num">${r.pages}</b> pages · <b class="num">${fmtSize(r.size)}</b> <span class="muted">from ${plural(r.files, "file")}</span></div>
    ${unknownHtml(r.unknown)}${officeHtml(pickFiles(b))}
    ${r.left.length ? `<details><summary><span class="num">${r.left.length}</span> left out</summary>${whyList(r.left)}</details>` : ""}${splitHint(r.split)}` : `<span class="muted">Nothing to put in: choose other weeks, types or files.</span>`;
  $("#bnSize").innerHTML = b.size; $("#bnGo").disabled = !r.files;
}
const unknownHtml = n => n ? `<div class="muted">Plus <span class="num">${n}</span> Office file${n === 1 ? " that doesn't" : "s that don't"} say how long ${n === 1 ? "it is" : "they are"}.</div>` : "";
function officeHtml(files){
  const n = files.filter(f => f.convert && !f.why).length;
  return n ? `<div class="muted">Office makes PDFs of <span class="num">${n}</span> file${n === 1 ? "" : "s"} first; that can take a few minutes.</div>` : "";
}
function splitHint(split){       // over about 500 pages or 100 MB
  if (!split) return "";
  const b = (label, pages, js) => `<button class="btn small" onclick="bundleSet(()=>${js})">${label} <span class="muted num">${pages} p</span></button>`;
  const kinds = split.kinds.length > 1 ? split.kinds.map(k => b("Only " + kindName(B, k.kind).toLowerCase(), k.pages, `bundleOnly('${k.kind}')`)).join("") : "";
  const weeks = split.weeks.map(w => b(w.from === w.to ? "Week " + w.from : `Weeks ${w.from}-${w.to}`, w.pages, `bundleOnly('',${w.from},${w.to})`)).join("");
  return `<div class="bigwarn"><b>That's a very big PDF.</b> It will be slow to open and long to print. Better make a few smaller ones:
    ${kinds ? `<div class="opts">One per type: ${kinds}</div>` : ""}${weeks ? `<div class="opts">A few weeks each: ${weeks}</div>` : ""}</div>`;
}
function bundleReplace(name){    // an older bundle has this name: ask
  B.replace = !!name; $("#bnExists").hidden = !name; $("#bnGo").textContent = name ? "Replace it" : "Make bundle"; $("#bnGo").disabled = !pickFiles(B).some(B.usable);
  if (name){ $("#bnExists").innerHTML = `<b>${esc(name)}</b> is already there, from an earlier bundle. Replace it, or type another name.`; $("#bnExists").scrollIntoView({block: "nearest"}); }
}

// ----------------------------------------------------------- making it
async function makeBundle(){
  if (making) return toast("⚠ Something is already being made. Try again when it's done.");
  const b = B, name = $("#bnName").value, body = {...bundleBody(), name, overwrite: b.replace};
  $("#bnGo").disabled = true;
  try {
    const there = await api("bundle", {...body, ask: "name"});
    if (there.exists) return bundleReplace(there.exists);
  } catch(e){ $("#bnGo").disabled = false; return toast("⚠ " + e.message); }
  making = {}; bundleMaking = true; let j;
  try { j = await makeIt("bundle", body, pickFiles(b), b.notes, bundleStep); } catch(e){ j = {error: e.message}; }
  making = null; bundleMaking = false;
  if (j.exists){ b.named = false; drawBundle(); $("#bnName").value = name; b.named = true; return bundleReplace(j.exists); }
  bundleEnd(j);
}
function bundleStep(text, part){
  $("#bnHead").textContent = "Making the bundle…";
  if (!$("#bnStep")){
    $("#bnBody").innerHTML = `<p id="bnStep" role="status"></p><div class="bar" style="width:100%"><div id="bnBar"></div></div><p class="hint" style="margin-top:10px">You can close this and go on; it tells you when it's done.</p>`;
    $("#bnBtns").innerHTML = `<button class="btn" onclick="stopMaking(this)">Cancel</button><button class="btn" onclick="closeModals()">Close</button>`;
  }
  $("#bnStep").textContent = text; $("#bnBar").style.width = Math.round(100 * part) + "%";
}
function bundleEnd(j){
  const open = $("#bundleModal").classList.contains("show");
  if (j.cancelled){ if (open) closeModals(); return toast("Cancelled. No bundle was made."); }
  if (!open) toast(j.error ? "⚠ " + j.error : `The bundle “${j.name}” is ready`);
  const file = more => `act(()=>api('open',{path:B.path${more}}))`;
  B.path = j.path;
  $("#bnHead").textContent = j.error ? "The bundle wasn't made" : "Your bundle is ready";
  $("#bnBody").innerHTML = j.error ? `<div class="err">${esc(j.error)}</div>` : `<p><b>${esc(j.name)}</b><br>${plural(j.files, "file")}, ${plural(j.pages, "page")}</p><p class="muted path">${pathHtml(j.path)}</p>
    ${j.big ? `<p class="hint">That's a very big PDF. If it's slow to open, make one per type or for a few weeks instead.</p>` : ""}
    ${plainHtml(j)}${j.skipped.length ? `<details open><summary><span class="num">${j.skipped.length}</span> not in it</summary>${whyList(j.skipped)}</details>` : ""}`;
  $("#bnBtns").innerHTML = (j.error ? "" : `<button class="btn" onclick="${file(",reveal:true")}">Show in folder</button><button class="btn primary" onclick="${file("")}">Open</button>`) + `<button class="btn" onclick="closeModals()">Close</button>`;
}
