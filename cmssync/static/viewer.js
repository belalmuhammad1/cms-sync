// SPDX-License-Identifier: GPL-3.0-or-later
// The panel on the right of Files: the PDF viewer (pdf.js, bundled in /pdfjs/), pictures, and Office files.
// Loaded by index.html, which has the shared helpers ($, esc, icon, api, act, toast, ITEMS, S...).
const PDFJS = "/pdfjs/";
let prevId = null, prevKey = "", prevRun = 0, prevTimer = 0;
let V = null;                   // the open PDF: {id, viewer, bus, box, doc, page, ready...}
let prevAim = null;             // opened from Search: {id, page, words, text}, until its page is shown
let prevOld = null;             // fingerprint of the old version shown instead of the file, or null
let thumbsOn = false;           // page thumbnails shown?
const converting = new Set();   // files Office is turning into a PDF now
let pdfLib = null;

function loadPdfLib(){          // only when the first PDF is shown; comes with the app, not from the internet
  return pdfLib ||= (async () => {
    const lib = globalThis.pdfjsLib = await import(PDFJS + "pdf.min.mjs");
    lib.GlobalWorkerOptions.workerSrc = PDFJS + "pdf.worker.min.mjs";
    const css = Object.assign(document.createElement("link"), {rel: "stylesheet", href: PDFJS + "web/pdf_viewer.css"});
    document.head.prepend(css);                         // first, so the app's own style wins
    return {lib, web: await import(PDFJS + "web/pdf_viewer.mjs")};
  })().catch(e => { pdfLib = null; throw e; });
}

// ----------------------------------------------------------- the panel
function openPreview(id, side = null){ closeSide(true); sideId = side; if (id !== prevId) prevOld = null; if (id !== prevAim?.id) prevAim = null; prevId = id; prevKey = ""; refreshPreview(); }
function closePreview(){ closeSide(true); sideId = null; prevId = prevOld = prevAim = null; refreshPreview(); renderFilesTable(); }
// roughly how long it takes to read: about a minute a page. Said as an estimate everywhere
const readTime = n => `<span title="A rough estimate: about one minute a page">${n} page${n > 1 ? "s" : ""}, about ${n < 10 ? n : Math.round(n / 5) * 5} min</span>`;
const whereIs = i => [courseLabel(i.course_key), i.week && weekLabel(i.week), onLaptop(i) ? "on your PC" : "not downloaded yet"].filter(Boolean).join(" · ");
function fullButton(){           // the solution of a sheet, or any other file next to this one
  const b = $("#pvPair"), i = fileOf(prevId); if (!b || !i) return;
  const p = partnersOf(i)[0]; b.innerHTML = `${icon("columns-2")} ${sideId ? "Close side by side" : p ? "Show " + (/sol/i.test(p.title) ? "solution" : "sheet") : "Side by side…"}`; b.title = pairHint(i);
}
function openFull(id){           // double click, or “Open full view”
  const i = fileOf(id); if (!i) return;
  if (tab !== "files") showFile(id); else if (prevId !== id) openPreview(id);
  selectRow(id);
  if (onLaptop(i) && readable(i)) setFull(true); else if (onLaptop(i)) openFile(id);
}
function refreshPreview(){       // draws again only if that file changed
  const box = $("#prev"), i = ITEMS.find(x => x.content_id === prevId);
  if (!i) finishNote(V);           // before it's hidden: a text note is measured on the screen
  if (box.hidden === !!i){           // the list gets narrower or wider: the file you clicked stays where it is on the screen
    const row = $("#filesTable tr.sel"), y = row?.getBoundingClientRect().top;
    box.hidden = !i; $("#t-files").classList.toggle("withprev", !!i); weekSpan();
    if (row) $("main").scrollBy({top: row.getBoundingClientRect().top - y, behavior: "instant"});
  }
  if (!i){ closeSide(true); sideId = null; prevRun++; prevKey = ""; closePdf(); setFull(false); box.innerHTML = ""; return; }
  const key = [i.content_id, i.status, i.local_path, i.changed_at, i.plan_name, i.plan_folder].join("|");
  if (sideId && !fileOf(sideId)) closeSide();
  if ($("#pbtns") && prevKey.startsWith(i.content_id + "|")){ $("#pbtns").innerHTML = fileButtons(i); $("#pstudy").innerHTML = $("#pstudy2").innerHTML = studyBtn(i); }
  if (key === prevKey) return;
  closePdf();
  const detWas = $("#pdet")?.hidden === false;
  prevKey = key; const run = ++prevRun, here = onLaptop(i), tool = (id, ic, title, js) => `<button id="${id}" title="${title}" aria-label="${title}" onclick="${js}">${icon(ic)}</button>`;
  box.innerHTML = `<div class="phead"><button class="btn" id="pvBack" title="Back to the list (Esc)" onclick="setFull(false)">${icon("chevron-left")} Back</button>
      <div class="ptitle"><b title="${esc(i.title)}">${esc(i.title)}</b><div class="pmeta" title="${esc((here ? "In your folder: " : "Goes to: ") + relPath(i))}">${esc(whereIs(i))}</div></div>
      ${newTag(i)}${uiStatus(i)[0] === "have" ? "" : badge(i)}
      ${here ? `<button class="btn fullonly" id="pvPair" onclick="sideButton()"></button>` : ""}<span class="fullonly" id="pstudy2">${studyBtn(i)}</span>
      <span id="pbtns" class="pbtns"></span>
      <span id="pexpand" class="sideonly" hidden><button class="btn primary" id="pvFull" onclick="setFull(true)">Open full view</button></span>
      <button class="fullonly" title="More" aria-label="More for ${esc(i.title)}" aria-haspopup="menu" aria-expanded="false" onclick="popMenu(this,FILE_MENU)">${icon("ellipsis")}</button>
      <button class="sideonly" title="Close (Esc)" aria-label="Close the preview" onclick="closePreview()">${icon("x")}</button></div>
    <div class="pbar"><div class="ptools" id="ptools" hidden>
      ${tool("pvThumbs", "panel-left", "Page thumbnails", "toggleThumbs()")}<i></i>
      ${tool("pvPrev", "chevron-up", "Previous page (←)", "V.viewer.previousPage()")}${tool("pvNext", "chevron-down", "Next page (→)", "V.viewer.nextPage()")}
      <input type="number" id="pvPage" min="1" aria-label="Page" onchange="goPage(+this.value)"><span class="num muted" id="pvCount"></span><i></i>
      ${tool("pvOut", "zoom-out", "Zoom out (−)", "V.viewer.decreaseScale()")}<span class="num" id="pvZoom"></span>${tool("pvIn", "zoom-in", "Zoom in (+)", "V.viewer.increaseScale()")}
      ${tool("pvWidth", "move-horizontal", "Fit width", "fit('page-width')")}${tool("pvFit", "scan", "Fit page", "fit('page-fit')")}<i></i>
      ${tool("pvFind", "search", "Search in this file (Ctrl+F)", "openFind()")}</div>${noteBar()}</div>
    <div class="pfind" id="pfind" hidden><input type="text" id="pvQuery" placeholder="Search in this file…" aria-label="Search in this file"><span class="num muted" id="pvHits" aria-live="polite"></span>
      ${tool("pvUp", "chevron-up", "Previous match (Shift+Enter)", "findNext(true)")}${tool("pvDown", "chevron-down", "Next match (Enter)", "findNext(false)")}${tool("pvNoFind", "x", "Close the search (Esc)", "closeFind()")}</div>
    <div class="pnote" id="pbanner" hidden></div>
    <div class="pnote" id="pnote" hidden></div>
    <div class="pbody"><div id="pleft"><b>${esc(i.title)}</b> <span class="muted">· you can write on this one</span></div><div id="pthumbs" hidden></div>
      <div class="pview" id="pview">${here ? `<span class="muted">Loading…</span>` : empty("download", uiStatus(i)[1], (i.remote_size != null ? fmtSize(i.remote_size) + " on the CMS" : "Not on your PC") + (canDownload(i) ? `<br><br><button class="btn primary" onclick="itemAct('${i.content_id}','download')">Download</button>` : ""))}</div><div id="pside" hidden></div></div>
    <div id="pfoot" class="sideonly">${tool("pfPrev", "chevron-up", "Previous page (←)", "V.viewer.previousPage()")}${tool("pfNext", "chevron-down", "Next page (→)", "V.viewer.nextPage()")}<span class="grow" id="pfPage"></span>
      <span id="pstudy">${studyBtn(i)}</span><button title="More" aria-label="More for ${esc(i.title)}" aria-haspopup="menu" aria-expanded="false" onclick="popMenu(this,FILE_MENU)">${icon("ellipsis")}</button></div>
    <div id="pdet" ${detWas ? "" : "hidden"}><dl id="pinfo"><dt>CMS</dt><dd>${esc([i.category, weekLabel(i.week)].filter(Boolean).join(" · "))}</dd>
      ${i.description ? `<dt>Note</dt><dd>${esc(i.description)}</dd>` : ""}
      <dt>${here ? "Where" : "Goes to"}</dt><dd>${pathHtml(relPath(i))}</dd>${planReason(i) ? `<dt>Name</dt><dd>${esc(planReason(i))}</dd>` : ""}
      ${i.seen || i.seen_app ? `<dt>Opened</dt><dd>${[i.seen && "on the CMS", i.seen_app && "here, " + new Date(i.seen_app*1000).toLocaleDateString([], {dateStyle: "medium"})].filter(Boolean).join(" · ")}</dd>` : ""}</dl></div>`;
  $("#pbtns").innerHTML = fileButtons(i); $("#pfPrev").hidden = $("#pfNext").hidden = true;
  fullButton();                    // drawn again while it fills the window
  $("#pvQuery").addEventListener("input", () => { clearTimeout(prevTimer); prevTimer = setTimeout(() => sendFind(""), 250); });
  $("#pvQuery").addEventListener("keydown", e => {
    if (e.key === "Enter"){ e.preventDefault(); findNext(e.shiftKey); }
    if (e.key === "Escape"){ e.stopPropagation(); closeFind(); }
  });
  if (here){ showContent(i, run); if (sideId){ setFull(true); showSide(); } } else setFull(false);
}
const isFull = () => $("#prev").classList.contains("full");
function setFull(on){            // fills the whole app window; Esc goes back
  if (on === isFull()) return;
  if (!on && sideId){ sideWasFull = true; closeSide(); }
  if (!on && noteTool) setTool(noteTool);         // writing is only in the full view
  $("#prev").classList.toggle("full", on); document.body.classList.toggle("reading", on);
  fullButton();
  if (on) V?.box.focus();
}
function fact(k, v){ $("#pinfo").insertAdjacentHTML("afterbegin", `<dt>${k}</dt><dd>${esc(v)}</dd>`); }

async function showContent(i, run){
  const id = i.content_id, now = () => run === prevRun;
  try {
    const info = await api(`items/${id}/info`); if (!now()) return;
    fact("Changed", new Date(info.modified*1000).toLocaleString([], {dateStyle:"medium", timeStyle:"short"}));
    fact("Size", fmtSize(info.size));
    if (info.count) fact("Length", `${info.count} ${info.unit}`);
    if (prevOld){
      const q = "?version=" + prevOld;
      if (info.view === "office") await api(`items/${id}/convert${q}`, {});
      if (now()) await showPdf(i, now, `/api/items/${id}/${info.view === "office" ? "pdf" : "file"}${q}`, prevOld);
    }
    else if (info.view === "pdf") await showPdf(i, now, `/api/items/${id}/file`);
    else if (info.view === "image"){ await showPicture(`/api/items/${id}/file`, i.title, now); if (now()) markSeen(i); }
    else if (info.view === "office" && info.converted) await showPdf(i, now, `/api/items/${id}/pdf`);
    else if (info.view === "office") await showOffice(i, info, now);
    else $("#pview").innerHTML = empty(fileIcon(i.ext), `${esc((i.ext||"").slice(1).toUpperCase() || "This")} file`, `No preview for this kind of file.<br><br>${openBtn(id)}`);
  } catch(e){
    if (!now()) return;
    closePdf(); $("#ptools").hidden = $("#pexpand").hidden = true; setFull(false);
    const why = e.name === "PasswordException" ? "It has a password." : e.name === "InvalidPDFException" ? "It isn't a valid PDF, or it's damaged." : esc(e.message);
    $("#pview").innerHTML = empty("file", "Can't show this file here", `${why}<br><br>${openBtn(id)}`);
  }
}
const openBtn = id => `<button class="btn primary" onclick="openFile('${id}')">Open</button>`;
async function showPicture(url, label, now, into = "#pview"){
  const r = await fetch(url, {headers: {"X-Token": TOKEN, "X-Semester": SEM}});
  if (!r.ok) throw new Error("That file can't be read (" + r.status + ").");
  const img = new Image(), blob = URL.createObjectURL(await r.blob());
  img.src = blob; img.alt = label; try { await img.decode(); } finally { URL.revokeObjectURL(blob); }
  if (now()){ $(into).replaceChildren(img); $("#pexpand").hidden = false; }
}

// ----------------------------------------------------------- PowerPoint and Word
const officeApp = ext => /^\.pp/.test(ext) ? "PowerPoint" : /^\.xl/.test(ext) ? "Excel" : "Word";
const noOffice = ext => `Showing it here as a PDF needs Microsoft ${officeApp(ext)}. “Open” works without it, in any program that can read it.`;
async function showOffice(i, info, now){
  const id = i.content_id;
  let picture = true;
  try { await showPicture(`/api/items/${id}/thumb`, "First page of " + i.title, now); } catch(e){ picture = false; }
  if (!now()) return;
  if (!picture && !info.can_convert){
    $("#pview").innerHTML = empty(fileIcon(i.ext), "Can't be shown here without Microsoft Office", `“Open” works in any program that can read it.<br><br>${openBtn(id)}`); return;
  }
  if (!picture) $("#pview").innerHTML = empty(fileIcon(i.ext), `${esc(i.ext.slice(1).toUpperCase())} file`, "Press “Preview as PDF” to see it here.");
  const n = $("#pnote"); n.hidden = false;
  n.innerHTML = converting.has(id) ? `<span class="spin">${icon("refresh-cw")}</span> Office is making a PDF of it…`
    : openBtn(id) + (info.can_convert ? `<button class="btn" onclick="previewAsPdf('${id}')">Preview as PDF</button>` : `<span class="muted">${noOffice(i.ext)}</span>`);
}
async function previewAsPdf(id){  // Office works in the background; you can go on with other files
  const title = ITEMS.find(x => x.content_id === id)?.title, again = () => { if (prevId === id){ prevKey = ""; refreshPreview(); } };
  converting.add(id); again();
  try { await act(() => api(`items/${id}/convert`, {})); if (prevId !== id) toast(`“${title}” is ready to preview`); }
  catch(e){} finally { converting.delete(id); again(); }
}

// ----------------------------------------------------------- the PDF viewer
const pdfSource = url => ({url, httpHeaders: {"X-Token": TOKEN, "X-Semester": SEM}, disableAutoFetch: true, disableStream: true,
  cMapUrl: PDFJS+"cmaps/", standardFontDataUrl: PDFJS+"standard_fonts/", wasmUrl: PDFJS+"wasm/", iccUrl: PDFJS+"iccs/"});
// one pdf.js viewer in `into`: the panel's own, or the right side of two (pairs.js)
function pdfParts(lib, web, url, into, title){
  const box = Object.assign(document.createElement("div"), {className: "pdfbox", tabIndex: 0});
  box.setAttribute("aria-label", "Pages of " + title); box.innerHTML = `<div class="pdfViewer"></div>`;
  into.replaceChildren(box);
  const stop = new AbortController(), bus = new web.EventBus();
  const links = new web.PDFLinkService({eventBus: bus, externalLinkTarget: web.LinkTarget.BLANK});
  const find = new web.PDFFindController({eventBus: bus, linkService: links});
  const viewer = new web.PDFViewer({container: box, viewer: box.firstChild, eventBus: bus, linkService: links, findController: find,
    annotationMode: lib.AnnotationMode.ENABLE, annotationEditorMode: lib.AnnotationEditorType.NONE,
    annotationEditorHighlightColors: Object.entries(S.note_colours).map(c => c.join("=")).join(","),
    imageResourcesPath: PDFJS + "web/images/", abortSignal: stop.signal, removePageBorders: true});
  links.setViewer(viewer);
  const source = pdfSource(url);
  return {box, stop, bus, links, viewer, source, task: lib.getDocument({...source})};
}
async function showPdf(i, now, url, old = null){
  const [{lib, web}, got] = await Promise.all([loadPdfLib(), loadNotes(i.content_id, old)]); if (!now()) return;
  const parts = pdfParts(lib, web, url, $("#pview"), i.title), {box, bus, links, viewer, task} = parts, aim = !old && prevAim?.id === i.content_id ? prevAim : null, start = aim?.page || i.last_page || 1;
  const v = V = {...parts, id: i.content_id, item: i, old, page: 1, ready: false};
  noteTool = null; watchNotes(v, got); watchEraser(v);
  const doc = v.doc = await task.promise; if (!now()) return;
  const first = Math.min(start, doc.numPages);
  bus.on("pagesinit", () => {
    viewer.currentScaleValue = "page-width"; if (first > 1) viewer.currentPageNumber = first;
    v.page = v.saved = first; v.ready = true; showTools(); showNoteBar(); showBanner(v); markSeen(i, old);
  });
  bus.on("pagesloaded", () => { if (v.page === first && first > 1) viewer.scrollPageIntoView({pageNumber: first}); if (aim && aim === prevAim) showAim(v); });  // real page sizes known now
  bus.on("pagechanging", e => {
    if (!v.ready) return;
    v.page = e.pageNumber; showTools(); syncPages(v);
    if (v.page !== first) $("#pnote").hidden = true;
    clearTimeout(v.timer); v.timer = setTimeout(() => savePage(v), 500);
  });
  bus.on("scalechanging", showTools);
  bus.on("updatefindmatchescount", e => showHits(e.matchesCount));
  bus.on("updatefindcontrolstate", e => showHits(e.matchesCount, e.state));
  v.sizes = new ResizeObserver(() => requestAnimationFrame(() => { if (V === v && v.ready && box.clientWidth && isNaN(viewer.currentScaleValue)) viewer.currentScaleValue = viewer.currentScaleValue; }));
  viewer.setDocument(doc); links.setDocument(doc);
  await viewer.firstPagePromise; if (!now()) return;
  v.sizes.observe(box);
  const n = `${doc.numPages} page${doc.numPages > 1 ? "s" : ""}`;
  if ($("#pinfo dt").textContent !== "Length") fact("Length", n);
  $("#pvCount").textContent = "/ " + doc.numPages; $("#pvPage").max = doc.numPages;
  $("#ptools").hidden = $("#pexpand").hidden = false;
  if (first > 1 && !aim){ $("#pnote").hidden = false; $("#pnote").innerHTML = `<span>Continue from page <b class="num">${first}</b></span><button class="link" onclick="goPage(1)">Start from page 1</button>`; }
  if (thumbsOn) drawThumbs();
  if (isFull()) box.focus();
}
function closePdf(){
  closeSide(true);
  const v = V; if (!v) return;
  clearTimeout(v.timer); if (v.ready){ savePage(v); finishNote(v); saveNotes(v); }
  V = null; noteTool = null; clearTimeout(v.noteTimer);
  v.sizes?.disconnect(); v.thumbs?.disconnect(); v.viewer.setDocument(null); v.links.setDocument(null); v.stop.abort(); v.task.destroy();
}
// time in the viewer, for "4 days in a row": only while it's in front of you and you did something lately
const READ_STEP = 15, READ_IDLE = 5 * 60e3;
let touched = Date.now();
for (const e of ["mousemove", "keydown", "wheel", "pointerdown"]) addEventListener(e, () => touched = Date.now(), {capture: true, passive: true});
setInterval(() => {
  if (V?.ready && tab === "files" && document.hasFocus() && Date.now() - touched < READ_IDLE) api("reading", {seconds: READ_STEP}).catch(() => {});
}, READ_STEP * 1000);
function savePage(v){            // where you stopped reading; the file opens there next time
  if (v.page === v.saved || v.old) return;
  v.saved = v.page; rememberView(v.id, {page: v.page, item: v.item});
}
// "Updated since you studied" goes away when the new version is really in front of you: not for the old
// version, and not when an update arrives while the app is in the tray with this file open
function markSeen(i, old){
  const opened = !old && document.hasFocus();
  rememberView(i.content_id, {opened});
  if (!old && !opened){ const run = prevRun; addEventListener("focus", () => { if (run === prevRun) markSeen(i); }, {once: true}); }
}
function rememberView(id, {page, opened}){
  const i = ITEMS.find(x => x.content_id === id);
  if (i){ i.seen_app = Date.now()/1000; if (page) i.last_page = page; if (opened && i.recheck){ i.recheck = null; renderFilesTable(); } }
  api(`items/${id}/view`, {...(page && {page}), ...(opened && {opened})}).catch(() => {});
}
function showTools(){
  const v = V; if (!v?.ready || !$("#pvPage")) return;
  if (document.activeElement !== $("#pvPage")) $("#pvPage").value = v.page;
  $("#pvPrev").disabled = $("#pfPrev").disabled = v.page <= 1; $("#pvNext").disabled = $("#pfNext").disabled = v.page >= v.doc.numPages;
  $("#pfPrev").hidden = $("#pfNext").hidden = false; $("#pfPage").innerHTML = `<span class="num">Page ${v.page} of ${v.doc.numPages}</span> · <span class="num">${readTime(v.doc.numPages)}</span>`;
  $("#pvZoom").textContent = Math.round(v.viewer.currentScale * 100) + "%";
  $("#pvWidth").classList.toggle("on", v.viewer.currentScaleValue === "page-width"); $("#pvFit").classList.toggle("on", v.viewer.currentScaleValue === "page-fit");
  document.querySelectorAll("#pthumbs .on").forEach(b => b.classList.remove("on"));
  const t = $(`#pthumbs [data-n="${v.page}"]`); if (t){ t.classList.add("on"); if (!$("#pthumbs").hidden) t.scrollIntoView({block: "nearest"}); }
}
function goPage(n){ if (!V?.ready) return; V.viewer.currentPageNumber = Math.max(1, Math.min(V.doc.numPages, Math.round(n) || V.page)); $("#pvPage").value = V.page; }
function fit(how){ V.viewer.currentScaleValue = how; showTools(); }

// thumbnails: each one is drawn when you scroll to it
function toggleThumbs(){ thumbsOn = !thumbsOn; if (thumbsOn) drawThumbs(); else { $("#pthumbs").hidden = true; $("#pvThumbs").classList.remove("on"); } }
function drawThumbs(){
  const v = V, box = $("#pthumbs"); box.hidden = false; $("#pvThumbs").classList.add("on");
  if (!v.thumbs){
    box.innerHTML = Array.from({length: v.doc.numPages}, (_, k) => `<button data-n="${k+1}" aria-label="Page ${k+1}" onclick="goPage(${k+1})"><span class="pg"></span><span class="num">${k+1}</span></button>`).join("");
    v.thumbs = new IntersectionObserver(seen => seen.filter(s => s.isIntersecting).forEach(async s => {
      v.thumbs.unobserve(s.target);
      try {
        const page = await v.doc.getPage(+s.target.dataset.n), one = page.getViewport({scale: 1});
        const viewport = page.getViewport({scale: 92 * (devicePixelRatio || 1) / one.width});
        const canvas = Object.assign(document.createElement("canvas"), {width: Math.round(viewport.width), height: Math.round(viewport.height)});
        await page.render({canvas, viewport}).promise; s.target.querySelector(".pg").replaceWith(canvas);
      } catch(e){}               // closed meanwhile, or a damaged page
    }), {root: box, rootMargin: "300px"});
    box.querySelectorAll("button").forEach(b => v.thumbs.observe(b));
  }
  showTools();
}

// search inside the PDF
function openFind(){ if (!V?.ready) return; $("#pfind").hidden = false; $("#pvQuery").focus(); $("#pvQuery").select(); if ($("#pvQuery").value) sendFind(""); }
function closeFind(){ $("#pfind").hidden = true; V?.bus.dispatch("findbarclose", {source: window}); V?.box.focus(); }
// from Search: the page is in front, now mark the words in it (the box shows them until you type something else)
async function showAim(v){
  const aim = prevAim; prevAim = null;
  goPage(aim.page);
  const flat = s => s.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/\s+/g, " ");
  let text = "";
  try { text = flat((await (await v.doc.getPage(Math.min(aim.page, v.doc.numPages))).getTextContent()).items.map(x => x.str + (x.hasEOL ? " " : "")).join("")); } catch(e){}
  if (V !== v) return;
  if (!aim.words.some(w => text.includes(flat(w)))){       // else the search would jump to another page
    closeFind(); $("#pnote").hidden = false; $("#pnote").innerHTML = `<span>The words are on this page, but can't be marked in it.</span>`; return;
  }
  v.words = aim; $("#pfind").hidden = false; $("#pvQuery").value = aim.text; sendFind("");
  const page = v.box.querySelector(`.page[data-page-number="${aim.page}"]`);
  for (let k = 0; k < 20 && page && V === v; k++){         // it scrolls to the first match, maybe one in the footer: show the whole page if it fits
    await new Promise(r => setTimeout(r, 100));
    if (page.querySelector(".highlight.selected")){ if (page.offsetHeight <= v.box.clientHeight) v.viewer.scrollPageIntoView({pageNumber: aim.page}); break; }
  }
}
const findText = () => V?.words?.text === $("#pvQuery").value ? V.words.words : $("#pvQuery").value;
function sendFind(type, back = false){ V?.bus.dispatch("find", {source: window, type, query: findText(), caseSensitive: false, entireWord: false, highlightAll: true, findPrevious: back, matchDiacritics: false}); if (!$("#pvQuery").value) $("#pvHits").textContent = ""; }
function findNext(back){ sendFind("again", back); }
function showHits(c, state){
  if (!$("#pvQuery")?.value) return;
  $("#pvHits").textContent = c?.total ? `${c.current} of ${c.total}` : state === 1 ? "No matches" : state === 3 ? "Searching…" : $("#pvHits").textContent;
}

// ----------------------------------------------------------- keys (called by index.html; true = handled)
function viewerKey(e){
  if (!V?.ready && !W?.ready || tab !== "files") return false;
  if (noteTool && (V?.ui?.hasSelection || /^(Enter| |Delete|Backspace)$/.test(e.key)) && $("#pview").contains(e.target)
      && /^(Arrow|Enter| |Delete|Backspace)/.test(e.key)) return true;      // pdf.js moves or deletes the note
  const on = W?.ready && (!V?.ready || $("#pside").contains(document.activeElement)) ? W : V, box = on.box;       // two panes: the one you clicked last, or the only PDF
  const inside = isFull() || $("#pview").contains(document.activeElement);
  if (W) syncLead = on;
  switch (e.key){
    case "ArrowRight": case "PageDown": on.viewer.nextPage(); return true;
    case "ArrowLeft": case "PageUp": on.viewer.previousPage(); return true;
    case "+": case "=": on.viewer.increaseScale(); return true;
    case "-": on.viewer.decreaseScale(); return true;
  }
  if (!inside) return false;      // ↑ ↓ choose a file in the list, unless you're in the viewer
  switch (e.key){
    case "ArrowDown": box.scrollBy({top: 70}); return true;
    case "ArrowUp": box.scrollBy({top: -70}); return true;
    case "Home": on.viewer.currentPageNumber = 1; return true;
    case "End": on.viewer.currentPageNumber = on.doc.numPages; return true;
  }
  return false;
}
function viewerEscape(){         // one step back: search, then the writing tool, then full window, then the panel
  if (tab !== "files" || !prevId) return false;
  if (!$("#pfind").hidden) closeFind(); else if (noteTool) setTool(noteTool); else if (sideId) closeSide(); else if (isFull()) setFull(false); else closePreview();
  return true;
}
