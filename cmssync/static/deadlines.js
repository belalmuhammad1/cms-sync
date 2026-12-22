// SPDX-License-Identifier: GPL-3.0-or-later
// Deadlines and exam dates: the Deadlines page, the strip on Home, and the exams part of Courses.
// DL (index.html) holds them all: {id, course_key, title, due, text, kind: deadline | exam, source: item | page | you}
const EXAM_NAMES = ["Quiz 1", "Quiz 2", "Quiz 3", "Midterm", "Final"];
const dueDay = due => new Date(+due.slice(0,4), due.slice(5,7) - 1, +due.slice(8,10));
const daysTo = due => { const t = new Date(); return Math.round((dueDay(due) - new Date(t.getFullYear(), t.getMonth(), t.getDate())) / 86400e3); };
const inDays = due => { const n = daysTo(due); return n === 0 ? "today" : n === 1 ? "tomorrow" : n === -1 ? "yesterday" : n > 0 ? `in ${n} days` : `${-n} days ago`; };
const dueTime = due => due.includes("T") ? new Date(due).toLocaleTimeString([], {hour: "numeric", minute: "2-digit"}) : "";
const isPast = d => d.due && (d.due.includes("T") ? new Date(d.due) < new Date() : daysTo(d.due) < 0);
const upcoming = () => DL.filter(d => d.due && !isPast(d));
const nextExam = key => upcoming().find(d => d.kind === "exam" && d.course_key === key);

function nextStrip(){             // on Home: the next things in the coming month
  const soon = upcoming().filter(d => daysTo(d.due) <= 31).slice(0, 6);
  if (!soon.length) return "";
  return `<div class="card"><h2>Next deadlines</h2><div class="next">${soon.map(d => `<button style="--c:${courseColor(d.course_key)}" onclick="showTab('deadlines')">
    <span class="t">${d.kind === "exam" ? icon("graduation-cap") + " " : ""}${esc(courseLabel(d.course_key))} · ${esc(d.title)} ${inDays(d.due)}</span>
    <span class="muted">${dueDay(d.due).toLocaleDateString([], {weekday: "short", day: "numeric", month: "short"})}${dueTime(d.due) ? ", " + dueTime(d.due) : ""}</span></button>`).join("")}</div></div>`;
}
function dlRow(d, tag = true){
  return `<div class="dl" data-dl="${d.id}"><div class="when">${d.due ? `<b>${dueDay(d.due).toLocaleDateString([], {weekday: "short", day: "numeric", month: "short"})}</b><span class="${daysTo(d.due) >= 0 && daysTo(d.due) <= 7 ? "soon" : "muted"}">${dueTime(d.due) ? dueTime(d.due) + ", " : ""}${inDays(d.due)}</span>` : `<span class="muted">No date found</span>`}</div>
    <div class="what">${d.kind === "exam" ? icon("graduation-cap") + " " : ""}<b>${esc(d.title)}</b> ${tag ? courseTag(d.course_key) : ""}
      ${d.text ? `<div class="meta">On the CMS: “${esc(d.text)}”${d.edited ? " · changed by you" : ""}</div>` : ""}</div>
    <button class="link icbtn" title="Edit" aria-label="Edit ${esc(d.title)}" onclick="editDeadline(${d.id})">${icon("pencil")}</button>
    <button class="link icbtn" title="Delete" aria-label="Delete ${esc(d.title)}" onclick="deleteDeadline(${d.id})">${icon("trash-2")}</button></div>`;
}
function renderDeadlines(){
  const now = upcoming(), none = DL.filter(d => !d.due), past = DL.filter(isPast).reverse(), open = $("#dlPast")?.open;
  $("#t-deadlines").innerHTML = `<div class="card"><h2>Coming up</h2>
    <p class="hint">Found in your courses' announcements and file descriptions during a check. Add your own, or correct one: a check won't undo your changes. Exam dates are here too.</p>
    <div style="display:flex;gap:8px;margin-bottom:8px"><button class="btn primary" onclick="editDeadline(0)">Add a deadline</button><button class="btn" onclick="editDeadline(0,'exam')">Add an exam</button></div>
    ${now.map(d => dlRow(d)).join("") || empty("calendar-clock", "Nothing coming up", DL.length ? "Every deadline the app knows has passed." : "Deadlines your courses announce appear here after a check.")}</div>
    ${none.length ? `<div class="card"><h2>Without a date</h2><p class="hint">The CMS mentions a deadline here, but the app couldn't read a date. Press the pencil to set it.</p>${none.map(d => dlRow(d)).join("")}</div>` : ""}
    ${past.length ? `<div class="card"><details id="dlPast" ${open ? "open" : ""}><summary><b>Past deadlines (<span class="num">${past.length}</span>)</b></summary>${past.map(d => dlRow(d)).join("")}</details></div>` : ""}`;
}

let dlEdit = null;                // {id, kind} being edited in the dialog
function editDeadline(id, kind = "deadline", course){
  const d = DL.find(x => x.id === id), exam = (d?.kind || kind) === "exam";
  dlEdit = {id, kind: exam ? "exam" : "deadline"};
  $("#dlHead").textContent = (id ? "Edit " : "Add ") + (exam ? "exam" : "deadline");
  $("#dlNameLabel").textContent = exam ? "Exam (e.g. Quiz 2, Midterm, Final)" : "What is due?";
  $("#dlText").hidden = !d?.text; $("#dlText").textContent = d?.text ? `On the CMS: “${d.text}”` : "";
  $("#dlCourse").innerHTML = Object.keys(S.courses).map(k => `<option value="${k}" ${k === (d?.course_key || course || fCourse) ? "selected" : ""}>${esc(courseLabel(k))}</option>`).join("");
  $("#examNames").innerHTML = exam ? EXAM_NAMES.map(n => `<option value="${n}">`).join("") : "";
  $("#dlName").value = d?.title || ""; $("#dlDate").value = d?.due?.slice(0, 10) || ""; $("#dlTime").value = d?.due?.slice(11) || "";
  $("#dlModal").classList.add("show"); $("#dlName").focus();
}
async function saveDeadline(){
  const day = $("#dlDate").value, time = $("#dlTime").value;
  if (time && !day) return toast("⚠ Choose the date too");
  await act(() => api("deadlines", {...dlEdit, title: $("#dlName").value, course_key: $("#dlCourse").value, due: day ? day + (time ? "T" + time : "") : null}), "Saved");
  closeModals(); await reloadDeadlines();
}
async function reloadDeadlines(){ 
  DL = await api("deadlines");
  if (tab === "courses") $("#exams").outerHTML = examsCard(Object.keys(S.courses));     // the rest may have changes you haven't saved
  else render();
}
async function deleteDeadline(id){
  const d = DL.find(x => x.id === id);
  await act(() => api(`deadlines/${id}/delete`, {})); await reloadDeadlines();
  toast(""); const t = $("#toast"); t.innerHTML = `Deleted “${esc(d.title)}” <button class="link" style="pointer-events:auto" onclick="undeleteDeadline(${id})">Undo</button>`;
}
async function undeleteDeadline(id){ await act(() => api(`deadlines/${id}/restore`, {}), "Put back"); await reloadDeadlines(); }

function examsCard(keys){        // on the Courses page
  return `<div class="card" id="exams"><h2>Exam dates</h2><p class="hint">Quizzes, midterms and finals. Home counts down to them, and the course's card gets a gold border in the week before.</p>
  <table><tbody>${keys.map(k => { const ex = DL.filter(d => d.kind === "exam" && d.course_key === k); return `<tr><td style="width:190px">${courseTag(k)}</td><td>${ex.map(d => dlRow(d, false)).join("") || `<span class="muted">No exam dates yet</span>`}</td>
    <td style="width:110px"><button class="btn small" onclick="editDeadline(0,'exam','${k}')">Add exam</button></td></tr>`; }).join("")}</tbody></table></div>`;
}
