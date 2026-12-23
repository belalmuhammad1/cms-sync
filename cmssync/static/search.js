// SPDX-License-Identifier: GPL-3.0-or-later
// Search: words inside all your PDFs (and Office files you previewed as PDF), read in the background by search.py.
// Loaded by index.html, which has the shared helpers ($, esc, icon, api, ITEMS, S...).
const SQ = {q: "", course: "", kind: "", everywhere: false};
let sqFound = null, sqStatus = null, sqRun = 0, sqTimer = 0, sqPoll = 0;

function renderSearch(){            // also after every check: what you typed and found stays
  if (!$("#sqBox")){
    $("#t-search").innerHTML = `<div class="card">
      <div class="sq"><input type="text" id="sqBox" placeholder="Search inside all your files…" aria-label="Search inside all your files" value="${esc(SQ.q)}">
        <select id="sqCourse" aria-label="Course" onchange="sqSet('course', this.value)"></select>
        <select id="sqKind" aria-label="Type" onchange="sqSet('kind', this.value)"><option value="">All types</option>${Object.entries(TYPE_FOLDERS).map(([k, l]) => `<option value="${k}">${l}</option>`).join("")}</select>
        <label id="sqAll"><input type="checkbox" onchange="sqSet('everywhere', this.checked)"> All semesters</label></div>
      <p class="hint" id="sqState" aria-live="polite" style="margin:10px 0 0"></p></div>
      <div id="sqList"></div>`;
    $("#sqKind").value = SQ.kind; $("#sqAll input").checked = SQ.everywhere;
    $("#sqBox").addEventListener("input", e => { SQ.q = e.target.value; clearTimeout(sqTimer); sqTimer = setTimeout(sqGo, 250); });
    $("#sqBox").addEventListener("keydown", e => { if (e.key === "Enter"){ clearTimeout(sqTimer); sqGo(); } });
    sqList(); if (SQ.q) sqGo();
  }
  $("#sqAll").hidden = S.semesters.length < 2;
  sqLook();
}
function sqSet(k, v){ SQ[k] = v; if (k === "everywhere"){ SQ.course = ""; sqLook(); } sqGo(); }

async function sqLook(){            // how far the reading is; again every few seconds while it's busy
  clearTimeout(sqPoll);
  const all = SQ.everywhere;
  let st; try { st = await api(`search/status?everywhere=${all}`); } catch(e){ return; }
  if (all !== SQ.everywhere || !$("#sqState")) return;
  const sum = k => st.reduce((n, x) => n + x[k], 0), before = sqStatus, busy = st.some(x => x.waiting && !x.gone);
  sqStatus = {scans: sum("notext"), done: sum("done"), waiting: sum("waiting")};
  const one = (n, a, b) => n === 1 ? a : b, scans = sum("notext"), slides = sum("office"), canConvert = S.office.PowerPoint || S.office.Word;
  const no = [[scans, one(scans, "scanned file (no text in it)", "scanned files (no text in them)")], [slides, one(slides, "PowerPoint or Word file", "PowerPoint or Word files") + (canConvert ? one(slides, " (preview it as PDF to include it)", " (preview one as PDF to include it)") : " (they need Microsoft Office; PDFs are searched without it)")], [sum("locked"), "locked with a password"], [sum("failed"), "damaged or too slow to read"]].filter(x => x[0]);
  const ready = plural(sqStatus.done, "file") + " can be searched";
  $("#sqState").innerHTML = (busy ? `<span class="spin">${icon("refresh-cw")}</span> Reading your files: ${plural(sqStatus.waiting, "file")} to go. ` : "") + ready + "."
    + (no.length ? ` Not included: ${no.map(([n, why]) => `<span class="num">${n}</span> ${why}`).join(", ")}.` : "");
  const names = {}; st.forEach(x => x.courses.forEach(c => names[c.key] ||= c.label + (x.id === S.semester.id ? "" : ` (${x.name})`)));
  const opts = `<option value="">All courses</option>` + Object.entries(names).map(([k, l]) => `<option value="${esc(k)}">${esc(l)}</option>`).join("");
  if ($("#sqCourse").dataset.h !== opts){ $("#sqCourse").innerHTML = opts; $("#sqCourse").dataset.h = opts; }
  $("#sqCourse").value = SQ.course;
  if (before && before.waiting && !sqStatus.waiting && SQ.q) sqGo();       // everything is read: look again
  if (busy && tab === "search") sqPoll = setTimeout(sqLook, 3000);
}
const sqUrl = more => "search?" + new URLSearchParams({...SQ, ...more});
async function sqGo(){
  const run = ++sqRun;
  if (!SQ.q.trim()){ sqFound = null; sqList(); return; }
  try { const r = await api(sqUrl({})); if (run === sqRun){ sqFound = r; sqList(); } }
  catch(e){ if (run === sqRun) $("#sqList").innerHTML = `<div class="card">${empty("search", "The search didn't work", esc(e.message))}</div>`; }
}
const sqMark = t => esc(t).replace(/\x02/g, "<mark>").replace(/\x03/g, "</mark>");      // \x02 \x03: search.py puts them around a match
const sqPages = (sem, f) => f.pages.map(p => `<button class="shit" onclick="openHit('${sem}','${f.cid}',${p.page})"><span class="num">Page ${p.page}</span><span>${sqMark(p.text)}</span></button>`).join("");
function sqList(){
  const box = $("#sqList"); if (!box) return;
  if (!sqFound){ box.innerHTML = `<div class="card">${empty("search", "Find a word in any lecture, sheet or solution", `A page must have all the words. Put words in “quotes” to find them next to each other.`)}</div>`; return; }
  if (!sqFound.semesters.length){
    const w = sqFound.words, narrow = SQ.course || SQ.kind, try_ = [];
    if (narrow) try_.push(`<button class="btn" onclick="SQ.course=SQ.kind='';$('#sqKind').value=$('#sqCourse').value='';sqGo()">Search all courses and types</button>`);
    if (!SQ.everywhere && S.semesters.length > 1) try_.push(`<button class="btn" onclick="$('#sqAll input').checked=true;sqSet('everywhere',true)">Search all semesters</button>`);
    box.innerHTML = `<div class="card">${empty("search", "No matches", !w.length ? "Type a word or a number." : `No page has ${w.map(x => `“${esc(x)}”`).join(" and ")}${narrow ? " with these filters" : ""}.`
      + (w.length > 1 ? " Try fewer words." : " Try another word, or only the start of it.") + (sqStatus?.scans ? " Scanned pages can't be searched." : "") + (try_.length ? `<br><br>${try_.join(" ")}` : ""))}</div>`; return; }
  box.innerHTML = sqFound.semesters.map(s => `<div class="card"><h2>${SQ.everywhere ? esc(s.name) + ": " : ""}${plural(s.files.length + s.more, "file")}</h2>
    ${s.files.map(f => `<div class="sfile"><div>${icon(fileIcon(f.ext))}<b title="${esc(f.name)}">${esc(f.title)}</b>
        ${s.id === S.semester.id ? courseTag(f.course_key) : `<span class="ctag">${esc(f.course)}</span>`}<span class="muted">${TYPE_FOLDERS[f.kind] || ""}</span></div>
      <div style="display:block" data-pages="${s.id}|${f.cid}">${sqPages(s.id, f)}${f.hits > f.pages.length ? `<button class="link" style="margin-left:8px" onclick="sqMore('${s.id}','${f.cid}')">${f.hits - f.pages.length} more page${f.hits - f.pages.length > 1 ? "s" : ""}</button>` : ""}</div></div>`).join("")}
    ${s.more ? `<p class="hint">${plural(s.more, "more file")} with these words. Add a word or choose a course to see fewer.</p>` : ""}</div>`).join("");
}
async function sqMore(sem, cid){
  const run = sqRun, r = await act(() => api(sqUrl({one: cid, sem}))), f = r.semesters[0]?.files[0];
  if (f && run === sqRun) document.querySelector(`[data-pages="${sem}|${cid}"]`).innerHTML = sqPages(sem, f);
}

// ----------------------------------------------------------- open a result at its page
function openHit(sem, id, page){
  const aim = {id, page, words: sqWords(), text: SQ.q.trim()};
  if (sem !== S.semester.id){ sessionStorage.hit = JSON.stringify({aim, search: SQ}); viewSemester(sem); return; }
  aimAt(aim);
}
// single letters would mark half the page; they only count when there's nothing longer
function sqWords(){ const w = sqFound.words, long = w.filter(x => x.length > 1); return long.length ? long : w; }
function aimAt(aim){
  if (!ITEMS.some(i => i.content_id === aim.id)) return toast("That file isn't in the list any more.");
  prevAim = aim;
  const open = V?.ready && V.id === aim.id && !V.old;
  if (!open){ prevOld = null; prevKey = ""; }
  showFile(aim.id);
  if (open && V?.ready && V.id === aim.id) showAim(V);          // the same file is open already: just go there
}
function hitAfterReload(){           // the result was in another semester: the page loaded again to show it
  const hit = sessionStorage.hit; delete sessionStorage.hit;
  if (hit){ const h = JSON.parse(hit); Object.assign(SQ, h.search); aimAt(h.aim); }      // Search still shows what you looked for
}
