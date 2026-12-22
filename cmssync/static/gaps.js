// SPDX-License-Identifier: GPL-3.0-or-later
// CMS Sync: "Possible gaps", files that seem to be missing from a course (gaps.py finds them). On the Home card and in Files.
let GAPS = {}, gapsOpen = new Set();         // course -> {gaps, hidden}; the Home cards you opened

async function loadItems(){ [ITEMS, GAPS] = await Promise.all([api("items"), api("gaps")]); }
const gapRow = (g, on) => `<li><span>${esc(g.text)}</span> <button class="link" onclick="event.stopPropagation();hideGap(${esc(JSON.stringify(g.key))},${on})">${on ? "Not a gap" : "Bring back"}</button></li>`;
function gapsHome(k){
  const g = GAPS[k]?.gaps || []; if (!g.length) return "";
  const open = gapsOpen.has(k);
  return `<div class="gaps" onclick="event.stopPropagation()"><button class="link" aria-expanded="${open}" title="Files that seem to be missing on the CMS" onclick="toggle(gapsOpen,'${k}');renderHome()">${plural(g.length, "possible gap")}</button>${open ? `<ul>${g.map(x => gapRow(x, true)).join("")}</ul>` : ""}</div>`;
}
function gapsFiles(k){
  const g = GAPS[k]; if (!g || !g.gaps.length && !g.hidden.length) return "";
  const back = g.hidden.length ? `<details><summary><span class="num">${g.hidden.length}</span> hidden</summary><ul>${g.hidden.map(x => gapRow(x, false)).join("")}</ul></details>` : "";
  return `<div class="gaps note">${g.gaps.length ? `<b>Possible gaps</b> <span class="muted">Guessed from the names and weeks on the CMS. The files may just not be uploaded yet.</span><ul>${g.gaps.map(x => gapRow(x, true)).join("")}</ul>` : `<span class="muted">No possible gaps.</span>`}${back}</div>`;
}
async function hideGap(key, on){
  await act(() => api("gaps", {key, hidden: on}), on ? "Hidden. You can bring it back in Files, on the course's page." : "Back in the list");
  GAPS = await api("gaps"); tab === "home" ? renderHome() : tab === "files" && renderFiles();
}
