"use strict";
const $ = id => document.getElementById(id);
const v = $("v"), a = $("a"), b = $("b");
const qs = new URLSearchParams(location.search), T = qs.get("t");
const url = (p, args = {}) => "/" + p + "?" + new URLSearchParams({ t: T, ...args });

let info = null;        // what the helper says about the open video
let old = null;         // the older version being watched, or null for the file itself
let pendingAt = null;   // time of the note being written
let fps = 30;

/* ---------- helpers ---------- */
function fmt(s) {
  const t = Math.round((isFinite(s) ? Math.max(0, s) : 0) * 10);
  return Math.floor(t / 600) + ":" + String(Math.floor(t % 600 / 10)).padStart(2, "0") + "." + t % 10;
}
const status = msg => { $("status").textContent = msg; $("status").title = msg; };
const size = n => n >= 1e9 ? (n / 1e9).toFixed(1) + " GB" : Math.max(1, Math.round(n / 1e6)) + " MB";
const when = s => new Date(s * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
function el(tag, props = {}, ...kids) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...kids.filter(k => k !== null && k !== undefined));
  return e;
}
async function call(p, args, body) {
  const r = await fetch(url(p, args), body ? { method: "POST", body: JSON.stringify(body) } : {});
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || "Something went wrong.");
  return d;
}
const act = (p, body) => call(p, { path: info.path }, body);

/* ---------- opening a video ---------- */
async function pick() {
  status("Choose a video in the window that just opened…");
  const r = await call("api/pick", info ? { dir: info.folder } : {});
  if (r.path) return openPath(r.path);
  status(r.notVideo ? "That file isn't a video. Pick an .mp4 or .mov file." : r.busy ? "The Open window is already open (check behind this window)." : "No video chosen.");
}
$("pickBtn").onclick = $("pickBtn2").onclick = pick;

async function openPath(path) {
  try { info = await call("api/open", { path }); }
  catch (e) { return status(e.message); }
  cancelNote();
  v.hidden = false; $("empty").hidden = true;
  for (const id of ["saveVersionBtn", "askBtn"]) $(id).hidden = false;
  document.title = info.name + " - Cutwillow";
  history.replaceState(null, "", "/?" + new URLSearchParams({ t: T, video: info.path }));
  play(null);
  status("Notes save to: " + info.notesFolder);
  fps = 30;
  const p = info.path;
  call("api/probe", { path: p }).then(d => { if (info.path === p && d.fps) fps = d.fps; }).catch(() => {});
}

/* Show the file itself, or an older version from the history. */
function play(version) {
  old = version;
  v.src = version ? url("version", { path: info.path, key: info.history.key, n: version.number })
                  : url("media", { path: info.path, v: info.stamp });
  v.playbackRate = 1; $("slow").textContent = "Speed 1×";
  $("banner").hidden = !version;
  $("noteBtn").disabled = $("saveNote").disabled = !!version;
  for (const t of tools) t.disabled = !!version;
  if (version) { cancelNote(); $("bannerText").textContent = `Watching V${version.number}. Notes go on the current file.`; }
  render();
}
$("backBtn").onclick = () => play(null);

let depth = 0;
addEventListener("dragenter", e => { e.preventDefault(); depth++; document.body.classList.add("dragging"); });
addEventListener("dragleave", () => { if (--depth <= 0) { depth = 0; document.body.classList.remove("dragging"); } });
addEventListener("dragover", e => e.preventDefault());
addEventListener("drop", async e => {
  e.preventDefault(); depth = 0; document.body.classList.remove("dragging");
  const f = e.dataTransfer?.files?.[0];
  if (!f) return;
  if (!/\.(mp4|mov|m4v|webm|mkv|avi)$/i.test(f.name)) return status("That isn't a video file.");
  status(`Finding "${f.name}"…`);
  const r = await call("api/find", { name: f.name, size: f.size });
  if (!r.path) return status("I couldn't find where that file is saved. Please use Open video instead.");
  await openPath(r.path);
  if (r.count > 1) status(`There are ${r.count} copies of this file. This one is in ${info.folder}`);
});

/* ---------- drawing the page ---------- */
function render() {
  const h = info.history;
  $("compareBtn").hidden = !h || h.versions.length < 2;
  $("saveVersionBtn").disabled = !!(h && h.current);
  $("saveVersionBtn").textContent = h && h.current ? `Saved as V${h.current}` : "Save as version";
  renderList(); renderNotes(); renderVersions();
}

function renderList() {
  $("list").replaceChildren(el("div", { className: "hdr", textContent: "In this folder" }), ...info.videos.map(f => {
    const n = f.notes ? (f.open ? f.open + " open" : "all done") + ` of ${f.notes} note${f.notes > 1 ? "s" : ""}` : "";
    return el("button", { className: "item" + (f.path === info.path ? " active" : ""), onclick: () => openPath(f.path) },
      el("div", { textContent: f.name }), el("div", { className: "n", textContent: n }));
  }));
}

function renderNotes() {
  const box = $("notes"), list = info.notes;
  const cards = list.map(n => {
    const seek = () => { if (old) play(null); v.currentTime = n.seconds; };
    const c = el("div", { className: "card" + (n.done ? " done" : "") },
      el("button", { className: "t", textContent: fmt(n.seconds), title: "Jump to this moment", onclick: seek }),
      n.done ? el("span", { className: "when", textContent: n.fixedIn ? `  fixed in V${n.fixedIn}` : "  done" }) : null,
      el("div", { className: "txt", textContent: n.text }));
    if (n.frame) c.append(el("img", { src: url("still", { path: info.path, file: n.frame }), alt: "Still at " + fmt(n.seconds), onerror() { this.remove(); }, onclick: seek }));
    c.append(el("div", { className: "acts" },
      el("button", { textContent: "Edit", onclick: () => { const t = prompt(`Edit note (${fmt(n.seconds)})`, n.text); if (t?.trim()) noteAct("update", { id: n.id, text: t }); } }),
      el("button", { textContent: n.done ? "Reopen" : "Mark done", onclick: () => noteAct("update", { id: n.id, done: !n.done }) }),
      el("button", { textContent: "Delete", onclick: () => { if (confirm(`Delete the note at ${fmt(n.seconds)}?`)) noteAct("delete", { id: n.id }); } })));
    return c;
  });
  if (info.notesDamaged) cards.unshift(el("div", { className: "card error", textContent: "The notes file for this video can't be read. It is still in " + info.notesFolder + ". If you add a note, Cutwillow keeps the unreadable file under a new name." }));
  else if (!list.length) cards.push(el("div", { className: "hint", textContent: "No notes yet. Pause at a moment and press N." }));
  box.replaceChildren(...cards);
  renderMarkers();
}

function renderMarkers() {
  $("bar").querySelectorAll(".mk").forEach(m => m.remove());
  if (!v.duration || !info || old) return;
  for (const n of info.notes) {
    const m = el("button", { className: "mk" + (n.done ? " done" : ""), title: fmt(n.seconds) + " " + n.text, onclick: () => { v.currentTime = n.seconds; } });
    m.style.left = Math.min(100, n.seconds / v.duration * 100) + "%";
    $("bar").append(m);
  }
}

function renderVersions() {
  const h = info.history, box = $("versions"), find = $("search").value.trim().toLowerCase();
  $("tabVersions").textContent = h ? `Versions (${h.versions.length})` : "Versions";
  $("stored").textContent = info.stored ? `Saved versions in this folder use ${size(info.stored)}.` : "";
  $("search").hidden = !h;
  if (!h) return box.replaceChildren(el("div", { className: "hint", textContent: "No versions yet. Press “Save as version” to keep this one. A full copy is stored in this folder, so you can always come back to it." }));
  const cards = [];
  if (!h.current) cards.push(el("div", { className: "card now", textContent: `This file changed since it was saved. Press “Save as version” to keep it.` }));
  for (const x of [...h.versions].reverse()) {
    if (find && ![x.summary, ...x.prompts, ...x.changes, ...x.resolved.map(n => n.text)].join("\n").toLowerCase().includes(find)) continue;
    const watching = old ? old.number === x.number : h.current === x.number;
    const c = el("div", { className: "card" + (watching ? " now" : "") },
      el("span", { className: "t", textContent: "V" + x.number }),
      el("span", { className: "when", textContent: `  ${when(x.saved)}${x.duration ? " · " + fmt(x.duration) : ""}${x.madeBy ? " · " + x.madeBy : ""}` }),
      el("div", { className: "txt", textContent: x.summary }));
    for (const p of x.prompts) c.append(el("div", { className: "label", textContent: "Asked" }), el("div", { className: "txt", textContent: p }));
    if (x.changes.length) c.append(el("div", { className: "label", textContent: "What changed" }), ...x.changes.map(t => el("div", { className: "txt", textContent: t })));
    if (x.resolved.length) c.append(el("div", { className: "label", textContent: "Notes fixed" }), ...x.resolved.map(n => el("div", { className: "txt", textContent: fmt(n.seconds) + " " + n.text })));
    c.append(el("div", { className: "acts" },
      el("button", { textContent: "Watch", onclick: () => play(h.current === x.number ? null : x) }),
      x.prompts.length ? el("button", { textContent: "Copy prompt", onclick: () => copy(x.prompts.join("\n"), "Prompt copied.") }) : null,
      el("button", { textContent: "Bring back", onclick: () => bringBack(x) })));
    cards.push(c);
  }
  box.replaceChildren(...(cards.length ? cards : [el("div", { className: "hint", textContent: "Nothing matches that search." })]));
}
$("search").oninput = renderVersions;

for (const [tab, pane] of [["tabNotes", "notesPane"], ["tabVersions", "versionsPane"]]) $(tab).onclick = () => {
  for (const [t, p] of [["tabNotes", "notesPane"], ["tabVersions", "versionsPane"]]) { $(t).setAttribute("aria-selected", t === tab); $(p).hidden = p !== pane; }
};

/* ---------- player ---------- */
function tick() {
  $("time").textContent = fmt(v.currentTime) + " / " + fmt(v.duration);
  $("fill").style.width = (v.duration ? v.currentTime / v.duration * 100 : 0) + "%";
  if (pendingAt === null) $("noteAt").textContent = fmt(v.currentTime);
}
v.addEventListener("timeupdate", tick);
v.addEventListener("seeked", tick);
v.addEventListener("loadedmetadata", () => { tick(); renderMarkers(); });
v.addEventListener("error", () => { if (v.getAttribute("src")) status("This video can't play here (unusual format). MP4 files work best."); });
const jump = s => { v.currentTime = Math.min(v.duration || 0, Math.max(0, v.currentTime + s)); };
/* Land in the middle of a frame: exactly on its edge, the player can still show the one before. */
const step = n => { v.pause(); jump((Math.floor(v.currentTime * fps + 0.01) + n + 0.5) / fps - v.currentTime); };
const toggle = () => v.paused ? v.play() : v.pause();
$("bar").onclick = e => { if (v.duration && !e.target.classList.contains("mk")) { const r = $("bar").getBoundingClientRect(); v.currentTime = (e.clientX - r.left) / r.width * v.duration; } };
$("playBtn").onclick = toggle;
$("back5").onclick = () => jump(-5);
$("fwd5").onclick = () => jump(5);
$("slow").onclick = () => {
  const rates = [1, 0.5, 0.25, 1.5, 2];
  v.playbackRate = rates[(rates.indexOf(v.playbackRate) + 1) % rates.length];
  $("slow").textContent = "Speed " + v.playbackRate + "×";
};

/* ---------- notes ---------- */
function startNote() {
  if (!info || old) return;
  $("tabNotes").click();
  v.pause();
  if (!shapes.length) pendingAt = v.currentTime;      // a drawing belongs to the frame it was made on
  $("noteAt").textContent = fmt(pendingAt);
  $("noteText").focus();
}
function cancelNote() { pendingAt = null; $("noteText").value = ""; shapes = []; setTool(null); tick(); }

async function grabFrame() {
  if (!v.videoWidth) return null;
  const w = Math.min(960, v.videoWidth), c = el("canvas", { width: w, height: Math.round(v.videoHeight * w / v.videoWidth) });
  c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
  paint(c, shapes);
  return c.toDataURL("image/jpeg", 0.85).split(",")[1];
}
async function noteAct(what, body) {
  try { info = await act("api/note/" + what, body); render(); return true; }
  catch (e) { status("Couldn't save: " + e.message); return false; }
}
let savingNote = false;
async function saveNote() {
  const text = $("noteText").value.trim();
  if (!info || old || savingNote) return;
  if (!text) { $("noteText").focus(); return status("Write what should change, then save."); }
  savingNote = true;
  try {
    const at = pendingAt ?? v.currentTime;
    v.pause();
    if (Math.abs(v.currentTime - at) > 0.02) { const done = new Promise(r => v.addEventListener("seeked", r, { once: true })); v.currentTime = at; await done; }
    if (await noteAct("add", { text, seconds: at, duration: v.duration || null, frame: await grabFrame(), drawing: shapes })) { cancelNote(); status("Note saved."); }
  } finally { savingNote = false; }
}
$("noteBtn").onclick = startNote;
$("saveNote").onclick = saveNote;
$("cancelNote").onclick = cancelNote;

/* ---------- drawing on the frame ---------- */
const tools = [...$("draw").querySelectorAll("[data-tool]")], ink = $("ink");
let tool = null, lastTool = "box", shapes = [], live = null;      // points are fractions of the picture, 0 to 1

function paint(c, list) {
  const g = c.getContext("2d"), wide = Math.max(3, c.width * 0.005);
  g.lineCap = g.lineJoin = "round";
  for (const { tool, points } of list) {
    const p = points.map(([x, y]) => [x * c.width, y * c.height]), [x1, y1] = p[0], [x2, y2] = p.at(-1);
    g.beginPath();
    if (tool === "box") g.rect(x1, y1, x2 - x1, y2 - y1);
    else {
      p.forEach(([x, y], i) => i ? g.lineTo(x, y) : g.moveTo(x, y));
      if (tool === "arrow") {
        const way = Math.atan2(y2 - y1, x2 - x1), head = Math.min(wide * 6, Math.hypot(x2 - x1, y2 - y1) * 0.6);
        for (const side of [-0.5, 0.5]) { g.moveTo(x2, y2); g.lineTo(x2 - head * Math.cos(way + side), y2 - head * Math.sin(way + side)); }
      }
    }
    g.strokeStyle = "rgba(0,0,0,.6)"; g.lineWidth = wide * 2; g.stroke();      // dark edge: readable on any picture
    g.strokeStyle = "#ff3b5c"; g.lineWidth = wide; g.stroke();
  }
}
/* Put the drawing exactly over the picture, and only while its own frame is showing. */
function showInk() {
  const here = v.paused && pendingAt !== null && Math.abs(v.currentTime - pendingAt) < 0.02;
  ink.hidden = !v.videoWidth || !here || !(tool || shapes.length);
  ink.classList.toggle("idle", !tool);
  v.controls = ink.hidden || !tool;
  $("undo").disabled = !shapes.length;
  if (ink.hidden) return;
  const scale = Math.min(v.clientWidth / v.videoWidth, v.clientHeight / v.videoHeight), w = v.videoWidth * scale, h = v.videoHeight * scale;
  Object.assign(ink.style, { width: w + "px", height: h + "px", left: v.offsetLeft + (v.clientWidth - w) / 2 + "px", top: v.offsetTop + (v.clientHeight - h) / 2 + "px" });
  ink.width = Math.round(w * devicePixelRatio); ink.height = Math.round(h * devicePixelRatio);
  paint(ink, live ? [...shapes, live] : shapes);
}
function setTool(t) {
  tool = t; live = null;
  if (t) lastTool = t;
  for (const x of tools) x.setAttribute("aria-pressed", x.dataset.tool === t);
  showInk();
}
function draw(t) {
  if (!info || old) return;
  if (!v.videoWidth) return status("There is no picture to draw on yet.");
  const putAway = tool === t && !ink.hidden;      // away from its frame, the same button comes back to the drawing
  startNote();
  if (Math.abs(v.currentTime - pendingAt) > 0.02) v.currentTime = pendingAt;
  setTool(putAway ? null : t);
}
function undo() { shapes.pop(); showInk(); }
for (const x of tools) x.onclick = () => draw(x.dataset.tool);
$("undo").onclick = undo;

const spot = e => { const r = ink.getBoundingClientRect(); return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height].map(n => Math.min(1, Math.max(0, n))); };
ink.onpointerdown = e => {
  if (e.button || !tool) return;
  e.preventDefault(); ink.setPointerCapture(e.pointerId);
  live = { tool, points: [spot(e), spot(e)] };
};
ink.onpointermove = e => {
  if (!live) return;
  const at = spot(e), last = live.points.at(-1);
  if (live.tool !== "pen") live.points[1] = at;
  else if (Math.hypot(at[0] - last[0], at[1] - last[1]) > 0.003) live.points.push(at);
  showInk();
};
ink.onpointerup = () => {
  if (!live) return;
  const xs = live.points.map(p => p[0]), ys = live.points.map(p => p[1]), done = live;
  live = null;
  if (Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)) > 0.01) shapes.push(done);      // a plain click isn't a mark
  showInk(); $("noteText").focus();
};
ink.onpointercancel = () => { live = null; showInk(); };
for (const x of ["seeked", "play", "pause", "loadedmetadata"]) v.addEventListener(x, showInk);
new ResizeObserver(showInk).observe(v);

/* ---------- versions ---------- */
$("saveVersionBtn").onclick = () => {
  const h = info.history;
  $("saveWhat").textContent = info.name + (h ? `, as V${h.versions.at(-1).number + 1} of ${h.title}` : "");
  $("intoRow").hidden = !!h || !info.histories.length;
  $("into").replaceChildren(...info.histories.map(x => el("option", { value: x.key, textContent: `the next version of ${x.title} (after V${x.latest})` })), el("option", { value: "", textContent: "a separate video" }));
  $("savePrompt").value = $("saveSummary").value = $("saveError").textContent = "";
  showFixes();
  $("saveDialog").showModal();
};
function showFixes() {
  const open = info.history ? info.notes.filter(n => !n.done) : [];
  $("fixes").hidden = !open.length;
  $("fixList").replaceChildren(...open.map(n => el("label", {}, el("input", { type: "checkbox", value: n.id }), ` ${fmt(n.seconds)} ${n.text}`)));
}
$("saveGo").onclick = async () => {
  const into = info.history ? null : $("into").value;
  $("saveGo").disabled = true; $("saveError").textContent = ""; status("Saving this version…");
  try {
    info = await act("api/version/save", {
      prompts: [$("savePrompt").value], summary: $("saveSummary").value, video: into || null, new: !info.history && !into,
      resolves: [...$("fixList").querySelectorAll(":checked")].map(x => x.value) });
    $("saveDialog").close(); render(); $("tabVersions").click(); status(`Saved V${info.history.current}.`);
  } catch (e) { $("saveError").textContent = e.message; status("Not saved."); }
  $("saveGo").disabled = false;
};

async function bringBack(x) {
  if (!confirm(`Bring back V${x.number}? It is added as a new file and a new version. Nothing is overwritten.`)) return;
  status("Bringing back V" + x.number + "…");
  try { const r = await act("api/version/restore", { key: info.history.key, number: x.number }); await openPath(r.path); status("V" + x.number + " is back as " + r.name); }
  catch (e) { status(e.message); }
}

/* ---------- compare ---------- */
const pick2 = s => info.history.versions.find(x => x.number === +s.value);
function loadSide(sel, vid, out) {
  const x = pick2(sel), at = +$("cmpSeek").value;
  stopBoth();
  vid.src = url("version", { path: info.path, key: info.history.key, n: x.number });
  vid.onloadedmetadata = () => { vid.currentTime = Math.min(at, vid.duration); $("cmpSeek").max = Math.max(a.duration || 0, b.duration || 0); cmpTick(); };
  $(out).textContent = x.prompts.length ? "Asked: " + x.prompts.join(" / ") : x.summary;
}
$("compareBtn").onclick = () => {
  v.pause();
  const vs = info.history.versions, opts = () => vs.map(x => el("option", { value: x.number, textContent: `V${x.number}: ${x.summary}`.slice(0, 90) }));
  $("selA").replaceChildren(...opts()); $("selB").replaceChildren(...opts());
  const right = old ? old.number : info.history.current || vs.at(-1).number;
  $("selB").value = right === vs[0].number ? vs[1].number : right;
  $("selA").value = vs[vs.findIndex(x => x.number === +$("selB").value) - 1].number;
  $("cmpSeek").value = 0;
  $("compare").showModal();
  loadSide($("selA"), a, "infoA"); loadSide($("selB"), b, "infoB");
};
$("selA").onchange = () => loadSide($("selA"), a, "infoA");
$("selB").onchange = () => loadSide($("selB"), b, "infoB");
let both = false;
const lead = () => (b.duration || 0) > (a.duration || 0) ? b : a;      // the longer one keeps the time
function cmpTick() { $("cmpTime").textContent = fmt(+$("cmpSeek").value) + " / " + fmt(+$("cmpSeek").max); }
function stopBoth() { both = false; a.pause(); b.pause(); $("cmpPlay").textContent = "Play both"; }
function seekBoth(t) { for (const x of [a, b]) if (x.duration) x.currentTime = Math.min(t, x.duration); }
$("cmpSeek").oninput = () => { seekBoth(+$("cmpSeek").value); cmpTick(); };
$("cmpPlay").onclick = async () => {
  if (both) return stopBoth();
  const l = lead(), f = l === a ? b : a;
  if (l.ended || +$("cmpSeek").value >= l.duration - 0.05) { $("cmpSeek").value = 0; seekBoth(0); }
  both = true; $("cmpPlay").textContent = "Pause both";
  try { await Promise.all([l.play(), f.currentTime < f.duration ? f.play() : null]); } catch { return stopBoth(); }
  requestAnimationFrame(sync);
};
function sync() {
  if (!both) return;
  const l = lead(), f = l === a ? b : a, gap = f.currentTime - l.currentTime;
  if (!f.ended && !f.seeking && l.currentTime < f.duration) {
    if (Math.abs(gap) > 0.25) { f.currentTime = l.currentTime; f.playbackRate = 1; }
    else f.playbackRate = Math.abs(gap) > 0.02 ? 1 - gap : 1;      // small drifts are eased out, not jumped
  }
  $("cmpSeek").value = l.currentTime; cmpTick();
  if (l.ended) return stopBoth();
  requestAnimationFrame(sync);
}
$("cmpSound").onclick = () => { a.muted = !a.muted; b.muted = !a.muted; $("cmpSound").textContent = "Sound: " + (a.muted ? "right" : "left"); };
$("cmpClose").onclick = () => $("compare").close();
$("compare").onclose = () => { stopBoth(); for (const x of [a, b]) { x.removeAttribute("src"); x.load(); } };

/* ---------- hand the notes to an assistant ---------- */
async function copy(text, msg) {
  try { await navigator.clipboard.writeText(text); status(msg); } catch { prompt("Copy this:", text); }
}
$("askBtn").onclick = () => {
  const open = info.notes.filter(n => !n.done), h = info.history;
  if (!open.length) return status("There are no open notes on this video yet.");
  copy(`Please make a new version of "${info.name}" in "${info.folder}".
Apply these ${open.length} open note(s). Stills are in "${info.notesFolder}".
${open.map(n => `- ${fmt(n.seconds)} (note ${n.id}): ${n.text.replace(/\s*\n+\s*/g, " ")}${n.drawing ? " (I drew on the still to show where)" : ""}`).join("\n")}

Render to a new file in the same folder and don't overwrite the original. Then keep it as a version with Cutwillow.
Run this first for the exact commands (in PowerShell, put & in front): ${info.command} guide
${h ? `This video's history key is "${h.key}".` : "This video has no history yet, so save the original first with --new."}`, "Copied. Paste it into your assistant (Ctrl+V).");
};

/* ---------- keyboard ---------- */
document.addEventListener("keydown", e => {
  if (document.querySelector("dialog[open]")) return;
  const k = e.key.toLowerCase();
  if (/^(TEXTAREA|INPUT|SELECT)$/.test(e.target.tagName)) {
    if (e.target.id === "noteText") {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); saveNote(); }
      if (e.key === "Escape") { if (tool) setTool(null); else { cancelNote(); e.target.blur(); } }
      if (k === "z" && (e.ctrlKey || e.metaKey) && !e.target.value && shapes.length) { e.preventDefault(); undo(); }
    }
    return;
  }
  if (k === "o" && e.ctrlKey) { e.preventDefault(); return pick(); }
  if (!info || e.ctrlKey || e.altKey || e.metaKey) return;
  const does = { n: startNote, d: () => draw(lastTool), " ": toggle, arrowleft: () => jump(-5), arrowright: () => jump(5),
    ",": () => step(-1), ".": () => step(1) }[k];
  if (does && !(k === " " && e.target.tagName === "BUTTON")) { e.preventDefault(); does(); }
});

/* Check in every few seconds: keeps the helper alive and shows versions and fixes an assistant just saved. */
setInterval(async () => {
  try {
    if (!info) return void await call("api/ping");
    const path = info.path, d = await call("api/open", { path, refresh: 1 });
    if (!info || info.path !== path || document.querySelector("dialog[open]")) return;
    const { stamp } = info, changed = JSON.stringify(d) !== JSON.stringify(info);
    if (!changed) return;
    info = d;
    if (d.stamp !== stamp && !old && pendingAt === null) { const at = v.currentTime; play(null); v.addEventListener("loadedmetadata", () => { v.currentTime = at; }, { once: true }); status("The file changed, so it was loaded again."); }
    else render();
  } catch (e) { status(e instanceof TypeError ? "Cutwillow's helper stopped. Close this window and open Cutwillow again." : e.message); }
}, 5000);

(async () => {
  if (qs.get("video")) return openPath(qs.get("video"));
  const r = await call("api/recent");
  if (r.length) status(`Last video: ${r[0].split(/[\\/]/).pop()}`);
})();
