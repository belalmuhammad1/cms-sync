// SPDX-License-Identifier: GPL-3.0-or-later
// Quick open (Ctrl+K, or the box in the title bar): go to a file, a course or an action by typing a part of its name.
// Loaded by index.html, which has the shared helpers ($, esc, icon, ITEMS, S...). Words inside the files: search.js.
let quickRows = [], quickAt = 0;
const quickText = t => (t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const QUICK_ACTIONS = [      // name, other words for it, picture, what it does, only when
  ["Check now", "sync refresh update cms new files", "refresh-cw", () => checkNow(), () => !$("#checkBtn").disabled && !$("#checkBtn").hidden],
  ["Export", "ai zip pdf bundle print gemini chatgpt claude notebooklm", "file-output", () => showTab("toolbox")],
  ["Settings", "options preferences", "settings", () => showTab("settings")],
  ["Open AI prompt list", "prompts copy ai", "copy", () => { showTab("settings"); flash($("#promptCard")); }],
  ["Home", "my courses start", "house", () => showTab("home")],
  ["All files", "courses list", "folder-open", () => openCourse("all")],
  ["Search inside your files", "words text find", "search", () => quickInside("")],
  ["Activity", "history undo log changes", "clock", () => activityPanel()],
  ["Add an exam or deadline", "exams quizzes dates assignments", "calendar-clock", () => editDeadline(0, "exam")],
  ["Folders and rules", "names layout patterns auto colour course", "sliders-horizontal", () => showTab("rules")],
  ["Help", "how to questions tour shortcuts", "circle-help", () => showTab("help")]];

// every word you type must be in the name, the course or the week; “4” is the number 4, not 14 or 40
function quickScore(words, name, more){
  let score = 0;
  for (const w of words){
    const num = /^\d+$/.test(w), at = t => num ? t.search(new RegExp(`(^|\\D)0*${w}(?!\\d)`)) : t.indexOf(w), n = at(name);
    if (n >= 0) score += num || n === 0 || /[^a-z0-9]/.test(name[n - 1]) ? 3 : 2;
    else if (at(more) >= 0) score += 1;
    else return 0;
  }
  return score;
}
function quickFind(q){
  const words = quickText(q).split(/\s+/).filter(Boolean), files = ITEMS.filter(i => i.status !== "ignored");
  const row = i => ({kind: "Files", icon: fileIcon(i.ext), name: i.title, note: [courseLabel(i.course_key), i.week && weekLabel(i.week), !onLaptop(i) && "not on your PC"].filter(Boolean).join(" · "), color: courseColor(i.course_key), run: () => showFile(i.content_id)});
  const act = a => ({kind: "Actions", icon: a[2], name: a[0], run: a[3]}), can = QUICK_ACTIONS.filter(a => !a[4] || a[4]());
  if (!words.length) return [...files.filter(i => i.seen_app).sort((a, b) => b.seen_app - a.seen_app).slice(0, 3).map(i => ({...row(i), kind: "Opened last"})), ...can.slice(0, 6).map(act)];
  const best = (all, name, more, most) => all.map(x => [quickScore(words, quickText(name(x)), quickText(more(x))), x]).filter(x => x[0])
    .sort((a, b) => b[0] - a[0] || name(a[1]).length - name(b[1]).length || name(a[1]).localeCompare(name(b[1]), undefined, {numeric: true})).slice(0, most).map(x => x[1]);
  return [...best(Object.keys(S.courses), courseLabel, k => S.courses[k].code + " " + (S.courses[k].name || ""), 3).map(k => ({kind: "Courses", icon: "folder-open", name: courseLabel(k), note: S.courses[k].code, color: courseColor(k), run: () => openCourse(k)})),
    ...best(can, a => a[0], a => a[1], 3).map(act),
    ...best(files, i => i.title, i => [courseLabel(i.course_key), S.courses[i.course_key]?.code, i.week && weekLabel(i.week)].join(" "), 8).map(row),
    {kind: "Inside your files", icon: "search", name: `Search for “${q.trim()}” inside your files`, run: () => quickInside(q.trim())}];
}
function quickInside(q){
  showTab("search"); if (q){ SQ.q = q; $("#sqBox").value = q; sqGo(); }
  $("#sqBox").select();
}
function quickOpen(){
  $("#quickBox").value = ""; $("#quickModal").classList.add("show"); $("#quickBox").focus(); quickDraw();
}
function quickDraw(){
  quickRows = quickFind($("#quickBox").value); quickAt = 0; let kind = "";
  $("#quickList").innerHTML = quickRows.map((r, n) => (r.kind !== kind ? `<div class="qhead" role="presentation">${kind = r.kind}</div>` : "")
    + `<div class="qrow" role="option" id="q${n}" onclick="quickGo(${n})" onmousemove="quickMark(${n})">${r.color ? `<span class="dot" style="--c:${r.color}"></span>` : ""}${icon(r.icon)}<span class="qname">${esc(r.name)}</span><span class="muted">${esc(r.note || "")}</span></div>`).join("");
  quickMark(0); $("#quickList").scrollTop = 0;
}
function quickMark(n){
  quickAt = n;
  document.querySelectorAll("#quickList .qrow").forEach((r, k) => { r.classList.toggle("on", k === n); r.setAttribute("aria-selected", k === n); });
  $("#quickBox").setAttribute("aria-activedescendant", "q" + n);
}
function quickGo(n){
  const r = quickRows[n]; if (!r) return;
  closeModals(); setTimeout(() => { setFull(false); r.run(); });          // after the dialog gave the keyboard back
}
function quickKey(e){
  const step = {ArrowDown: 1, ArrowUp: -1}[e.key];
  if (step){ e.preventDefault(); quickMark((quickAt + step + quickRows.length) % quickRows.length); $("#q" + quickAt).scrollIntoView({block: "nearest"}); }
  else if (e.key === "Enter" && !e.isComposing){ e.preventDefault(); e.stopPropagation(); quickGo(quickAt); }
}
