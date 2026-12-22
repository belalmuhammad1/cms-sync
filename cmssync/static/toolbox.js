// SPDX-License-Identifier: GPL-3.0-or-later
// The AI toolbox page: course material for an AI, as a zip, PDF parts, text or a flat folder (toolbox.py; choosing the
// files: picker.js). T is your choice for one course, with {ai, tools, own: your own limits, per,
// notes, size, exists, result, step, ownAi + ownTools: chosen for this course, not the usual}
let T = null, toolAsk = 0, toolTimer = 0, toolSave = 0;
const TOOL_KINDS = [["lecture","Lectures"],["sheet","Sheets"],["solution","Solutions"],["tutorial","Tutorials"],["exam","Past exams"],["formula","Formula sheet"],["assignment","Assignments"],["lab","Labs"],["project","Project"],["other","Other"]];
const toolKind = f => f.solution ? "solution" : f.formula ? "formula" : f.kind;
const TOOLS4 = [
  ["zip", "Course zip", "One zip with all the files, sorted into folders and labelled. For keeping, sharing, or an AI that takes zips, like Claude."],
  ["pdf", "PDF parts", "A few PDFs that stay under the AI's limits, pictures and diagrams included. Easier than many single files."],
  ["text", "Text version", "The words of all files as plain text, in one or a few small files. An AI can read much more of it on a free plan, but it doesn't see pictures or diagrams. <b>Scanned or handwritten PDFs have no words in it:</b> for those, use the PDF parts or give the AI the file itself."],
  ["folder", "Upload folder", "Copies of the original files in one folder. Open it in the AI's upload window and press Ctrl+A to pick them all."]];
const toolName = k => TOOLS4.find(t => t[0] === k)[1];
// the AI you chose: {name, pages, mb, chars, files, use: recommended tools, why, zip: what's wrong with zips there}
const aiOf = p => p.ai === "custom" ? {name: "My own limits", ...p.own, use: [], why: "", zip: ""} : S.exports.ais[p.ai];
const LIMITS = [["pages", "pages per PDF", 5, 5000, 80], ["mb", "MB per PDF", 1, 500, 80], ["chars", "characters per text file", 5000, 10000000, 120], ["files", "files at most", 1, 300, 70]];
const LIMIT_NOTE = "Limits are estimates based on each AI's published limits and can change. If the AI misses parts of your files, pick fewer weeks or a smaller preset, or set your own limits.";
const fmtNum = n => n.toLocaleString("en-US");
const roundChars = n => fmtNum(n < 10000 ? Math.round(n / 100) * 100 : Math.round(n / 1000) * 1000);

async function openToolbox(key, only){      // only: just fill the page, if you're still on it
  const keys = Object.keys(S.courses);
  if (!keys.length){ T = null; if (tab === "toolbox") renderToolbox(); return; }
  key = keys.includes(key) ? key : T && keys.includes(T.key) ? T.key : keys[0];
  if (making && T?.step){ if (tab !== "toolbox") showTab("toolbox"); return; }
  if (V?.ready){ finishNote(V); await saveNotes(V); }
  const got = await act(() => api("bundle/" + key));
  T = toolChoice(key, got, got.last);
  if (only && tab !== "toolbox") return;
  if (tab !== "toolbox"){ T.fresh = true; showTab("toolbox"); window.scrollTo(0, 0); } else drawToolbox();
}
function toolChoice(key, got, last){          // what you chose last time for this course, or the usual
  const p = newPick(key, got, {set: "toolSet", open: "openToolbox", names: TOOL_KINDS, kindOf: toolKind, kinds: new Set(["lecture","sheet","solution","tutorial","exam","formula","assignment"]),
    ai: S.exports.ai, tools: new Set(), own: {...S.exports.custom}, per: 1, notes: false, size: null, exists: "", result: null, step: null, remembered: !!Object.keys(last).length});
  p.usable = f => !f.why || f.copy && (p.tools.has("zip") || p.tools.has("folder")) || f.text && p.tools.has("text");
  if (last.ai === "custom" || S.exports.ais[last.ai]){ p.ai = last.ai; p.ownAi = true; }
  p.tools = new Set(aiOf(p).use.slice(0, 1)); if (!p.tools.size) p.tools.add("pdf");
  if (!p.remembered){ const soon = nextExam(key)?.id; if (soon) pickExam(p, soon); return p; }
  for (const k of ["per", "notes", "none"]) if (last[k] !== undefined) p[k] = last[k];
  for (const k of ["pages", "mb", "chars", "files"]) if (last[k] !== undefined) p.own[k] = last[k];
  if (last.kinds) p.kinds = new Set(last.kinds);
  if (last.tools){ p.tools = new Set(last.tools); p.ownTools = true; }
  if (last.exam && p.exams.some(e => e.id === last.exam)) pickExam(p, last.exam);
  else if (p.nums.length){                    // null: up to the newest week, also when there are more now
    p.from = p.nums.find(n => n >= (last.from ?? 0)) ?? p.nums[0]; p.to = p.nums.findLast(n => n <= (last.to ?? Infinity)) ?? p.nums.at(-1);
    if (p.from > p.to) p.to = p.nums.at(-1);
  }
  return p;
}
function toolSet(change){
  change(T); T.exists = ""; T.result = null; T.remembered = true;
  clearTimeout(toolSave); const p = T; toolSave = setTimeout(() => { toolSave = 0; saveChoices(p); }, 400);
  pickRedraw($("#t-toolbox"), drawToolbox);
}
function saveChoices(p){
  if (p.ai === "custom") S.exports.custom = {...p.own};
  const end = p.to === p.nums.at(-1) ? null : p.to, from = p.from === p.nums[0] ? null : p.from;
  return api("toolbox/choices", {course: p.key, choices: {exam: p.exam || null, from, to: end, none: p.none, kinds: [...p.kinds], per: p.per, notes: p.notes,
    ...(p.ownTools && {tools: [...p.tools]}), ...(p.ownAi && {ai: p.ai}), ...(p.ai === "custom" && p.own)}}).catch(() => {});
}
function pickAi(k){                // for this course, and for every course where you didn't choose one
  S.exports.ai = k; api("settings", {ai: k}).catch(() => {});
  toolSet(p => { p.ai = k; p.ownAi = true; const use = aiOf(p).use; if (!p.ownTools && use.length) p.tools = new Set(use.slice(0, 1)); });
}
function pickTool(k){ toolSet(p => { toggle(p.tools, k); p.ownTools = true; }); }
function useTool(from, to){ toolSet(p => { if (from) p.tools.delete(from); p.tools.add(to); p.ownTools = true; }); }
async function resetToolbox(){ clearTimeout(toolSave); toolSave = 0; await act(() => api("toolbox/choices", {course: T.key, reset: true}), "Back to the usual choices"); await openToolbox(T.key); }

function renderToolbox(){          // also after every check: what you chose stays
  if (!Object.keys(S.courses).length){ $("#t-toolbox").innerHTML = `<div class="card">${empty("sparkles", "No courses yet", "Your courses appear here after you log in.")}</div>`; return; }
  if (!T || !S.courses[T.key]){ $("#t-toolbox").innerHTML = ""; openToolbox(fCourse, true); return; }
  if (!T.step) refreshToolbox();
}
async function refreshToolbox(){  // files, exams or notes may be new since you were here; what you chose stays
  const p = T, fresh = p.fresh, sig = () => JSON.stringify([S.exports, S.courses[p.key]]); p.fresh = false;
  if (!$("#t-toolbox .card") || p.sig !== sig()){ drawToolbox($("#t-toolbox .pickone")?.open); p.sig = sig(); }
  if (fresh) return;
  if (toolSave){ clearTimeout(toolSave); toolSave = 0; await saveChoices(p); }
  let got; try { got = await api("bundle/" + p.key); } catch(e){ return; }
  if (T !== p || p.step || toolSave || JSON.stringify([got.files, got.exams]) === JSON.stringify([p.files, p.exams])) return;
  T = Object.assign(toolChoice(p.key, got, got.last), {off: p.off, result: p.result, sig: p.sig});
  if (tab === "toolbox") pickRedraw($("#t-toolbox"), drawToolbox);
}
const useNames = x => x.use.map(k => `<b>${toolName(k)}</b>`).join(" or ");
const introHtml = () => `<p>Give an AI like Gemini, Claude, ChatGPT or NotebookLM your course material, so you can ask it questions, get summaries or practise for an exam. Choose your AI below, and everything gets the right size for it.</p>
  <ul>${Object.values(S.exports.ais).map(x => `<li>${esc(x.name)}: ${useNames(x)}. ${esc(x.why)}</li>`).join("")}</ul>
  <p>Gemini and NotebookLM don't accept zip files, and ChatGPT often can't open them. There the PDF parts, the text version or the upload folder are easier.</p>
  <p>The text version has only the words: much smaller, but no pictures or diagrams. An AI can't read scanned or handwritten PDFs from it, because they are pictures of pages. For those, use the PDF parts or give it the file itself.</p>
  <p>${LIMIT_NOTE}</p>
  <p style="margin-bottom:0">Your files are only copied or merged on your PC. CMS Sync uploads nothing; you do that yourself.</p><button class="link" onclick="openHelpAt('toolbox')">More in Help</button>`;
async function toolIntro(on){ S.exports.intro = on; drawToolbox($("#t-toolbox .pickone")?.open); await api("settings", {toolbox_intro: on}).catch(() => {}); }

function drawToolbox(open = false){
  if (!T) return;
  const p = T, ai = aiOf(p), about = p.ai === "custom" ? "" : "~", noted = pickedShown(p).filter(f => f.marked && !f.why).length, busy = !!p.step;
  $("#t-toolbox").innerHTML = `
  ${S.exports.intro ? `<div class="card" id="tbxIntro"><div class="cardhead"><h2>What is the AI toolbox?</h2><button class="link icbtn" title="Close this explanation" aria-label="Close this explanation" onclick="toolIntro(false)">${icon("x")}</button></div>${introHtml()}</div>` : ""}
  <div class="card" id="tbxAi" ${busy ? "inert" : ""}><div class="cardhead"><h2><label for="aiSel">Which AI will you use?</label></h2>${S.exports.intro ? "" : `<button class="helpq" title="What is the AI toolbox?" aria-label="What is the AI toolbox?" onclick="toolIntro(true)">?</button>`}</div>
    <select id="aiSel" data-k="ai" onchange="pickAi(this.value)">${Object.entries(S.exports.ais).map(([k, x]) => `<option value="${k}" ${k === p.ai ? "selected" : ""}>${esc(x.name)}</option>`).join("")}<option value="custom" ${p.ai === "custom" ? "selected" : ""}>My own limits</option></select>
    <p class="hint limitnote" style="margin:8px 0 0">${LIMIT_NOTE}</p>
    ${p.ai === "custom" ? `<div class="row">${LIMITS.map(([k, l, a, b, w]) => `<label><input type="number" data-k="${k}" min="${a}" max="${b}" value="${p.own[k]}" style="width:${w}px" onchange="toolSet(p=>p.own.${k}=${k === "mb" ? "+this.value" : "Math.round(+this.value)"})"> ${l}</label>`).join("")}</div>`
      : `<p style="margin:10px 0 0">Best: ${useNames(ai)}. ${esc(ai.why)}</p>`}
    <p class="muted" style="margin:6px 0 0">PDF parts: up to ${about}<span class="num">${ai.pages}</span> pages and ${about}<span class="num">${ai.mb}</span> MB each · Text: up to ${about}<span class="num">${fmtNum(ai.chars)}</span> characters each · At most ${about}${plural(ai.files, "file")}${p.ai === "custom" ? "" : ` · <button class="link" onclick="showTab('settings');flash($('#limitsCard'))">Change these numbers</button>`}</p></div>
  <div class="card" ${busy ? "inert" : ""}><div class="cardhead"><h2>1. Choose the material</h2><span class="grow"></span>${p.remembered ? `<span class="muted">Your last choices for this course.</span> <button class="link" onclick="resetToolbox()">Reset</button>` : ""}</div>
    ${pickerHtml(p, open)}
    ${p.files.length ? `<label class="row"><input type="checkbox" data-k="notes" ${p.notes ? "checked" : ""} ${noted || p.notes ? "" : "disabled"} onchange="toolSet(p=>p.notes=this.checked)"> Include my highlights and notes <span class="muted">${noted ? `(in <span class="num">${noted}</span> file${noted === 1 ? "" : "s"})` : "(none in these files)"}</span></label>` : ""}</div>
  ${p.files.length ? `<div class="card" ${busy ? "inert" : ""}><h2>2. Choose what to make</h2><p class="hint">One or several. Formula sheets and past exams come first in each. <span id="tbxAll"></span></p>
    <div class="tools4">${TOOLS4.map(([k, name, hint]) => `<label class="tool ${p.tools.has(k) ? "on" : ""}"><input type="checkbox" data-k="tool-${k}" ${p.tools.has(k) ? "checked" : ""} onchange="pickTool('${k}')"><span><b>${name}${ai.use.includes(k) ? ` <span class="badge b-best">Recommended</span>` : ""}</b><span class="muted">${hint}</span><span class="made" id="tbx-${k}"></span></span></label>`).join("")}</div>
    ${p.tools.has("pdf") ? `<div class="row"><label>Slides on each PDF page <select data-k="per" onchange="toolSet(p=>p.per=+this.value)">${[1, 2, 4, 6].map(n => `<option ${n === p.per ? "selected" : ""}>${n}</option>`).join("")}</select></label></div>` : ""}
    <div id="tbxMore">${p.size?.more || ""}</div></div>
  <div class="card" id="tbxMake"></div>` : ""}`;
  if (!p.files.length) return;
  drawMake(); showToolSizes();
  clearTimeout(toolTimer); if (!busy) toolTimer = setTimeout(countToolbox, 120);
}
const toolWhat = p => pickWhen(p);
const toolBody = p => ({course: p.key, ids: pickFiles(p).map(f => f.id), tools: [...p.tools], ai: p.ai, ...(p.ai === "custom" && p.own), per: p.per, what: toolWhat(p)});
function drawMake(){
  const p = T, box = $("#tbxMake"); if (!box) return;
  if (p.step){
    if (!$("#tbxStep")) box.innerHTML = `<h2>Making it…</h2><p id="tbxStep" role="status"></p><div class="bar" style="width:100%"><div id="tbxBar"></div></div><div style="margin-top:12px"><button class="btn" onclick="stopMaking(this)">Cancel</button></div>`;
    $("#tbxStep").textContent = p.step[0]; $("#tbxBar").style.width = Math.round(100 * p.step[1]) + "%"; return;
  }
  const j = p.result, ok = p.tools.size && pickFiles(p).some(p.usable) && !p.size?.stop;
  box.innerHTML = `<h2>3. ${j && !j.error ? "Give it to the AI" : "Make it"}</h2>
    ${j ? toolResult(j) : `<p class="muted path">Saved in ${pathHtml(S.exports.folder)}\\<wbr>${esc(courseLabel(p.key))} - ${esc(toolWhat(p))}</p>`}
    ${p.exists ? `<p class="hint"><b>${esc(p.exists)}</b> is already there, from an earlier time. Its files go to the Recycle Bin and the new ones take their place.</p>` : ""}
    <div class="btns"><button class="btn ${j && !j.error ? "" : "primary"}" id="tbxGo" ${ok ? "" : "disabled"} onclick="makeTools()">${p.exists ? "Replace it" : j ? "Make it again" : "Make"}</button>${p.exists ? `<button class="btn" onclick="T.exists='';drawMake()">Cancel</button>` : ""}</div>`;
}
async function countToolbox(){
  const p = T, run = ++toolAsk; let r;
  if (!p.tools.size){ p.size = {tools: {}, more: "", stop: true}; return showToolSizes(); }
  try { r = await api("toolbox", {...toolBody(p), ask: "size"}); } catch(e){ r = {error: e.message}; }
  if (run !== toolAsk || p !== T || p.step) return;
  const ai = aiOf(p), c = r.copy, d = r.pdf, x = r.text, f = r.folder, t = {}, num = n => `<span class="num">${fmtNum(n)}</span>`;
  const left = [...(d?.left || []), ...(x?.left || []), ...(c?.left || [])].filter((x, n, all) => all.findIndex(y => y.title === x.title && y.why === x.why) === n);
  if (c) t.zip = `${plural(c.files, "file")}, ~${num(r.all.pages)} pages, ~<span class="num">${fmtSize(c.size)}</span>`;
  if (f) t.folder = `~${plural(f.files, "file")} with the index${f.merged ? ` (${num(f.merged)} small ones merged into ${plural(f.into, "PDF")})` : ""}, ~${num(r.all.pages)} pages, ~<span class="num">${fmtSize(c.size)}</span>`;
  if (d) t.pdf = `${plural(d.files, "file")} in ~${plural(d.parts, "part")}, ~${num(d.pages)} pages, ~<span class="num">${fmtSize(d.size)}</span>`;
  if (x) t.text = `${plural(x.files, "file")} in ${x.parts === 1 ? "~1 text file" : "~" + plural(x.parts, "part")}, ~${num(x.pages)} pages, ~<span class="num">${roundChars(x.chars)}</span> characters`;
  const b = (label, js) => `<button class="btn small" onclick="toolSet(p=>{${js}})">${label}</button>`, instead = (from, to) => `<button class="btn small" onclick="useTool('${from}','${to}')">${toolName(to)} instead</button>`;
  const most = p.ai === "custom" ? `your limit is ${ai.files}` : `${esc(ai.name)} takes at most ~${ai.files}`, best = ai.use[0];
  const over = (k, o, size) => !o?.over ? "" : `<div class="bigwarn"><b>${toolName(k)}: that would be ~${plural(o.parts, "file")}, and ${most}.</b> Choose less:<div class="opts">
      ${o.weeks ? b(o.weeks.from === o.weeks.to ? `Only week ${o.weeks.from}` : `Only weeks ${o.weeks.from}-${o.weeks.to}`, `p.exam='';p.from=${o.weeks.from};p.to=${o.weeks.to}`) : ""}
      ${o.kinds.length > 1 ? b(`Without ${kindName(p, o.kinds[0].kind).toLowerCase()} (<span class="num">${size(o.kinds[0].n)}</span>)`, `p.kinds.delete('${o.kinds[0].kind}')`) : ""}
      ${k === "pdf" && !p.tools.has("text") ? instead("pdf", "text") : ""}</div></div>`;
  const more = r.error ? `<div class="err">${esc(r.error)}</div>` : `${p.tools.has("zip") && ai.zip ? `<div class="bigwarn" id="zipNote">${esc(ai.zip)}.${p.tools.has(best) ? ` Give it the ${toolName(best)} you're making too.` : `<div class="opts">${instead("zip", best)}</div>`}</div>` : ""}
    ${d?.unknown ? `<div class="muted">${plural(d.unknown, "Office file")} can't say how long ${d.unknown === 1 ? "it is" : "they are"} yet: counted as 20 pages${d.unknown === 1 ? "" : " each"}.</div>` : ""}${d || x ? officeHtml(pickFiles(p)) : ""}
    ${over("pdf", d, n => "~" + n + " p")}${over("text", x, n => "~" + roundChars(n) + " characters")}
    ${f?.over ? `<div class="bigwarn">The upload folder would have ~${plural(f.files, "file")} with its index, and ${most}.${p.tools.has("text") || p.tools.has("pdf") ? "" : `<div class="opts">${instead("folder", best && best !== "folder" ? best : "pdf")}</div>`}</div>` : ""}
    ${left.length ? `<details><summary><span class="num">${left.length}</span> left out</summary>${whyList(left)}</details>` : ""}`;
  p.size = {tools: t, more, all: r.error ? "" : `Chosen: ${plural(r.all.files, "file")}, ~${num(r.all.pages)} pages, ~<span class="num">${roundChars(r.all.chars)}</span> characters.`,
    stop: !!r.error || !(c?.files || d?.files && !d.over || x?.files && !x.over)};
  showToolSizes(); drawMake();
}
function showToolSizes(){
  for (const [k] of TOOLS4){ const el = $("#tbx-" + k); if (el) el.innerHTML = T.tools.has(k) ? T.size?.tools[k] || "" : ""; }
  if ($("#tbxMore")) $("#tbxMore").innerHTML = T.size?.more || "";
  if ($("#tbxAll")) $("#tbxAll").innerHTML = T.size?.all || "";
}

// ----------------------------------------------------------- making it
async function makeTools(){
  if (making) return toast("⚠ Something is already being made. Try again when it's done.");
  const p = T, body = {...toolBody(p), overwrite: !!p.exists};
  $("#tbxGo").disabled = true;
  try {
    const there = await api("toolbox", {...body, ask: "name"});
    if (there.exists){ p.exists = there.exists; return drawMake(); }
  } catch(e){ drawMake(); return toast("⚠ " + e.message); }
  making = {}; p.exists = ""; p.result = null; let j;
  const step = (text, part) => { const first = !p.step; p.step = [text, part]; if (tab === "toolbox") first ? drawToolbox() : drawMake(); };
  try { j = await makeIt("toolbox", body, pickFiles(p), p.notes, step); } catch(e){ j = {error: e.message}; }
  making = null; p.step = null;
  if (j.exists) p.exists = j.exists; else if (j.cancelled) toast("Cancelled. Nothing was made."); else p.result = j;
  if (j.path){ if (tab !== "toolbox") toast(`“${j.name}” is ready`); api("open", {path: j.path}).catch(() => {}); }
  else if (j.error && tab !== "toolbox") toast("⚠ " + j.error);
  if (T === p) drawToolbox();
  if (tab === "toolbox") $("#tbxMake")?.scrollIntoView({block: "nearest"});
}
function toolResult(j){
  if (j.error) return `<div class="err">${esc(j.error)}</div>`;
  const has = k => j.made.some(n => n.startsWith(k)), zip = j.made.find(n => n.endsWith(".zip") && !/[\\/]/.test(n));
  const got = [zip && "the zip", has("PDF parts") && `${j.parts} PDF part${j.parts === 1 ? "" : "s"}`, has("Text version") && `${j.text_parts === 1 ? "one text file" : j.text_parts + " text parts"} (${roundChars(j.text_chars)} characters)`, has("Upload folder") && `the upload folder (${j.upload} files${j.merged[0] ? `, ${j.merged[0]} small ones merged into ${plural(j.merged[1], "PDF")}` : ""})`].filter(Boolean);
  return `<p>Ready: ${got.join(", ")}.${j.pages_left_out ? ` <span class="muted">${plural(j.pages_left_out, "empty page")} left out.</span>` : ""}</p><p class="muted path">${pathHtml(j.path)}</p>
    ${j.warnings.map(w => `<div class="err">${esc(w)}</div>`).join("")}
    ${j.notext.length ? `<details open><summary><span class="num">${j.notext.length}</span> with only pictures: the text version has no words from ${j.notext.length === 1 ? "it" : "them"}, so give the AI the PDF or the file itself</summary><ul class="plain">${j.notext.map(t => `<li>${esc(t)}</li>`).join("")}</ul></details>` : ""}
    ${plainHtml(j)}${j.skipped.length ? `<details open><summary><span class="num">${j.skipped.length}</span> couldn't be included</summary>${whyList(j.skipped)}</details>` : ""}
    <div class="btns" style="margin:10px 0"><button class="btn primary" onclick="act(()=>api('open',{path:T.result.path}))">Open folder</button>
      <span class="menuwrap"><button class="btn" id="promptBtn" aria-haspopup="true" aria-expanded="false" onclick="promptMenu()">${icon("copy")} Copy AI prompt ${icon("chevron-down")}</button><span id="promptMenu" hidden></span></span></div>`;
}

// ----------------------------------------------------------- prompts to paste with the files
function promptMenu(on = $("#promptMenu").hidden){
  const m = $("#promptMenu"); if (!m) return;
  m.hidden = !on; $("#promptBtn").setAttribute("aria-expanded", on);
  m.innerHTML = `${S.exports.prompts.map((t, n) => `<button onclick="copyPrompt(${n})">${esc(t)}</button>`).join("")}<button class="edit" onclick="showTab('settings');flash($('#promptCard'))">${icon("pencil")} Edit these, or add your own</button>`;
  if (on) m.scrollIntoView({block: "nearest"});
}
document.addEventListener("click", e => { if (!e.target.closest(".menuwrap") && $("#promptMenu") && !$("#promptMenu").hidden) promptMenu(false); });
document.addEventListener("keydown", e => { if (e.key === "Escape" && $("#promptMenu") && !$("#promptMenu").hidden){ e.stopPropagation(); promptMenu(false); $("#promptBtn").focus(); } }, true);
function fullPrompt(j, text){
  const refs = [j.refs?.formula && "the formula sheet", j.refs?.exams && "the past exams"].filter(Boolean);
  return `I've attached the material of my course ${j.course} (${j.what}). The files come with an index that says the type and week of each one.${refs.length ? ` Use ${refs.join(" and ")} as the reference.` : ""}\n\n${text}`;
}
async function copyPrompt(n){
  const text = fullPrompt(T.result, S.exports.prompts[n]);
  try { await navigator.clipboard.writeText(text); }
  catch(e){                        // no permission: the old way
    const t = Object.assign(document.createElement("textarea"), {value: text}); document.body.append(t); t.select(); const ok = document.execCommand("copy"); t.remove();
    if (!ok) return toast("⚠ Couldn't copy it");
  }
  promptMenu(false); toast("Copied. Paste it next to your files");
}

// ----------------------------------------------------------- Settings
function exportsCard(){
  return `<div class="card" id="exportsCard"><h2>AI toolbox exports</h2><p class="hint">Zips, PDF parts, text and upload folders are saved here, outside your course folders.</p>
    <p class="path"><b>${pathHtml(S.exports.folder)}</b></p>
    <div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn" onclick="exportsFolder()">Change folder…</button>${S.exports.chosen ? `<button class="btn" onclick="saveSetting({exports_folder:''}, 'Back to Documents')">Use Documents</button>` : ""}
    <button class="btn" onclick="act(()=>api('open',{special:'exports'}))">Open</button><button class="btn" onclick="clearExports()">Clear old exports…</button></div></div>
  <div class="card" id="limitsCard"><h2>What each AI takes</h2><p class="hint">The AI toolbox makes its files this size. The numbers are a bit under the published limits, so there's room for your question and the answer.</p>
    <p class="hint limitnote">Estimates, not official limits. Edit them if an AI changes its limits.</p>
    <table class="limits"><thead><tr><th>AI</th><th>Pages per PDF</th><th>MB per PDF</th><th>Characters per text file</th><th>Most files</th></tr></thead><tbody>${Object.entries(S.exports.ais).map(([k, x]) => `<tr data-ai="${k}"><td>${esc(x.name)}</td>${LIMITS.map(([n, l, a, b]) => `<td><input type="number" data-n="${n}" min="${a}" max="${b}" value="${x[n]}" aria-label="${esc(x.name)}: ${l}"></td>`).join("")}</tr>`).join("")}</tbody></table>
    <div class="btns" style="margin-top:10px"><button class="btn primary" onclick="saveLimits()">Save</button><button class="btn" onclick="saveSetting({ai_limits:null}, 'Back to the defaults')">Reset to defaults</button></div></div>
  <div class="card" id="promptCard"><h2>AI prompts</h2><p class="hint">The list behind “Copy AI prompt” in the AI toolbox. Saved on this PC. The app adds a line in front about the course, the index and the reference material.</p>
    <div id="promptList">${S.exports.prompts.map(promptRow).join("")}</div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px"><button class="btn" onclick="$('#promptList').insertAdjacentHTML('beforeend',promptRow(''));$('#promptList').lastElementChild.firstElementChild.focus()">Add a prompt</button>
    <button class="btn primary" onclick="saveSetting({ai_prompts:[...document.querySelectorAll('#promptList textarea')].map(t=>t.value)}, 'Saved')">Save</button>
    ${S.exports.own_prompts ? `<button class="link" onclick="saveSetting({ai_prompts:null}, 'Back to the original prompts')">Back to the original ones</button>` : ""}</div></div>`;
}
function saveLimits(){
  const all = {}; document.querySelectorAll("#limitsCard tr[data-ai]").forEach(tr => { all[tr.dataset.ai] = {}; tr.querySelectorAll("input").forEach(i => all[tr.dataset.ai][i.dataset.n] = +i.value); });
  return saveSetting({ai_limits: all}, "Saved");
}
const promptRow = t => `<div class="promptrow"><textarea rows="2" maxlength="2000" aria-label="Prompt">${esc(t)}</textarea><button class="link icbtn" title="Remove" aria-label="Remove this prompt" onclick="this.parentElement.remove()">${icon("trash-2")}</button></div>`;
async function exportsFolder(){
  const r = await act(() => api("browse-folder", {what: "any"}));
  if (r.path) await saveSetting({exports_folder: r.path}, "Saved"); else if (r.error) toast(r.error);
}
async function clearExports(){
  const o = await act(() => api("toolbox/old"));
  if (!o.exports) return toast("There are no old exports");
  ask("Clear old exports?", `<p>${plural(o.exports, "export")} the AI toolbox made (<b class="num">${fmtSize(o.size)}</b>) go${o.exports === 1 ? "es" : ""} to the Recycle Bin. Your course files, and anything you put in those folders yourself, stay.</p>`,
    async () => { const r = await api("toolbox/clear", {}); toast(r.left ? `⚠ ${r.left} couldn't be cleared completely: a file is open in another program` : "Moved to the Recycle Bin"); }, "Clear them");
}
