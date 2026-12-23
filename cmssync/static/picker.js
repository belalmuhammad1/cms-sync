// SPDX-License-Identifier: GPL-3.0-or-later
// Choosing files of one course: an exam or a range of weeks, types, and single files. Used by the Export page
// (toolbox.js). A choice p: {key, files, weeks, exams, nums: the weeks there are, from, to,
// none: also files without a week, kinds, off: files you unticked, exam, names: the types offered, kindOf, usable, set: the
// name of the function that changes it and redraws, open: the one that opens another course}
const plainKind = f => f.solution ? "solution" : f.kind;
const PICK_KINDS = [["lecture","Lectures"],["tutorial","Tutorials"],["sheet","Sheets"],["assignment","Assignments"],["exam","Quizzes and exams"],["lab","Labs"],["project","Project"],["other","Other"],["solution","Solutions"]];

function newPick(key, got, more){
  const nums = got.weeks.map(w => w.n).filter(n => n > 0);
  return {key, ...got, nums, from: nums[0], to: nums.at(-1), none: true, off: new Set(), exam: "", names: PICK_KINDS, kindOf: plainKind, usable: f => !f.why, ...more};
}
function pickExam(p, id){        // the weeks up to that exam
  const e = p.exams.find(x => x.id === +id);
  p.exam = e ? e.id : "";
  if (e && p.nums.length){ p.from = p.nums[0]; p.to = e.upto ?? p.nums.at(-1); }
}
function pickWeek(p, end, n){
  p[end] = n; if (p.from > p.to) p[end === "from" ? "to" : "from"] = n;
  p.exam = "";
}
const pickInWeeks = p => p.files.filter(f => f.n > 0 ? f.n >= p.from && f.n <= p.to : p.none || !p.nums.length);
const pickedShown = p => pickInWeeks(p).filter(f => p.kinds.has(p.kindOf(f)));
const pickFiles = p => pickedShown(p).filter(f => !p.off.has(f.id));
const pickWhen = p => p.exams.find(e => e.id === p.exam)?.title
  ?? (!p.nums.length || p.from === p.nums[0] && p.to === p.nums.at(-1) ? "All weeks" : p.from === p.to ? "Week " + p.from : `Weeks ${p.from}-${p.to}`);
const toggle = (set, k) => set.has(k) ? set.delete(k) : set.add(k);
const kindName = (p, k) => p.names.find(x => x[0] === k)?.[1] || k;
const whyList = list => `<ul class="plain">${list.map(f => `<li>${esc(f.title)} <span class="muted">· ${esc(f.why)}</span></li>`).join("")}</ul>`;

function pickerHtml(p, open){
  const shown = pickedShown(p), weeks = pickInWeeks(p), set = js => `${p.set}(p=>{${js}})`;
  const week = (end, label) => `<label>${label} <select data-k="${end}" aria-label="${end} week" onchange="${set(`pickWeek(p,'${end}',+this.value)`)}">${p.nums.map(n => `<option ${n === p[end] ? "selected" : ""}>${n}</option>`).join("")}</select></label>`;
  let at = null;
  const how = p.exam ? "e" + p.exam : p.nums.length && (p.weeksOpen || p.from !== p.nums[0] || p.to !== p.nums.at(-1)) ? "weeks" : "all";
  const scope = (k, name, small, js) => `<button class="pickbtn ${how === k ? "on" : ""}" data-k="scope-${k}" aria-pressed="${how === k}" onclick="${set(js)}">${name}${small ? `<small>${small}</small>` : ""}</button>`;
  return `<label>Course <select data-k="course" onchange="${p.open}(this.value)">${Object.keys(S.courses).map(k => `<option value="${k}" ${k === p.key ? "selected" : ""}>${esc(courseLabel(k))}</option>`).join("")}</select></label>
    ${p.files.length ? `${p.nums.length ? `<div class="scope" role="group" aria-label="Which weeks">${p.exams.map(e => scope("e" + e.id, esc(e.title), `${e.upto && e.upto !== p.nums[0] ? `Weeks ${p.nums[0]}-${e.upto}` : `Week ${p.nums[0]}`} · ${dueDay(e.due).toLocaleDateString([], {day: "numeric", month: "short"})}`, `p.weeksOpen=false;pickExam(p,${e.id})`)).join("")}
        ${scope("all", "Whole course", plural(p.files.length, "file"), "p.weeksOpen=false;p.exam='';p.from=p.nums[0];p.to=p.nums.at(-1);p.none=true")}${scope("weeks", "Choose weeks…", how === "weeks" ? pickWhen(p) : "", "p.exam='';p.weeksOpen=true")}</div>` : ""}
      ${how === "weeks" ? `<div class="row">${week("from", "Week") + week("to", "to")}
        ${p.weeks.some(w => w.n < 0) ? `<label><input type="checkbox" data-k="none" ${p.none ? "checked" : ""} onchange="${set("p.none=this.checked")}"> also files without a week</label>` : ""}</div>` : ""}
    <div class="chips" style="margin-top:10px">${p.names.filter(([k]) => p.files.some(f => p.kindOf(f) === k)).map(([k, l]) => `<button class="chip ${p.kinds.has(k) ? "on" : ""}" data-k="kind-${k}" aria-pressed="${p.kinds.has(k)}" onclick="${set(`toggle(p.kinds,'${k}')`)}">${l}<span class="n">${weeks.filter(f => p.kindOf(f) === k).length}</span></button>`).join("")}</div>
    <details class="pickone" ${open ? "open" : ""}><summary>Choose single files <span class="muted">(<span class="num">${pickFiles(p).filter(p.usable).length}</span> of <span class="num">${shown.length}</span>)</span></summary><div class="picklist">${shown.map(f => {
      const head = f.n !== at ? `<div class="muted wk">${f.n > 0 ? "Week " + f.n : "No week"}</div>` : "", ok = p.usable(f); at = f.n;
      return `${head}<label><input type="checkbox" data-k="file-${f.id}" ${ok ? p.off.has(f.id) ? "" : "checked" : "disabled"} onchange="${set(`toggle(p.off,'${f.id}')`)}"> <span>${esc(f.title)}${f.why ? ` <span class="muted">· ${esc(f.why)}</span>` : f.update ? ` <span class="muted">· a newer version is waiting to download</span>` : ""}</span>${f.pages ? `<span class="muted num">${f.pages} p</span>` : ""}</label>`; }).join("")}</div></details>`
    : empty("files", "No files yet", "This course's files appear here after a check.")}`;
}
function pickRedraw(box, draw){  // draw again, and stay where you were
  const at = document.activeElement?.dataset?.k, top = box.scrollTop, list = box.querySelector(".picklist")?.scrollTop, open = box.querySelector(".pickone")?.open;
  draw(open);
  box.scrollTop = top; const l = box.querySelector(".picklist"); if (l) l.scrollTop = list || 0;
  if (at) box.querySelector(`[data-k="${at}"]`)?.focus({preventScroll: true});
}

// ----------------------------------------------------------- making something from them, one at a time
let making = null;               // {stop} while something is made
// your notes on these files, drawn into copies of them: {ids: put in, failed: titles}
async function sendNotes(files, step){
  const mine = files.filter(f => !f.why && f.marked), ids = [], failed = [];
  for (const [n, f] of mine.entries()){
    if (making.stop) break;
    step("Your notes: " + f.title, n / mine.length);
    try {
      if (f.office) await api(`items/${f.id}/convert`, {});
      const got = await loadNotes(f.id); if (!Object.keys(got.pages).length) continue;
      await sendPdf(`bundle/notes/${f.id}?sha=${got.sha}`, await pdfWithNotes(`/api/items/${f.id}/${f.office ? "pdf" : "file"}`, got.pages)); ids.push(f.id);
    } catch(e){ console.warn("notes not drawn", f.title, e); failed.push(f.title); }
  }
  return {ids, failed};
}
// start it and wait: the finished job, {exists} or {cancelled}
async function makeIt(path, body, files, withNotes, step){
  let failed = [];
  if (withNotes){ const r = await sendNotes(files, step); body = {...body, notes: r.ids}; failed = r.failed; }
  if (making.stop) return {cancelled: true};
  step("Starting…", 0);
  const r = await api(path, body); if (r.exists) return r;
  for (;;){
    const j = await api("bundle");
    if (!j.running) return {...j, plain: [...new Set([...failed, ...j.plain])]};
    step(j.step, j.total ? j.done / j.total : 0);
    await new Promise(done => setTimeout(done, 500));
  }
}
function stopMaking(btn){ if (making) making.stop = true; btn.disabled = true; btn.textContent = "Stopping…"; api("bundle/cancel", {}).catch(() => {}); }
const plainHtml = j => j.plain?.length ? `<details open><summary>Your notes couldn't be put in <span class="num">${j.plain.length}</span> of them (the files are there without notes)</summary><ul class="plain">${j.plain.map(t => `<li>${esc(t)}</li>`).join("")}</ul></details>` : "";
