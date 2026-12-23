// SPDX-License-Identifier: GPL-3.0-or-later
// Deadlines and exam dates: the strip and the list on a course's page. Home shows the next ones.
// DL (index.html) holds them all: {id, course_key, title, due, text, kind: deadline | exam, source: item | page | you}
let MAYBE = [];                  // exam dates an announcement mentions, until you say what they are
let dlOpen = false;              // is a course's list of deadlines open?
function setDL(rows){ DL = rows.filter(d => d.kind !== "maybe"); MAYBE = rows.filter(d => d.kind === "maybe"); }
const EXAM_NAMES = ["Quiz 1", "Quiz 2", "Quiz 3", "Midterm", "Final"];
const dueDay = due => new Date(+due.slice(0,4), due.slice(5,7) - 1, +due.slice(8,10));
const daysTo = due => { const t = new Date(); return Math.round((dueDay(due) - new Date(t.getFullYear(), t.getMonth(), t.getDate())) / 86400e3); };
const inDays = due => { const n = daysTo(due); return n === 0 ? "today" : n === 1 ? "tomorrow" : n === -1 ? "yesterday" : n > 0 ? `in ${n} days` : `${-n} days ago`; };
const dueTime = due => due.includes("T") ? new Date(due).toLocaleTimeString([], {hour: "numeric", minute: "2-digit"}) : "";
const isPast = d => d.due && (d.due.includes("T") ? new Date(d.due) < new Date() : daysTo(d.due) < 0);
const upcoming = () => DL.filter(d => d.due && !isPast(d));
const nextExam = key => upcoming().find(d => d.kind === "exam" && d.course_key === key);

function dlRow(d, tag = true){
  return `<div class="dl" data-dl="${d.id}"><div class="when">${d.due ? `<b>${dueDay(d.due).toLocaleDateString([], {weekday: "short", day: "numeric", month: "short"})}</b><span class="${daysTo(d.due) >= 0 && daysTo(d.due) <= 7 ? "soon" : "muted"}">${dueTime(d.due) ? dueTime(d.due) + ", " : ""}${inDays(d.due)}</span>` : `<span class="muted">No date found</span>`}</div>
    <div class="what">${d.kind === "exam" ? icon("graduation-cap") + " " : ""}<b>${esc(d.title)}</b> ${tag ? courseTag(d.course_key) : ""}
      ${d.text ? `<div class="meta">On the CMS: “${esc(d.text)}”${d.edited ? " · changed by you" : ""}</div>` : ""}</div>
    <button class="link icbtn" title="Edit" aria-label="Edit ${esc(d.title)}" onclick="editDeadline(${d.id})">${icon("pencil")}</button>
    <button class="link icbtn" title="Delete" aria-label="Delete ${esc(d.title)}" onclick="deleteDeadline(${d.id})">${icon("trash-2")}</button></div>`;
}
function courseDeadlines(k, next){
  const mine = DL.filter(d => d.course_key === k), now = upcoming().filter(d => d.course_key === k), none = mine.filter(d => !d.due), past = mine.filter(isPast).reverse(), open = $("#dlPast")?.open;
  return MAYBE.filter(d => d.course_key === k).map(d => `<div class="dstrip" data-maybe="${d.id}">${icon("graduation-cap")}<span title="${esc("On the CMS: " + d.text)}">Your announcement mentions <b>${esc(d.title)}</b>: “${esc(d.text)}”</span>
      <button class="btn small primary" onclick="confirmExam(${d.id})">Add as ${esc(d.title)}, ${dayShort(d.due)}</button><button class="btn small" onclick="editDeadline(${d.id})">Edit…</button><button class="btn small" onclick="deleteDeadline(${d.id})">Ignore</button></div>`).join("")
    + `<div class="dstrip ${next ? "" : "none"}">${icon("calendar-clock")}${next ? `<span title="${esc(next.text ? "On the CMS: " + next.text : "")}"><b>${esc(next.title)}</b> · ${dayShort(next.due)}${dueTime(next.due) ? ", " + dueTime(next.due) : ""} · ${inDays(next.due)}</span>` : `<span class="muted">${mine.length ? "No deadline coming up" : "No deadlines found in your course announcements"}</span>`}
      <button class="link" id="dlMore" aria-expanded="${dlOpen}" aria-controls="courseDl" onclick="dlOpen=!dlOpen;renderFiles();$('#dlMore').focus()">${dlOpen ? "Close" : mine.length ? `All deadlines (<span class="num">${mine.length}</span>)` : "Add one"}</button>
      ${next ? `<button class="link" title="Get this course's files ready in Export" onclick="openToolbox('${k}', false, ${next.kind === "exam" ? next.id : 0})">Prepare</button>` : ""}</div>
    ${dlOpen ? `<div class="card" id="courseDl"><div class="btns"><button class="btn small" onclick="editDeadline(0,'exam','${k}')">Add an exam</button><button class="btn small" onclick="editDeadline(0,'deadline','${k}')">Add a deadline</button></div>
      ${now.map(d => dlRow(d, false)).join("") || `<p class="muted">Nothing coming up. Deadlines from your course announcements appear here after a check, and exam dates are the ones you add.</p>`}
      ${none.length ? `<p class="muted" style="margin:12px 0 0">The CMS mentions these, but the app couldn't read a date. Press the pencil to set it.</p>${none.map(d => dlRow(d, false)).join("")}` : ""}
      ${past.length ? `<details id="dlPast" ${open ? "open" : ""}><summary>Past (<span class="num">${past.length}</span>)</summary>${past.map(d => dlRow(d, false)).join("")}</details>` : ""}</div>` : ""}`;
}
async function confirmExam(id){
  const d = MAYBE.find(x => x.id === id);
  await act(() => api("deadlines", {id, kind: "exam", title: d.title, course_key: d.course_key, due: d.due}), `Added: ${d.title}, ${dayShort(d.due)}`); await reloadDeadlines();
}

let dlEdit = null;                // {id, kind} being edited in the dialog
function editDeadline(id, kind = "deadline", course){
  const d = [...DL, ...MAYBE].find(x => x.id === id), exam = ["exam", "maybe"].includes(d?.kind || kind);
  dlEdit = {id, kind: exam ? "exam" : "deadline"};
  $("#dlHead").textContent = (id && d.kind !== "maybe" ? "Edit " : "Add ") + (exam ? "exam" : "deadline");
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
  setDL(await api("deadlines")); render();
}
async function deleteDeadline(id){
  const d = [...DL, ...MAYBE].find(x => x.id === id);
  await act(() => api(`deadlines/${id}/delete`, {})); await reloadDeadlines();
  toast(`${d.kind === "maybe" ? "Ignored" : "Deleted"} “${d.title}”`, `<button class="link" onclick="undeleteDeadline(${id})">Undo</button>`);
}
async function undeleteDeadline(id){ await act(() => api(`deadlines/${id}/restore`, {}), "Put back"); await reloadDeadlines(); }
