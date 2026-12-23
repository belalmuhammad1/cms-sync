// SPDX-License-Identifier: GPL-3.0-or-later
// Side by side: a sheet and its solution (or any two files of a course) in two panes, each with its own scroll and zoom.
// The left pane is the normal viewer (V, viewer.js). The right one (W) is for reading: your notes show, but you write on the left.
let W = null;                   // the open PDF on the right, or null
let sideId = null;              // the file on the right (also while it loads, or when it's a picture)
let sideRun = 0, sideWasFull = false;
let syncOn = false, syncGap = 0, syncLead = null;       // turn pages together: right page = left page + gap; lead: the pane you use

const fileOf = id => ITEMS.find(x => x.content_id === id);
const readable = i => i && onLaptop(i) && /\.(pdf|pptx?|ppsx?|docx?|rtf|png|jpe?g|gif|bmp|webp)$/i.test(i.ext || "");
const partnersOf = i => (i.pairs || []).map(fileOf).filter(readable);
const pairHint = i => { const p = partnersOf(i); return p.length ? "Side by side with " + p[0].title : "Side by side with another file…"; };
const pairLink = i => { const p = onLaptop(i) ? partnersOf(i) : [];
  return p.length ? ` <button class="link icbtn" title="${esc(pairHint(i))}" aria-label="${esc(pairHint(i))}" onclick="event.stopPropagation();openPair('${i.content_id}','${p[0].content_id}')">${icon("link")}</button>` : ""; };

function openPair(left, right){          // from the list, a pair's button, or "swap"
  const was = sideId ? sideWasFull : isFull();
  if (prevId !== left || !$("#pview")){ sel = left; openPreview(left, right); selectRow(left); }
  sideWasFull = was; sideId = right; setFull(true);
  if (!$("#pside").childElementCount) showSide();
}
function sideButton(){
  if (sideId) return closeSide();
  const i = fileOf(prevId), p = partnersOf(i);
  p.length ? openPair(prevId, p[0].content_id) : choosePair();
}
function closeSide(stay){                // stay: only the pane goes, because the panel is drawn again
  dropSide();
  if (stay) return;
  sideId = null; syncOn = false; $("#pside") && ($("#pside").hidden = true, $("#pside").innerHTML = "");
  fullButton();
  if (!sideWasFull) setFull(false);
}
function dropSide(){
  const w = W; sideRun++; if (!w) return;
  if (w.ready) rememberView(w.id, {page: w.page});
  W = null; w.sizes?.disconnect(); w.viewer.setDocument(null); w.links.setDocument(null); w.stop.abort(); w.task.destroy();
}

async function showSide(){
  const box = $("#pside"), i = fileOf(sideId), left = fileOf(prevId); if (!box || !i || !left) return;
  dropSide(); const run = sideRun, now = () => run === sideRun && $("#pside") === box;
  const mine = partnersOf(left), t = (id, ic, title, js) => `<button id="${id}" title="${title}" aria-label="${title}" onclick="${js}">${icon(ic)}</button>`;
  box.hidden = false; fullButton();
  box.innerHTML = `<div class="ptools">
      <select id="psFile" aria-label="File on the right" onchange="this.value ? (sideId = this.value, showSide()) : choosePair()">${[...mine, ...(mine.includes(i) ? [] : [i])].map(p => `<option value="${p.content_id}" ${p === i ? "selected" : ""}>${esc(p.title)}</option>`).join("")}<option value="">Another file…</option></select>
      <span id="psTools" hidden>${t("psPrev", "chevron-up", "Previous page", "sideDo('previousPage')")}${t("psNext", "chevron-down", "Next page", "sideDo('nextPage')")}
        <input type="number" id="psPage" min="1" aria-label="Page on the right" onchange="syncLead = W; W.viewer.currentPageNumber = Math.max(1, Math.min(W.doc.numPages, Math.round(+this.value) || W.page)); this.value = W.page"><span class="num muted" id="psCount"></span>
        ${t("psOut", "zoom-out", "Zoom out", "W.viewer.decreaseScale()")}<span class="num" id="psZoom"></span>${t("psIn", "zoom-in", "Zoom in", "W.viewer.increaseScale()")}${t("psWidth", "move-horizontal", "Fit width", "W.viewer.currentScaleValue = 'page-width'")}<i></i>
</span>
      <button id="psMore" title="More" aria-label="More for these two files" aria-haspopup="menu" aria-expanded="false" onclick="popMenu(this,sideMenu())">${icon("ellipsis")}</button>${t("psClose", "x", "Close this side (Esc)", "closeSide()")}</div>
    <div class="pview" id="psview"><span class="muted">Loading…</span></div>`;
  try {
    const id = i.content_id, info = await api(`items/${id}/info`); if (!now()) return;
    if (info.view === "pdf" || info.view === "office" && info.converted) await sidePdf(i, now, `/api/items/${id}/${info.view === "pdf" ? "file" : "pdf"}`);
    else if (info.view === "image"){ await showPicture(`/api/items/${id}/file`, i.title, now, "#psview"); if (now()) markSeen(i); }
    else $("#psview").innerHTML = empty(fileIcon(i.ext), esc(i.title), info.can_convert ? `<br><button class="btn" onclick="sideConvert('${id}', this)">Preview as PDF</button>` : info.view === "office" ? noOffice(i.ext) + `<br>${openBtn(id)}` : "No preview for this kind of file.");
  } catch(e){ if (now()){ dropSide(); $("#psTools").hidden = true; $("#psview").innerHTML = empty("file", "Can't show this file here", esc(e.message)); } }
}
async function sideConvert(id, b){
  b.disabled = true; b.textContent = "Office is making a PDF of it…";
  try { await act(() => api(`items/${id}/convert`, {})); } catch(e){}
  if (sideId === id) showSide();
}
async function sidePdf(i, now, url){
  const [{lib, web}, got] = await Promise.all([loadPdfLib(), loadNotes(i.content_id, null)]); if (!now()) return;
  const w = W = {...pdfParts(lib, web, url, $("#psview"), i.title), id: i.content_id, item: i, old: true, page: 1, ready: false};      // old: notes can be read, not written
  watchNotes(w, got);
  const doc = w.doc = await w.task.promise; if (!now()) return;
  const first = Math.min(i.last_page || 1, doc.numPages);
  w.bus.on("pagesinit", () => { w.viewer.currentScaleValue = "page-width"; if (first > 1) w.viewer.currentPageNumber = first; w.page = first; w.ready = true; sideTools(); markSeen(i); });
  w.bus.on("pagesloaded", () => { if (w.page === first && first > 1) w.viewer.scrollPageIntoView({pageNumber: first}); });
  w.bus.on("pagechanging", e => { if (!w.ready) return; w.page = e.pageNumber; sideTools(); syncPages(w); });
  w.bus.on("scalechanging", sideTools);
  w.sizes = new ResizeObserver(() => requestAnimationFrame(() => { if (W === w && w.ready && w.box.clientWidth && isNaN(w.viewer.currentScaleValue)) w.viewer.currentScaleValue = w.viewer.currentScaleValue; }));
  w.viewer.setDocument(doc); w.links.setDocument(doc);
  await w.viewer.firstPagePromise; if (!now()) return;
  w.sizes.observe(w.box); $("#psCount").textContent = "/ " + doc.numPages; $("#psPage").max = doc.numPages; $("#psTools").hidden = false;
}
function sideTools(){
  const w = W; if (!w?.ready || !$("#psPage")) return;
  if (document.activeElement !== $("#psPage")) $("#psPage").value = w.page;
  $("#psPrev").disabled = w.page <= 1; $("#psNext").disabled = w.page >= w.doc.numPages;
  $("#psZoom").textContent = Math.round(w.viewer.currentScale * 100) + "%";
  $("#psWidth").classList.toggle("on", w.viewer.currentScaleValue === "page-width");
}
const sideMenu = () => [...(V?.ready && W?.ready ? [[syncOn ? "Stop turning pages together" : "Turn pages together", "toggleSync()"]] : []), ["Swap the two files", `openPair('${sideId}','${prevId}')`],
  ...(partnersOf(fileOf(prevId)).includes(fileOf(sideId)) ? [["They don't belong together", "unpair()"]] : [])];
function sideDo(what){ syncLead = W; W.viewer[what](); }

// ----------------------------------------------------------- turning pages together
function toggleSync(){
  if (!V?.ready || !W?.ready) return toast("Pages can only turn together when both files are PDFs.");
  syncOn = !syncOn; syncGap = W.page - V.page; sideTools();
  if (syncOn) toast(syncGap ? `Pages turn together: page ${V.page} with page ${W.page}` : "Pages turn together");
}
for (const e of ["pointerdown", "wheel", "keydown"]) document.addEventListener(e, ev => {      // only the pane you use leads: the other one never pulls it back
  if (W && ev.target.closest?.("#prev")) syncLead = ev.target.closest("#pside") ? W : V;
}, {capture: true, passive: true});
function syncPages(from){
  if (!syncOn || !V?.ready || !W?.ready || from !== syncLead) return;
  const to = from === V ? W : V, n = Math.max(1, Math.min(to.doc.numPages, from.page + (from === V ? syncGap : -syncGap)));
  if (to.page !== n) to.viewer.currentPageNumber = n;
}

// ----------------------------------------------------------- your own pairs
function choosePair(){
  const i = fileOf(prevId), side = fileOf(sideId); if (!i) return;
  if ($("#psFile") && side) $("#psFile").value = sideId;
  const all = ITEMS.filter(x => x !== i && x.course_key === i.course_key && readable(x)).sort((a, b) => a.title.localeCompare(b.title, undefined, {numeric: true}));
  if (!all.length) return toast("There's no other file of this course on your PC to show next to it.");
  const list = q => all.filter(x => x.title.toLowerCase().includes(q.toLowerCase())).map(x => `<button class="shit" onclick="pairWith('${x.content_id}')">${icon(fileIcon(x.ext))}<span>${esc(x.title)} <span class="muted">${esc(weekLabel(x.week))}</span></span></button>`).join("") || `<p class="hint">No file is called that.</p>`;
  tell("Open next to “" + esc(i.title) + "”", `<input type="text" id="pairQ" placeholder="Find a file…" aria-label="Find a file" style="width:100%">
    <label class="row"><input type="checkbox" id="pairKeep" checked> Remember them as a pair</label><div id="pairList" style="max-height:44vh;overflow-y:auto">${list("")}</div>`);
  $("#pairQ").addEventListener("input", e => $("#pairList").innerHTML = list(e.target.value));
}
async function pairWith(id){
  const left = prevId, keep = $("#pairKeep").checked; closeModals();
  if (keep){ await act(() => api("pairs", {a: left, b: id, on: true})); await newPairs(); }
  if (prevId !== left) return;
  if (sideId){ sideId = id; showSide(); } else openPair(left, id);
}
async function unpair(){
  const a = prevId, b = sideId; await act(() => api("pairs", {a, b, on: false}), "Not a pair any more");
  await newPairs(); if (sideId === b) closeSide();
}
async function newPairs(){ await loadItems(); if (tab === "files") renderFiles(); const i = fileOf(prevId); if (i) fullButton(); }
