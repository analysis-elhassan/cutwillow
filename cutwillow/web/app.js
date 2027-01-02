"use strict";
const $ = id => document.getElementById(id);
const v = $("v"), a = $("a");      // the picture, and the older one while comparing
const qs = new URLSearchParams(location.search), T = qs.get("t");
const url = (p, args = {}) => "/" + p + "?" + new URLSearchParams({ t: T, ...args });

let info = null;        // what the helper says about the open video
let old = null;         // the older version being watched, or null for the file itself
let cmp = null;         // { a, b }: the two version numbers being compared, or null
let how = "wipe", wipe = 50, flipped = false;
let sel = null;         // the note that was clicked
let pendingAt = null;   // time of the note being written
let fps = 30;

/* ---------- helpers ---------- */
function fmt(s) {
  const t = Math.round((isFinite(s) ? Math.max(0, s) : 0) * 10);
  return Math.floor(t / 600) + ":" + String(Math.floor(t % 600 / 10)).padStart(2, "0") + "." + t % 10;
}
const short = s => Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0");
let toastTimer;
/* A message, and buttons when there is something to do about it: { "See it": () => … } */
function status(msg, does = {}) {
  const hide = () => { $("toast").hidden = true; }, buttons = Object.entries(does);
  $("toast").replaceChildren(msg, ...buttons.map(([text, run]) => el("button", { textContent: text, onclick: () => { hide(); run(); } })),
    buttons.length ? el("button", { textContent: "Not now", onclick: hide }) : "");
  $("toast").hidden = !msg;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(hide, buttons.length ? 60000 : 3000 + msg.length * 60);
}
const size = n => n >= 1e9 ? (n / 1e9).toFixed(1) + " GB" : n >= 1e6 ? Math.round(n / 1e6) + " MB" : Math.ceil(n / 1e3) + " KB";
const files = n => n === 1 ? "1 file" : n.toLocaleString() + " files";
const count = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const when = s => new Date(s * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
const capital = s => s.charAt(0).toUpperCase() + s.slice(1);
const base = p => p.split(/[\\/]/).pop();
function el(tag, props = {}, ...kids) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...kids.filter(k => k !== null && k !== undefined));
  return e;
}
function svg(tag, props) {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, x] of Object.entries(props)) e.setAttribute(k, x);
  return e;
}
const line = (text, onclick, props = {}) => el("button", { className: "line", textContent: text, onclick, ...props });
const inFolder = () => info.folder + (info.folder.startsWith("/") ? "/" : "\\");
/* This window's own number. The helper stays as long as a window is open, even one that sleeps in the background. */
const windowId = Math.random().toString(36).slice(2), GONE = "Cutwillow's helper stopped. Close this window and open Cutwillow again.";
addEventListener("pagehide", () => navigator.sendBeacon(url("api/bye", { w: windowId })));
async function call(p, args, body) {
  const r = await fetch(url(p, { w: windowId, ...args }), body ? { method: "POST", body: JSON.stringify(body) } : {}).catch(() => { throw new Error(GONE); });
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || "Something went wrong.");
  return d;
}
const pause = ms => new Promise(r => setTimeout(r, ms));
const act = (p, body) => call(p, { path: info.path }, body);

/* ---------- versions: which one is showing, and how they follow from each other ---------- */
const all = () => info?.history?.versions || [];
const ver = n => all().find(x => x.number === n);
const parent = x => ver(x.kind === "restore" ? x.from : x.base || x.number - 1);      // after going back to V1, the next version follows V1. base: a quick edit made on an older version
function chain(x) {      // a version and everything it was built on, newest first
  const out = [];
  for (; x && !out.includes(x); x = parent(x)) out.push(x);
  return out;
}
/* The version on screen, or null when the file on screen isn't saved as one. */
const me = () => cmp ? ver(cmp.b) : old || ver(info.history?.current) || null;
/* The same, but for a file that changed since: the version it was last saved as. */
const lastSaved = () => all().filter(x => x.file.toLowerCase() === info.name.toLowerCase()).at(-1) || null;
/* The first version of a video is shown as Original, also when it was saved long ago. Only the name on screen: its number and saved words stay. */
const isFirst = x => x.number === 1 && x.kind === "save";
const named = x => isFirst(x) ? "Original (V1)" : "V" + x.number;
const told = x => isFirst(x) && /^(First version|Original)$/.test(x.summary) ? "" : x.summary;
const titled = x => named(x) + (told(x) ? ": " + told(x) : "");
/* A video that was just opened is the original too. No copy of it is made until the first edit or request, and nothing on
   the screen may say otherwise. replaced: files another program changed before there was a copy. separate: files that hold
   the same video as a saved version, and that the person wants to keep apart. nextOf: what the person said a file follows. */
const replaced = new Set(), separate = new Set(), nextOf = new Map();
const isNew = () => !!info && !info.history && !replaced.has(info.path);
const near = () => me() || lastSaved();
const canWrite = () => !!info && !old && !cmp;

/* Times move when something was cut or added. shift is only what a change says; nothing is guessed. */
const shifts = x => x.edits.filter(e => e.shift && e.start !== undefined).sort((p, q) => p.start - q.start);
function toOlder(x, t) {      // a time in this version, as a time in the version before it
  let off = 0;
  for (const e of shifts(x)) {
    if (t < e.start) break;
    if (e.shift > 0 && t < e.start + e.shift) return e.start + off;      // inside something new: the old one waits
    off -= e.shift;
  }
  return t + off;
}
function toNewer(x, t) {      // the other way: a time in the version before this one, as a time in this one
  let off = 0;
  for (const e of shifts(x)) {
    if (t < e.start + off) break;
    if (e.shift < 0 && t < e.start + off - e.shift) return e.start;      // this moment was cut out
    off -= e.shift;
  }
  return t - off;
}
function between(from, to) {
  const up = chain(from), down = chain(to), shared = up.find(x => down.includes(x));
  return { up: up.slice(0, up.indexOf(shared)), down: down.slice(0, down.indexOf(shared)).reverse() };
}
function moveTime(from, to, t) {
  if (from === to) return t;
  const { up, down } = between(from, to);
  return down.reduce((s, x) => toNewer(x, s), up.reduce((s, x) => toOlder(x, s), t));
}
/* Do the lengths add up? If not, something was cut or added that no change mentions. */
function drifts(from, to) {
  const { up, down } = between(from, to), sum = x => shifts(x).reduce((s, e) => s + e.shift, 0);
  const wrong = x => { const p = parent(x); return x.duration && p?.duration && Math.abs(x.duration - p.duration - sum(x)) > 0.5; };
  if ([...up, ...down].some(wrong)) return true;
  const told = down.reduce((s, x) => s + sum(x), 0) - up.reduce((s, x) => s + sum(x), 0);
  return !!(v.duration && a.duration) && Math.abs(v.duration - a.duration - told) > 0.5;
}

/* Changes to show: those of one version, or everything between the two being compared. extra: found in the video, but not listed. */
function changes() {
  const x = me(), of = y => [...y.edits.map((e, i) => ({ ...e, by: y, i, undo: !cmp && y.undo.includes(i), found: checked(y)?.changes[i] })), ...extras(y)];
  if (!cmp) return x ? of(x) : [];
  return between(ver(cmp.a), x).down.flatMap(y => of(y).map(e => e.start === undefined ? e : { ...e, start: moveTime(y, x, e.start), end: moveTime(y, x, e.end) }));
}

/* ---------- does the video agree with the list? The helper compares each version with the one before it ---------- */
const checks = new Map(), checkId = y => info.folder + "\n" + info.history.key + "\n" + y.number;
const checked = y => { const c = checks.get(checkId(y)); return c?.state === "done" ? c : null; };
function extras(y) {
  const c = checked(y), untimed = y.edits.some(e => e.start === undefined);
  return (c?.extra || []).map(e => ({ ...e, by: y, extra: true, untimed,
    label: e.kind === "length" ? `The video is ${count(Math.abs(e.seconds), "second")} ${e.seconds < 0 ? "shorter" : "longer"}` : `The ${e.kind} changed here` }));
}
let checking = false;
async function askChecks() {      // one question at a time, until every version on screen has its answer
  if (checking) return;
  checking = true;
  try {
    for (;;) {
      const shown = !info?.history || !me() ? [] : cmp ? between(ver(cmp.a), me()).down : [me()];
      const y = shown.find(y => { const c = checks.get(checkId(y)); return !c || c.state === "working"; });
      if (!y) break;
      const id = checkId(y), was = checks.get(id)?.state, c = await call("api/check", { path: info.path, key: info.history.key, n: y.number });
      checks.set(id, c);
      if (c.state !== was) { renderStrip(); renderStory(); }
      if (c.state === "working") await new Promise(r => setTimeout(r, 1000));
    }
  } catch { /* asked again the next time something is drawn */ }
  checking = false;
}
const NOTE = "Cutwillow compared the picture and sound with the version before. It can miss tiny or moving words, and it can't tell whether a change is good.";
function finding(e) {      // the small line under a change: what the video says about it
  const say = (text, kind) => el("small", { className: "found " + kind, textContent: text, title: NOTE });
  if (e.extra) return say(e.untimed ? "Not listed with a time" : "Your assistant didn't mention it", "new");
  const c = e.found;
  if (!c || c.state === "none") return null;
  if (c.state === "seen") return say(c.kind === "sound" ? "Change heard here" : "Change seen here", "yes");
  if (c.state === "added") return say("Not checked, because this part is new", "");
  if (c.state === "unseen") return say("No change seen here", "no");
  const by = Math.abs(c.total), whole = by < 0.05 ? "the video is as long as before" : `the whole video is ${count(by, "second")} ${c.total < 0 ? "shorter" : "longer"}`;
  return c.state === "length" ? say("Length matches: " + whole.replace("the whole video is ", ""), "yes") : say("Length doesn't match: " + whole, "no");
}
/* Where something changed that nobody mentioned: show it next to the older version. */
function look(e) {
  const x = e.by, at = e.start === undefined ? 0 : (e.start + Math.min(e.end, e.start + 4)) / 2;
  cancelNote(); v.pause(); sel = null; flipped = false; old = null; cmp = { a: parent(x).number, b: x.number };
  render(); load(at + 0.02);
  if (v.readyState) seek(at + 0.02);
}
const fixedNote = e => e.note && e.by.resolved.find(n => n.id === e.note);

/* Notes of the version on screen, and those still open from the versions before it. at: their place in this one. */
function myNotes() {
  const x = near();
  if (!x) return info.notes.map(n => ({ ...n, file: info.name, at: n.seconds, own: true }));
  const before = chain(x);
  return info.history.notes.filter(n => n.version === x.number || (!n.done && before.some(y => y.number === n.version)))
    .map(n => ({ ...n, own: n.version === x.number, at: moveTime(ver(n.version), x, n.seconds) }))
    .sort((p, q) => p.at - q.at || p.seconds - q.seconds);
}
const openNotes = () => myNotes().filter(n => !n.done);

/* ---------- opening a video ---------- */
async function pick() {
  status("Choose a video in the window that just opened…");
  const r = await call("api/pick", info ? { dir: info.folder } : {});
  if (r.path) { status(""); return openPath(r.path); }
  status(r.notVideo ? "That file isn't a video. Pick an .mp4 or .mov file." : r.busy ? "The Open window is already open (check behind this window)." : "No video chosen.");
}
$("pickBtn").onclick = pick;

async function openPath(path, at = 0) {
  try { info = await call("api/open", { path }); }
  catch (e) { return status(e.message); }
  status("");
  words = null; cancelNote();
  old = cmp = sel = null;
  $("empty").hidden = true; document.querySelector("main").hidden = $("nameWrap").hidden = $("focusBtn").hidden = false;
  document.title = info.name + " - Cutwillow";
  history.replaceState(null, "", "/?" + new URLSearchParams({ t: T, video: info.path }));
  render(); load(at); showCurrent();
  fps = 30;
  const p = info.path;
  call("api/probe", { path: p }).then(d => { if (info.path === p && d.fps) fps = d.fps; }).catch(() => {});
}

/* Look at a version. When it is still a file in the folder, that file is opened, so notes can be written on it. */
function watch(x, at = v.currentTime) {
  cmp = null; sel = null;
  if (x?.live && x.file.toLowerCase() !== info.name.toLowerCase()) return openPath(inFolder() + x.file, at);
  cancelNote();
  old = x && x.number !== info.history.current ? x : null;
  render(); load(at); showCurrent();
}
const showCurrent = () => $("tree").querySelector("[aria-current=true]")?.scrollIntoView({ block: "nearest", inline: "nearest" });

const source = x => !x || (x.number === info.history.current && !old) ? url("media", { path: info.path, v: info.stamp })
  : url("version", { path: info.path, key: info.history.key, n: x.number });
function setSource(video, src, at) {
  if (video.getAttribute("src") === src && !video.error) return;      // one that failed is tried again
  video.pause();
  video.addEventListener("loadedmetadata", () => { video.currentTime = Math.min(at, Math.max(0, video.duration - 0.05)); }, { once: true });
  video.src = src;
}
/* Put the right pictures on screen. */
function load(at = v.currentTime) {
  setSource(v, words?.under ? url("version", { path: info.path, key: info.history.key, n: words.under }) : source(me()), at);
  if (cmp) setSource(a, url("version", { path: info.path, key: info.history.key, n: cmp.a }), moveTime(ver(cmp.b), ver(cmp.a), at));
  else if (a.hasAttribute("src")) { a.pause(); a.removeAttribute("src"); a.load(); }
  setSound();
}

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
  status(r.count > 1 ? `There are ${r.count} copies of this file. This one is in ${info.folder}` : "");
});

/* ---------- top bar ---------- */
function renderTop() {
  $("rulesBtn").hidden = false; $("rulesBtn").setAttribute("aria-pressed", !!ruling);
  const bad = brokenRules().length;
  $("rulesBtn").replaceChildren("My rules", bad ? el("span", { className: "bad", textContent: `${bad} broken` }) : "");
  const h = info.history, x = me();
  $("name").textContent = h ? h.title : info.name;
  $("nameBtn").title = info.path;
  $("mode").hidden = all().length < 2;
  $("mWatch").setAttribute("aria-pressed", !cmp); $("mCompare").setAttribute("aria-pressed", !!cmp);
  $("saveVersionBtn").hidden = !!x;
}
function renderMenu() {
  $("menu").replaceChildren(el("p", { textContent: "Videos in this folder" }), ...info.videos.map(f => {
    const b = el("button", { textContent: f.name, onclick: () => { menu(false); openPath(f.path); } },
      f.notes ? el("small", { textContent: f.open ? count(f.open, "open note") : `${count(f.notes, "note")}, all done` }) : null);
    b.setAttribute("aria-current", f.path === info.path);
    return b;
  }), el("hr"), el("button", { textContent: "Open another video… (Ctrl+O)", onclick: () => { menu(false); pick(); } }),
    el("p", { textContent: `Folder: ${info.folder}` }));
}
function menu(open) { if (open) renderMenu(); $("menu").hidden = !open; $("nameBtn").setAttribute("aria-expanded", open); }
$("nameBtn").onclick = () => menu($("menu").hidden);
addEventListener("pointerdown", e => { if (!$("nameWrap").contains(e.target)) menu(false); });
$("nameWrap").addEventListener("keydown", e => { if (e.key === "Escape") { menu(false); $("nameBtn").focus(); } });
$("nameWrap").addEventListener("focusout", e => { if (e.relatedTarget && !$("nameWrap").contains(e.relatedTarget)) menu(false); });
function togglePanels() {
  const on = document.body.classList.toggle("focus");
  $("focusBtn").setAttribute("aria-pressed", on); $("focusBtn").textContent = on ? "Show panels (F)" : "Hide panels (F)";
}
$("focusBtn").onclick = togglePanels;

/* ---------- drawing the page ---------- */
function render() {
  $("quick").hidden = !info.tools || !canWrite();
  $("cutBtn").setAttribute("aria-pressed", !!quiet);
  $("captionBtn").hidden = !info.captions; $("captionBtn").setAttribute("aria-pressed", !!words); $("captionBtn").lastChild.textContent = info.history?.captioned?.exact ? "Correct captions" : "Automatic captions";
  renderTop(); renderTree(); renderCompare(); renderStrip(); renderStory(); renderTray(); showInk(); showPlaces(); askRules(); askChecks();
}

/* The tree: newest on top. The line of the newest version is the trunk; what was left behind when going back, and separate
   videos started from a version, sit on branches to the right. */
function renderTree() {
  const h = info.history, find = $("search").value.trim().toLowerCase(), past = all(), lane = new Map(), now = me();
  for (const x of [...past].reverse()) if (!lane.has(x)) { const free = lane.size ? Math.max(...lane.values()) + 1 : 0; for (const y of chain(x)) { if (lane.has(y)) break; lane.set(y, free); } }
  const rows = [], beside = Math.max(0, ...lane.values()) + 1;      // clear of every line that passes by
  if (isNew()) rows.push({ x: 0, from: null, id: "now", on: !now, name: "Original (V1)", text: info.name, small: "Kept automatically at your first edit", click: () => watch(null) });
  else if (!ver(h?.current)) rows.push({ x: 0, from: lastSaved(), id: "now", on: !now, name: "Not saved", text: lastSaved() ? `Changed since V${lastSaved().number}` : "Changed before a copy was kept", small: "Press “Save as version” to keep it", click: () => watch(null) });
  for (const x of [...past].reverse()) {
    for (const f of h.forks.filter(f => f.number === x.number).reverse()) rows.push({ x: beside, from: x, id: f.id, apart: true, gone: f.missing || !f.video, name: "Branch", text: f.title,
      small: f.missing ? "Its folder can't be found" : f.video ? "Separate video, opens on click" : "Its video file is gone", click: f.video ? () => openPath(f.video) : null });
    rows.push({ x: lane.get(x), from: parent(x), id: x, on: x === now, version: x, name: named(x), text: told(x),
      small: [x.duration ? short(x.duration) : null, size(x.size)].filter(Boolean).join(", "), click: () => cmp ? compareWith(x) : watch(x) });
  }
  if (h?.origin) rows.push({ x: 0, from: null, id: "origin", apart: true, gone: !h.origin.video, name: "From", text: `${h.origin.title} V${h.origin.number}`, small: h.origin.video ? "The original, opens on click" : "The original can't be found", click: h.origin.video ? () => openPath(h.origin.video) : null });
  if (h?.origin && past.length) rows.find(r => r.id === past[0]).from = "origin";
  const text = r => r.version ? [r.name, "V" + r.version.number, r.version.summary, ...r.version.prompts, ...r.version.changes, r.version.why, ...r.version.resolved.map(n => n.text)].join("\n") : r.name + " " + r.text;
  const seen = rows.filter(r => !find || text(r).toLowerCase().includes(find));
  const at = r => 13 + Math.min(r.x, 4) * 16, spots = new Map();
  const cards = seen.map(r => {
    const b = el("button", { className: "ver" + (r.apart ? " apart" : "") + (r.gone ? " gone" : ""), disabled: !r.click, title: r.text || r.name, onclick: r.click },
      r.version ? el("span", { className: "th" }, r.version.thumb ? el("img", { alt: "", src: url("thumb", { path: info.path, key: h.key, n: r.version.number }) }) : null) : null,
      el("span", { className: "ttl" }, el("b", { textContent: r.name }), r.text), el("small", { textContent: r.small }),
      r.version?.mark ? el("span", { className: "badge " + r.version.mark, textContent: r.version.mark === "best" ? "Best so far" : "Didn't work" }) : null, broke(r.version));
    b.setAttribute("aria-current", !!r.on);
    b.style.marginLeft = at(r) + 13 + "px"; b.style.width = `calc(100% - ${at(r) + 13}px)`;
    spots.set(r.id, b);
    return b;
  });
  const art = svg("svg", {});
  $("tree").replaceChildren(art, ...cards, ...(seen.length ? [] : [el("p", { textContent: "No request matches that." })]));
  const y = r => spots.get(r.id).offsetTop + (r.version ? 44 : 20), byId = new Map(seen.map(r => [r.id, r]));
  for (const r of seen) {
    const p = byId.get(r.from);
    if (!p) continue;
    const X = at(r), P = at(p), Y = y(p);
    art.append(svg("path", { d: `M${X} ${y(r)}V${X === P ? Y : Y - 34}` + (X === P ? "" : `C${X} ${Y - 12} ${P} ${Y - 22} ${P} ${Y}`), class: (r.apart || p.apart ? "apart" : "") + (r.gone || p.gone ? " gone" : "") }));
  }
  for (const r of seen) art.append(svg("circle", { cx: at(r), cy: y(r), r: 6, class: (r.on ? "on" : "") + (r.gone ? " gone" : "") }));
  art.setAttribute("width", 100); art.setAttribute("height", $("tree").scrollHeight);
  $("search").hidden = past.length < 2;
  $("stored").textContent = info.stored ? `Versions in this folder use ${size(info.stored)} on your disk` : "";
  $("stored").hidden = !info.stored;
  makeThumbs();
}
$("search").oninput = renderTree;

/* Small pictures of the versions, taken from the videos themselves, one at a time and only once. */
const noThumb = new Set();
let thumbing = false;
async function makeThumbs() {
  if (thumbing) return;
  thumbing = true;
  try {
    for (;;) {
      const h = info.history, path = info.path, x = h && [...h.versions].reverse().find(x => !x.thumb && !noThumb.has(x.sha256));
      if (!x) break;
      noThumb.add(x.sha256);
      const frame = await thumbnail(url("version", { path, key: h.key, n: x.number }));
      if (!frame) continue;
      await call("api/version/thumb", { path }, { key: h.key, number: x.number, frame });
      for (const y of all()) if (y.sha256 === x.sha256) y.thumb = true;
      renderTree();
    }
  } catch { /* a missing picture is only a missing picture */ }
  thumbing = false;
}
async function thumbnail(src) {
  const t = el("video", { muted: true, preload: "auto" });
  const next = name => new Promise((ok, no) => { t.addEventListener(name, ok, { once: true }); t.addEventListener("error", no, { once: true }); setTimeout(no, 15000); });
  try {
    let ready = next("loadeddata"); t.src = src; await ready;
    ready = next("seeked"); t.currentTime = Math.min(t.duration * 0.25, 10); await ready;
    const c = el("canvas", { width: Math.max(1, Math.round(144 * t.videoWidth / t.videoHeight)), height: 144 });
    c.getContext("2d").drawImage(t, 0, 0, c.width, c.height);
    return c.toDataURL("image/jpeg", 0.8).split(",")[1];
  } catch { return null; }
  finally { t.removeAttribute("src"); t.load(); }
}

/* ---------- the strip ---------- */
const length = () => v.duration || me()?.duration || 0;
const share = t => length() ? Math.min(100, Math.max(0, t / length() * 100)) : 0;
function renderStrip() {
  $("labC").textContent = quiet ? "Sound" : words ? "Captions" : "Changed";
  const d = length(), list = changes(), placed = list.filter(e => e.start !== undefined).sort((p, q) => p.start - q.start), wide = $("lane").clientWidth || 600;
  const step = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600].find(s => d / s <= Math.max(3, wide / 70)) || 7200;
  $("ruler").replaceChildren(...Array.from({ length: d ? Math.ceil(d / step) : 0 }, (_, i) => { const m = el("i", { textContent: short(i * step) }); m.style.left = share(i * step) + "%"; return m; }));
  drawRules();
  if (quiet) { drawSound(); return tick(); }
  if (words) { drawCaptions(); return tick(); }
  const many = placed.filter(e => e.by.tool).length > 8;
  const ends = [], least = Math.min(1, (many ? 8 : 92) / wide) * d;      // wide enough to read a word or two
  $("lane").replaceChildren(...(d ? placed : []).map(e => {
    const from = Math.min(e.start, Math.max(0, d - least)), to = Math.min(d, Math.max(e.end, from + least));
    let r = ends.findIndex(x => x <= from + 1e-6);
    if (r < 0) r = ends.length;
    ends[r] = to;
    const b = el("button", { className: "chg" + (e.extra ? " new" : e.undo ? " off" : e.shift < 0 ? " cut" : ""), textContent: e.extra ? "Not mentioned" : capital(e.label), title: `${short(e.start)} ${e.label}`, onclick: () => go(e.start) });
    b.dataset.a = e.start; b.dataset.b = e.end;
    b.style.left = share(from) + "%"; b.style.width = `calc(${share(to) - share(from)}% - 2px)`; b.style.top = 3 + r * 29 + "px";
    return b;
  }));
  if (!placed.length) $("lane").append(el("span", { textContent: list.length ? "No times given for these changes" : me() ? "Nothing listed" : isNew() ? "No changes yet" : "Not saved as a version yet" }));
  const tall = Math.max(1, ends.length) * 29 + 3;
  $("lane").style.height = tall + "px"; $("labC").style.height = Math.min(tall, 119) + "px";
  $("pins").replaceChildren(...(d ? myNotes() : []).map((n, i) => {
    const b = el("button", { className: "pin" + (n.done ? " done" : ""), textContent: i + 1, title: n.text, onclick: () => showNote(n) });
    b.ariaLabel = `Note ${i + 1} at ${fmt(n.at)}: ${n.text}`;
    b.style.left = `clamp(13px, ${share(n.at)}%, calc(100% - 13px))`;
    return b;
  }));
  tick();
}
let scrubbing = false;
const scrub = e => { const r = $("rows").getBoundingClientRect(); if (length()) seek((e.clientX - r.left) / r.width * length()); };
$("rows").onpointerdown = e => { if (e.button || e.target.closest("button")) return; scrubbing = true; $("rows").setPointerCapture(e.pointerId); scrub(e); };
$("rows").onpointermove = e => { if (scrubbing) scrub(e); };
$("rows").onpointerup = $("rows").onpointercancel = () => { scrubbing = false; };
let stripWidth = 0;
new ResizeObserver(() => { if (info && $("rows").clientWidth !== stripWidth) { stripWidth = $("rows").clientWidth; renderStrip(); } }).observe($("rows"));

/* ---------- the story: what was asked, what changed, what is still open ---------- */
function changeRow(e) {
  if (cmp || e.by.tool) return changeLine(e);
  if (e.extra) return el("div", { className: "cr" }, changeLine(e), el("button", { className: "u", textContent: "Look", title: "Compare this moment with the version before", ariaLabel: `Look: ${e.label} at ${short(e.start ?? 0)}`, onclick: () => look(e) }));
  if (!canWrite()) return changeLine(e);
  const b = el("button", { className: "u", textContent: e.undo ? "Keep it" : "Undo", title: e.undo ? "" : "Asks your assistant to undo only this change", onclick: () => setMark(e.by, { undo: e.undo ? e.by.undo.filter(i => i !== e.i) : [...e.by.undo, e.i] }) });
  b.ariaLabel = `${b.textContent}: ${e.label}`;
  return el("div", { className: "cr" + (e.undo ? " off" : "") }, changeLine(e), b);
}
/* Changes from the versions this one was built on. The wish to undo one is kept with this version, so it ends with the next one. */
function earlierChanges() {
  const x = me();
  if (!x || !canWrite()) return [];
  const line = chain(x), has = (y, n, i) => y.earlier.some(([p, q]) => p === n && q === i);
  return line.slice(1).filter(y => !y.tool).flatMap(y => y.edits.map((e, i) => {
    const asked = line.slice(1).find(z => z === y ? z.undo.includes(i) : has(z, y.number, i));
    return { ...e, by: y, i, undo: has(x, y.number, i), asked: asked?.number, ...(e.start === undefined ? {} : { start: moveTime(y, x, e.start), end: moveTime(y, x, e.end) }) };
  }));
}
function earlierRow(e) {
  const x = me(), b = el("button", { className: "u", textContent: e.undo ? "Keep it" : "Undo", title: e.undo ? "" : "Asks your assistant to undo only this change and keep what came after it",
    onclick: () => setMark(x, { earlier: e.undo ? x.earlier.filter(([n, i]) => n !== e.by.number || i !== e.i) : [...x.earlier, [e.by.number, e.i]] }) });
  b.ariaLabel = `${b.textContent}: ${e.label}, from V${e.by.number}`;
  return el("div", { className: "cr" + (e.undo ? " off" : "") }, changeLine(e), b);
}
/* What you think of a version: the best so far, or what didn't work and why. Clicking again takes it back. */
async function setMark(x, change) {
  try { info = await act("api/version/mark", { key: info.history.key, number: x.number, mark: x.mark, why: x.why, undo: x.undo, earlier: x.earlier, ...change }); if (old) old = ver(old.number); render(); return true; }
  catch (e) { status("Couldn't save: " + e.message); return false; }
}
function verdict(x) {
  const one = (mark, text) => { const b = line(text, async () => { if (await setMark(x, { mark: x.mark === mark ? null : mark }) && mark === "bad") $("why")?.focus(); }); b.setAttribute("aria-pressed", x.mark === mark); return b; };
  const why = x.mark === "bad" ? el("input", { id: "why", type: "text", maxLength: 300, value: x.why, placeholder: "Why not? Your assistant will be told.", ariaLabel: "Why it didn't work", onchange: e => setMark(x, { why: e.target.value }) }) : null;
  if (why) why.onkeydown = e => { if (e.key === "Enter") why.blur(); };
  return [el("div", { className: "acts verdict" }, one("best", "Best so far"), one("bad", "Didn't work"), x !== all().at(-1) || !x.live ? line("Bring it back", () => bringBack(x)) : null), why];
}
function changeLine(e) {
  const fix = fixedNote(e), extra = [finding(e), fix ? el("small", { textContent: "Fixes your note: " + fix.text }) : null, cmp || e.by !== me() ? el("small", { textContent: "Changed in V" + e.by.number }) : null,
    e.asked ? el("small", { textContent: `You asked to undo this on V${e.asked}` }) : null];
  if (e.start === undefined) return el("div", { className: "row still" }, el("time", { textContent: "–", title: "No time given" }), el("span", {}, capital(e.label), e.extra ? null : el("small", { textContent: "No time given" }), ...extra.filter(Boolean)));
  const b = el("button", { className: "row" + (e.shift < 0 ? " cutr" : ""), onclick: () => go(e.start) }, el("time", { textContent: short(e.start) }), el("span", {}, capital(e.label), ...extra.filter(Boolean)));
  b.dataset.a = e.start; b.dataset.b = e.end;
  return b;
}
const noteAct2 = (n, what, body = {}) => noteAct(what, { id: n.id, on: inFolder() + n.file, ...body });
function noteRow(n) {
  const on = sel === n.id, state = n.done ? (n.fixedIn ? `Fixed in V${n.fixedIn}` : "Done") : (n.own ? "Open" : `Still open from V${n.version}, written at ${fmt(n.seconds)}`) + (n.drawing ? ", with a drawing" : "");
  const row = el("button", { className: "row n" + (on ? " on" : ""), onclick: () => showNote(n) }, el("time", { textContent: short(n.at) }), el("span", {}, n.text, el("small", { textContent: state })));
  if (!on) return [row];
  const still = n.frame && (!n.own || n.drawing) ? el("img", { src: url("still", { path: inFolder() + n.file, file: n.frame }), alt: `The picture when this note was written, at ${fmt(n.seconds)}`, onerror() { this.remove(); } }) : null;
  return [row, el("div", { className: "more" }, still, el("div", { className: "acts" },
    line(n.done ? "Reopen" : "Mark as fixed", () => noteAct2(n, "update", { done: !n.done })),
    line("Edit", () => { const t = prompt(`Edit the note at ${fmt(n.seconds)}`, n.text); if (t?.trim()) noteAct2(n, "update", { text: t }); }),
    line("Delete", () => { if (confirm(`Delete the note at ${fmt(n.seconds)}?`)) noteAct2(n, "delete"); })))];
}
/* For a person, such as a client or an editor: no folders, ids or commands. */
function noteList(notes) {
  const x = me(), one = n => `${fmt(n.at)}  ${n.text.replace(/\s*\n+\s*/g, " ")}${n.drawing ? " (I also drew on the picture here)" : ""}`, open = notes.filter(n => !n.done), done = notes.filter(n => n.done);
  return [`Notes on ${info.name}${x ? ` (V${x.number})` : ""}`, ...(open.length ? ["", ...open.map(one)] : []), ...(done.length ? ["", "Already done:", ...done.map(one)] : [])].join("\n");
}
function renderStory() {
  const x = me(), h = info.history, list = changes(), notes = myNotes(), out = [];
  const head = t => out.push(el("h3", { textContent: t }));
  if (quiet) return $("story").replaceChildren(...silenceStory());
  if (words) { if (!$("story").contains(document.activeElement?.closest?.(".say"))) $("story").replaceChildren(...wordsStory()); return; }      // not while someone is typing there
  if (ruling) return $("story").replaceChildren(...rulesStory());
  if (cmp) {
    const o = ver(cmp.a), left = between(o, x).up, diff = x.duration && o.duration ? Math.round((x.duration - o.duration) * 10) / 10 : null;
    out.push(el("h2", { textContent: `${named(o)} to ${named(x)}` }), el("p", { className: "meta", textContent: count(list.filter(e => !e.extra).length, "change") + (diff === null ? "" : diff ? `, ${count(Math.abs(diff), "second")} ${diff < 0 ? "shorter" : "longer"}` : ", same length") }));
    out.push(el("div", { className: "acts" }, line("Bring back V" + o.number, () => bringBack(o))));
    if (left.length) out.push(el("p", { className: "meta", textContent: `V${x.number} doesn't build on ${left.map(y => "V" + y.number).reverse().join(", ")}, so those changes aren't in it.` }));
  } else if (x) {
    out.push(el("h2", { textContent: titled(x) }), el("p", { className: "meta", textContent: when(x.saved) + (x.madeBy ? `, by ${x.madeBy}` : ""), title: x.file }));
    if (x.kind === "fork") out.push(el("p", { className: "meta", textContent: `Started from ${x.from.title} V${x.from.number}. The original isn't affected by changes here.` }));
    out.push(...verdict(x), ...ruleAnswers(x));
  } else {
    out.push(el("h2", { textContent: info.name }), el("p", { className: "meta", textContent: near() ? `This file changed since it was saved as V${near().number}.` : isNew() ? "Original (V1). There is no copy yet. Cutwillow makes one by itself at your first edit, or when you copy a request for your assistant." : "Another program changed this file before Cutwillow made a copy, so the earlier one isn't here. Save it as a version to keep it as it is now." }));
  }
  for (const y of cmp ? [ver(cmp.a), ...between(ver(cmp.a), x).down] : x ? [x] : []) {
    if (y.prompts.length) head(cmp ? `You asked for V${y.number}` : "You asked");
    out.push(...y.prompts.map(p => el("p", { className: "ask", textContent: p })));
  }
  const busy = (cmp ? between(ver(cmp.a), x).down : x ? [x] : []).map(y => checks.get(checkId(y))), more = busy.reduce((s, c) => s + (c?.more || 0), 0);
  if (!cmp && x?.tool && list.length > 8) out.push(el("h3", { textContent: "What changed" }), el("details", {}, el("summary", { textContent: `See all ${list.length} cuts` }), ...list.map(changeRow)));
  else if (list.length) { head("What changed"); out.push(...list.filter(e => e.start === undefined).map(changeRow), ...list.filter(e => e.start !== undefined).sort((p, q) => p.start - q.start).map(changeRow)); }
  const before = earlierChanges();
  if (before.length) out.push(el("details", { id: "earlier", open: $("earlier")?.open || before.some(e => e.undo) }, el("summary", { textContent: `Changes from earlier versions (${before.length})` }), ...before.map(earlierRow)));
  if (busy.some(c => c?.state === "working")) out.push(el("p", { className: "meta", role: "status", textContent: "Checking this list against the video. A long video takes a few minutes; you can keep working." }));
  else if (busy.some(c => c?.state === "failed")) out.push(el("p", { className: "meta", textContent: busy.find(c => c?.state === "failed").why }));
  if (more) out.push(el("p", { className: "meta", textContent: `And ${more} more places that weren't mentioned.` }));
  if (!cmp && x) {
    const rest = x.resolved.filter(n => !x.edits.some(e => e.note === n.id));
    if (rest.length) { head("Notes this version fixed"); out.push(...rest.map(n => el("div", { className: "row still n" }, el("time", { textContent: short(n.seconds || 0), title: "The time in the earlier version" }), el("span", { textContent: n.text })))); }
  }
  out.push(el("div", { className: "headed" }, el("h3", { textContent: "Your notes" }), notes.length && !info.notesDamaged ? line("Copy notes", () => copy(noteList(notes), "Your notes are copied. Paste them into a message."), { title: "A simple list to send to someone else" }) : ""));
  if (info.notesDamaged) out.push(el("p", { className: "error", textContent: `The notes file for this video can't be read. It is still in ${info.notesFolder}. If you add a note, Cutwillow keeps the unreadable file under a new name.` }));
  else if (!notes.length) out.push(el("p", { className: "meta", textContent: canWrite() ? "None yet. Pause where something looks wrong and press N." : "None." }));
  out.push(...notes.flatMap(noteRow));
  if (!cmp && x) {
    if (x.made) { head("How it was made"); out.push(el("p", { className: "meta", textContent: x.made })); }
    if (x.project) {
      const d = Object.entries(x.project.diff), left = x.project.leftOut;
      head("Project files");
      out.push(el("p", { className: "meta", textContent: files(x.project.files) + " kept" + (d.length ? ": " + d.map(([k, y]) => `${y.count} ${k}`).join(", ") : ""), title: d.flatMap(([k, y]) => y.paths.map(p => `${k}: ${p}`)).join("\n") }));
      if (left.length) out.push(el("p", { className: "meta", textContent: "Left out: " + left.slice(0, 3).map(y => `${y.path} (${y.why})`).join(", ") + (left.length > 3 ? ` and ${left.length - 3} more` : "") }));
    }
    const end = el("div", { className: "acts" }, line("New branch from here", () => askFork(x), { title: "Starts a separate video from this version" }), line("Use as template", () => openLibrary(x)),
      x.prompts.length ? line("Copy its request", () => copy(x.prompts.join("\n"), "Request copied.")) : null,
      x.replaced ? line("Get the replaced files", () => rescue(x), { title: "Project files that weren't in any version when this one was brought back" }) : null);
    end.style.marginTop = "18px";
    out.push(end);
  }
  $("story").replaceChildren(...out.filter(Boolean));
}

/* ---------- the request for the assistant ---------- */
const undone = () => cmp ? [] : [...changes(), ...earlierChanges()].filter(e => e.undo);
function message() {
  const open = openNotes(), h = info.history, x = me(), failed = all().filter(y => y.mark === "bad" && y.why && y !== x);
  return `Please make a new version of "${info.name}" in "${info.folder}"${x ? ` (V${x.number} of ${h.title})` : ""}.
${open.length ? `Apply ${open.length === 1 ? "this open note" : `these ${open.length} open notes`}. Stills are in "${info.notesFolder}".\n` : ""}${open.map(n => `- ${fmt(n.at)} (note ${n.id}): ${n.text.replace(/\s*\n+\s*/g, " ")}${n.own ? "" : ` (written on V${n.version} at ${fmt(n.seconds)})`}${n.drawing ? " (I drew on the still to show where)" : ""}\n`).join("")}${undone().map(e => `- Undo only this change: ${e.text}${e.by === x ? "" : ` (from V${e.by.number}, with the time it had there)`}\n`).join("")}${brokenRules().map(r => `- Put this right, V${x.number} broke my rule: ${r.title}${r.small ? ` (${r.small.charAt(0).toLowerCase() + r.small.slice(1)})` : ""}\n`).join("")}${undone().length ? "Keep every other edit, also later ones, and move them with the video. Captions must stay on their words, and a part that comes back needs captions too if the rest has them.\n" : ""}Keep everything else exactly as it is.
${(h?.takenOut || []).map(t => `${t.base ? `V${t.number} was made from V${t.base}, so the edits of the versions between them aren't in it. Use the project files that were saved with V${t.base}.\n` : ""}V${t.number} is V${t.from} ${!t.cuts ? "with captions put on by Cutwillow, and they must stay. Work from this file, or put the same words on again after rendering; the guide below says how to print them" : `with silences cut by Cutwillow, and they must stay out. Work from this file, or cut these parts of V${t.from} again after rendering: ${t.cuts.map(([p, q]) => `${fmt(p)}-${fmt(q)}`).join(", ")}`}\n`).join("")}${failed.map(y => `Don't repeat what failed in V${y.number}: ${y.why}\n`).join("")}${holding().length ? `\nMy rules, for every version:\n${holding().map(r => `- ${r.ask}\n`).join("")}` : ""}
Render to a new file in the same folder and don't overwrite the original. Then keep it as a version with Cutwillow.
Run this first for the exact commands (in PowerShell, put & in front): ${info.command} guide
${h ? `This video's history key is "${h.key}".` : "This video has no history yet, so save the original first with --new."}`;
}
function renderTray() {
  const n = openNotes().length, u = undone().length, x = me(), k = brokenRules().length;
  $("compose").hidden = pendingAt === null; $("request").hidden = pendingAt !== null;
  if (quiet && pendingAt === null) return void $("request").replaceChildren(...silenceTray());
  if (words && pendingAt === null) return void $("request").replaceChildren(...wordsTray());
  if (ruling && pendingAt === null) return void $("request").replaceChildren(...rulesTray());
  if (old) return void $("request").replaceChildren(el("p", { textContent: `V${x.number} is only in the history now. Bring it back to write notes on it or work from it.` }), el("button", { className: "gold wide", textContent: "Bring back V" + x.number, onclick: () => bringBack(x) }));
  if (cmp) return void $("request").replaceChildren(el("p", { textContent: `Press N to write a note on V${x.number} at this moment.` }));
  if (info.sameAs && !separate.has(info.path)) return void $("request").replaceChildren(...sameTray());
  const next = el("b", { textContent: "Next: " });
  if (!n && !u && !k && !x && !isNew()) return void $("request").replaceChildren(el("p", {}, next, "save this video as a version, so you can always come back to it."), el("button", { className: "gold wide", textContent: "Save as version", onclick: () => $("saveVersionBtn").click() }));
  if (!n && !u && !k) return void $("request").replaceChildren(el("p", {}, next, "play the video. Where something looks wrong, press N and say what to change."));
  const opened = $("request").querySelector("details")?.open;
  $("request").replaceChildren(el("p", {}, el("b", { textContent: [n && count(n, "open note"), u && `${count(u, "change")} to undo`, k && `${count(k, "broken rule")} to put right`].filter(Boolean).join(", ").replace(/, ([^,]*)$/, " and $1") }), " will go into the next version. Paste the message into your assistant, such as Claude Code."),
    ...x && x !== all().at(-1) ? [el("p", { className: "meta", textContent: `This starts from V${x.number}. Changes made after it won't be included. To keep them, open V${all().at(-1).number} and ask there.` })] : [],
    follows(nextOf.get(info.path) || "", key => nextOf.set(info.path, key)) || "",
    el("button", { className: "gold wide", textContent: "Copy request for your assistant", onclick: copyRequest }),
    el("details", { open: !!opened }, el("summary", { textContent: "See the message" }), el("pre", { textContent: message() })));
}
/* The same video again, under another name in this folder. */
function sameTray() {
  const { title, number, name, video } = info.sameAs, apart = line("Keep as a separate video", () => { separate.add(info.path); renderTray(); });
  return [el("p", {}, el("b", { textContent: `This is the same video as ${title}, V${number}.` }), video ? " Open that one to go on with its versions." : ` Its versions are still here, but "${name}" isn't. To go on with them, give this file that name again.`),
    video ? el("button", { className: "gold wide", textContent: "Open that one", onclick: () => openPath(video) }) : "", el("div", { className: "acts" }, apart)];
}
/* In a folder with other videos, only the person knows whether a new file is the next version of one of them. */
function follows(value, pick) {
  if (info.history || !info.histories.length) return null;
  const into = el("select", { ariaLabel: "This video is", onchange: () => pick(into.value) },
    el("option", { value: "", textContent: "a separate video" }), ...info.histories.map(h => el("option", { value: h.key, textContent: `the next version of ${h.title}` })));
  into.value = value;
  return el("label", { className: "into" }, "This video is ", into);
}
/* From here on an assistant works on the file, so it is kept before the message is handed over. */
async function copyRequest() {
  const done = "Request copied. Paste it into your assistant (Ctrl+V).";
  if (info.history) return copy(message(), done);
  const path = info.path, into = nextOf.get(path) || null, safe = done + (isNew() && !into ? " Your original is safe." : " This video is kept as it is now.");
  status("Keeping a copy of your video first…");
  const text = act("api/version/keep", { into }).then(d => {
    if (info.path !== path) throw new Error("another video was opened.");
    info = d; render();
    return message();
  });
  text.catch(() => {});
  try {      // copying is only allowed right after a click, and a big video takes longer, so the clipboard gets the promise
    await navigator.clipboard.write([new ClipboardItem({ "text/plain": text.then(t => new Blob([t], { type: "text/plain" })) })]);
    status(safe);
  } catch {
    try { await copy(await text, safe); } catch (e) { status("Nothing was copied: " + e.message); }
  }
}
async function copy(text, msg) {
  try { await navigator.clipboard.writeText(text); status(msg); } catch { prompt("Copy this:", text); }
}

/* ---------- player ---------- */
const PLAY = "M5 2.5v15l12-7.5z", PAUSE = "M5 3h4v14H5zM11 3h4v14h-4z";
function tick() {
  showPlaces(); showCaption();
  $("time").firstChild.textContent = fmt(v.currentTime); $("time").lastChild.textContent = " / " + fmt(v.duration);
  $("head").style.left = share(v.currentTime) + "%";
  for (const e of document.querySelectorAll("[data-a]")) e.classList.toggle("on", !e.classList.contains("cut") && !e.classList.contains("cutr") && v.currentTime >= +e.dataset.a - 0.02 && v.currentTime < Math.max(+e.dataset.b, +e.dataset.a + 0.4));
}
function run() {      // while playing: a smooth playhead, and the older picture kept in step
  if (v.paused) return;
  skipSilence();
  if (words?.until && v.currentTime >= words.until - 0.02) { words.until = 0; v.pause(); }
  tick(); if (cmp) follow();
  requestAnimationFrame(run);
}
v.addEventListener("play", () => { $("playIcon").setAttribute("d", PAUSE); $("playText").textContent = "Pause"; follow(); requestAnimationFrame(run); });
v.addEventListener("pause", () => { $("playIcon").setAttribute("d", PLAY); $("playText").textContent = "Play"; follow(); });
for (const x of ["timeupdate", "seeked"]) v.addEventListener(x, () => { tick(); follow(); });
v.addEventListener("loadedmetadata", () => { fit(); renderStrip(); showDrift(); });
a.addEventListener("loadedmetadata", () => { fit(); showDrift(); follow(); });
v.addEventListener("error", () => { if (v.getAttribute("src")) status("This video can't play here (unusual format). MP4 files work best."); });
a.addEventListener("error", () => { if (a.getAttribute("src")) status("The older version can't play here (unusual format)."); });
$("playIcon").setAttribute("d", PLAY);

function seek(t) { v.currentTime = Math.min(v.duration || 0, Math.max(0, t)); }
function go(t) { v.pause(); seek(t + 0.02); }      // just inside the moment, not on the edge of the frame before
const jump = s => seek(v.currentTime + s);
/* Land in the middle of a frame: exactly on its edge, the player can still show the one before. */
const step = n => { v.pause(); jump((Math.floor(v.currentTime * fps + 0.01) + n + 0.5) / fps - v.currentTime); };
const toggle = () => { if (v.paused) v.play().catch(() => {}); else v.pause(); };
$("playBtn").onclick = toggle;
$("prevBtn").onclick = () => step(-1);
$("nextBtn").onclick = () => step(1);
$("slow").onclick = () => {
  const rates = [1, 0.5, 0.25, 1.5, 2];
  v.playbackRate = v.defaultPlaybackRate = rates[(rates.indexOf(v.playbackRate) + 1) % rates.length];
  $("slow").textContent = "Speed " + v.playbackRate + "×";
};
let sound = "v";      // which picture is heard: "v", "a" (the older one) or "" for none
function setSound() {
  if (!cmp && sound === "a") sound = "v";
  v.muted = sound !== "v"; a.muted = sound !== "a";
  $("soundBtn").textContent = !sound ? "Sound off" : cmp ? `Sound: ${named(ver(sound === "v" ? cmp.b : cmp.a))}` : "Sound on";
}
function nextSound() { const list = cmp ? ["v", "a", ""] : ["v", ""]; sound = list[(list.indexOf(sound) + 1) % list.length]; setSound(); }
$("soundBtn").onclick = nextSound;
$("screen").onclick = e => { if (e.target.closest("button, input, #ink")) return; if (cmp && how === "flip") flip(); else if (info) toggle(); };
$("screen").ondblclick = e => { if (e.target.closest("button, input, #ink")) return; if (document.fullscreenElement) document.exitFullscreen(); else $("screen").requestFullscreen(); };

/* ---------- compare: in the same window ---------- */
function compareNew(x) { if (parent(x)) { cancelNote(); v.pause(); sel = null; flipped = false; old = null; cmp = { a: parent(x).number, b: x.number }; render(); load(0); } }
function setCompare(on) {
  if (!on) return cmp ? watch(me()) : undefined;
  if (cmp || all().length < 2) return;
  let b = near() || all().at(-1);
  if (!parent(b)) b = all().at(-1);
  cancelNote(); v.pause(); sel = null; flipped = false;
  const at = v.currentTime;
  cmp = { a: parent(b).number, b: b.number };
  render(); load(at);
}
function compareWith(x) { if (x.number !== cmp.a) { cmp.b = x.number; reCompare(); } }
function reCompare() {
  if (cmp.a === cmp.b) cmp.a = (parent(ver(cmp.b)) || all().find(x => x.number !== cmp.b)).number;
  v.pause(); render(); load();
}
function renderCompare() {
  $("cmpbar").hidden = !cmp;
  document.body.classList.toggle("two", !!cmp && how === "side");
  $("picA").hidden = !cmp || (how === "flip" && !flipped);
  $("slide").hidden = !cmp || how !== "wipe";
  $("tagB").hidden = !cmp && !old;
  $("tagB").textContent = cmp ? named(ver(cmp.b)) : old ? `Watching ${isFirst(old) ? "the original" : named(old)}` : "";
  $("picA").style.clipPath = cmp && how === "wipe" ? `inset(0 ${100 - wipe}% 0 0)` : "";
  $("wipeBar").style.left = wipe + "%";
  fit();
  if (!cmp) return;
  $("tagA").textContent = named(ver(cmp.a));
  for (const [s, n] of [[$("selA"), cmp.a], [$("selB"), cmp.b]]) {
    s.replaceChildren(...[...all()].reverse().map(x => el("option", { value: x.number, textContent: titled(x).slice(0, 80) })));
    s.value = n;
  }
  for (const b of $("how").children) b.setAttribute("aria-pressed", b.dataset.how === how);
  showDrift();
}
/* Each picture gets its own shape side by side; on top of each other they share the newer one's. */
function fit() {
  const shape = x => x.videoWidth ? x.videoWidth / x.videoHeight : 16 / 9;
  for (const p of [$("picB"), $("slide")]) p.style.setProperty("--ar", shape(v));
  $("picA").style.setProperty("--ar", shape(how === "side" ? a : v));
  showInk();
}
const showDrift = () => { $("drift").hidden = !cmp || !drifts(ver(cmp.a), ver(cmp.b)); };
function flip() { if (!cmp) return; how = "flip"; flipped = !flipped; renderCompare(); }
for (const b of $("how").children) b.onclick = () => { if (b.dataset.how === "flip" && how === "flip") return flip(); how = b.dataset.how; flipped = false; renderCompare(); };
$("wipe").oninput = () => { wipe = +$("wipe").value; renderCompare(); };
$("selA").onchange = () => { cmp.a = +$("selA").value; if (cmp.a === cmp.b) cmp.b = all().find(x => x.number !== cmp.a).number; reCompare(); };
$("selB").onchange = () => { cmp.b = +$("selB").value; reCompare(); };
$("mWatch").onclick = () => setCompare(false);
$("mCompare").onclick = () => setCompare(true);

/* Keep the older picture at the moment that matches the newer one. */
function follow() {
  if (!cmp || !a.duration || a.seeking) return;
  const x = ver(cmp.b), y = ver(cmp.a), at = t => moveTime(x, y, t), want = at(v.currentTime), last = Math.max(0, a.duration - 0.05), gap = a.currentTime - want;
  if (v.paused || want >= last || at(v.currentTime + 0.05) === want) {      // stopped, past its end, or something new is playing
    if (!a.paused) a.pause();
    if (Math.abs(a.currentTime - Math.min(want, last)) > 0.01) a.currentTime = Math.min(want, last);
    return;
  }
  if (Math.abs(gap) > 0.25) a.currentTime = want;
  a.playbackRate = v.playbackRate * (Math.abs(gap) > 0.25 ? 1 : 1 - Math.min(0.3, Math.max(-0.3, gap * 4)));      // small drifts are eased out, not jumped
  if (a.paused) a.play().catch(() => {});
}

/* ---------- notes ---------- */
function showNote(n) {
  if (pendingAt !== null && !$("noteText").value.trim() && !shapes.length) cancelNote();
  sel = sel === n.id && Math.abs(v.currentTime - n.at) < 0.05 ? null : n.id;
  v.pause(); seek(n.at);
  renderStory(); showInk();
}
async function startNote() {
  if (!info) return;
  if (cmp) {      // write it on the newer one, at the same moment
    const at = v.currentTime;
    v.pause();
    await watch(me(), at);
    if (!canWrite()) return startNote();      // says why not
    if (v.seeking || v.readyState < 2) await new Promise(r => { v.addEventListener("seeked", r, { once: true }); setTimeout(r, 4000); });
  }
  if (old) return status(`V${old.number} is only in the history now. Bring it back to write notes on it.`);
  v.pause();
  sel = null;
  if (quiet || ruling || words) { quiet = ruling = null; leaveWords(); render(); }
  if (pendingAt === null) pendingAt = v.currentTime;
  else if (!shapes.length) pendingAt = v.currentTime;      // a drawing belongs to the frame it was made on
  $("noteAt").textContent = fmt(pendingAt);
  renderTray();
  if (!tool) setTool(lastTool);
  $("noteText").focus({ preventScroll: true });
}
function cancelNote() { quiet = ruling = null; leaveWords(); stopTalk(false); pendingAt = null; $("noteText").value = ""; shapes = []; setTool(null); if (info) renderTray(); }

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
  if (talk) await stopTalk();      // still listening or writing it down: that belongs in the note too
  const text = $("noteText").value.trim() || (shapes.length ? "See the drawing." : "");
  if (!canWrite() || pendingAt === null || savingNote) return;
  if (!text) { $("noteText").focus(); return status("Write what should change, then save."); }
  savingNote = true;
  try {
    const at = pendingAt;
    v.pause();
    if (Math.abs(v.currentTime - at) > 0.02) { const done = new Promise(r => v.addEventListener("seeked", r, { once: true })); v.currentTime = at; await done; }
    if (await noteAct("add", { text, seconds: at, duration: v.duration || null, frame: await grabFrame(), drawing: shapes })) { cancelNote(); status("Note saved."); }
  } finally { savingNote = false; }
}
/* Talk instead of typing. The helper turns the recording into words on this computer. */
let talk = null, canTalk = false;      // talk: the recording being made or written down
const talkLook = (text, on = false, busy = false) => { $("talkText").textContent = text; $("talkBtn").classList.toggle("on", on); $("talkBtn").disabled = busy; $("talkLevel").style.transform = "scaleX(0)"; };
async function startTalk() {
  if (!canTalk || talk) return;
  if (pendingAt === null) await startNote();
  if (pendingAt === null) return;
  const mine = talk = { bits: [] };
  talkLook("Getting the microphone…", false, true);
  try { mine.mic = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } }); }
  catch (e) {
    if (talk !== mine) return;
    talk = null; talkLook("Talk"); $("noteText").focus();
    return status(e.name === "NotFoundError" ? "No microphone was found. Plug one in, or type your note."
      : e.name === "NotAllowedError" ? "The microphone is blocked. Allow it for this window, and check Microphone under Privacy in Windows Settings." : "The microphone couldn't be used. Another app may be using it.");
  }
  if (talk !== mine) return mine.mic.getTracks().forEach(t => t.stop());      // the note was closed meanwhile
  mine.rec = new MediaRecorder(mine.mic);
  mine.rec.ondataavailable = e => mine.bits.push(e.data);
  mine.ended = new Promise(r => { mine.rec.onstop = r; });
  mine.rec.start();
  mine.sound = new AudioContext();
  const ear = mine.sound.createAnalyser(), wave = new Float32Array(ear.fftSize = 1024);
  mine.sound.createMediaStreamSource(mine.mic).connect(ear);
  talkLook("Listening. Press when you're done", true);
  $("talkBtn").focus({ preventScroll: true });
  mine.look = setInterval(() => { ear.getFloatTimeDomainData(wave); $("talkLevel").style.transform = `scaleX(${Math.min(1, Math.sqrt(wave.reduce((s, x) => s + x * x, 0) / wave.length) * 6)})`; }, 80);
  mine.most = setTimeout(() => stopTalk(), 120000);
}
function stopTalk(keep = true) {
  const mine = talk;
  if (!mine) return;
  if (keep && !mine.rec) return;      // still waiting for the microphone
  if (!keep) { talk = null; talkLook("Talk"); }
  if (mine.done) return mine.done;
  clearInterval(mine.look); clearTimeout(mine.most);
  if (!mine.rec) return;
  if (mine.rec.state !== "inactive") mine.rec.stop();
  mine.mic.getTracks().forEach(t => t.stop());
  mine.sound.close();
  if (keep) return mine.done = writeDown(mine);
}
async function writeDown(mine) {
  talkLook("Writing it down…", false, true);
  try {
    await mine.ended;
    const heard = await new OfflineAudioContext(1, 1, 16000).decodeAudioData(await new Blob(mine.bits).arrayBuffer()), sound = heard.getChannelData(0);
    const pcm = new Uint8Array(Int16Array.from(sound, x => Math.max(-1, Math.min(1, x)) * 32767).buffer);
    let text = "";
    for (let i = 0; i < pcm.length; i += 32768) text += String.fromCharCode(...pcm.subarray(i, i + 32768));
    const { text: said } = await call("api/talk", {}, { sound: btoa(text) });
    if (talk !== mine) return;      // cancelled
    const t = $("noteText");
    if (said) t.value = [t.value.trim(), said].filter(Boolean).join(" ");
    else status("I didn't hear any words. Press Talk and try again.");
  } catch (e) { if (talk === mine) status(e instanceof TypeError || e.name === "EncodingError" ? "Your words couldn't be written down. Try again, or type them." : e.message); }
  finally { if (talk === mine) { talk = null; talkLook("Talk again"); $("noteText").focus(); } }
}
$("talkBtn").onclick = () => talk ? stopTalk() : startTalk();
$("talkHere").onclick = () => startTalk();
call("api/talk").then(r => {
  canTalk = r.ready && !!navigator.mediaDevices && "MediaRecorder" in window;
  $("talkBtn").hidden = $("talkHere").hidden = !canTalk;
  if (canTalk) $("noteText").placeholder = "What should change here? Talk or type.";
}).catch(() => {});

/* Quick words: they add to the note and never replace it. */
$("chips").append(...["A little", "Much", "slower", "faster", "bigger", "smaller", "earlier", "later", "Remove this"].map(w => el("button", { textContent: w, onclick: () => {
  const t = $("noteText"), was = t.value.trim();
  t.value = was ? was + " " + w.toLowerCase() : w[0].toUpperCase() + w.slice(1);
  t.focus();
} })));
$("noteBtn").onclick = startNote;
$("saveNote").onclick = saveNote;
$("cancelNote").onclick = cancelNote;

/* ---------- drawing on the frame ---------- */
const tools = [...$("tools").querySelectorAll("[data-tool]")], ink = $("ink");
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
/* The drawing of the note being written, or of the note that was clicked, and only while its own frame is showing. */
function showInk() {
  const marking = ruling?.add === "logo", writing = pendingAt !== null, n = !writing && sel && info ? myNotes().find(n => n.id === sel && n.own && n.drawing) : null, at = marking ? v.currentTime : writing ? pendingAt : n?.at;
  const list = marking ? [live || ruling.box].filter(Boolean) : writing ? (live ? [...shapes, live] : shapes) : n?.drawing || [];
  ink.hidden = !v.videoWidth || !!cmp || at === undefined || !v.paused || Math.abs(v.currentTime - at) > 0.02 || !(tool || list.length);
  if (marking && v.paused && v.videoWidth) ink.hidden = false;
  ink.classList.toggle("idle", !tool);
  $("tools").hidden = !writing;
  $("undo").disabled = !shapes.length;
  if (ink.hidden) return;
  ink.width = Math.round(ink.clientWidth * devicePixelRatio); ink.height = Math.round(ink.clientHeight * devicePixelRatio);
  paint(ink, list);
}
function setTool(t) {
  tool = t; live = null;
  if (t) lastTool = t;
  for (const x of tools) x.setAttribute("aria-pressed", x.dataset.tool === t);
  showInk();
}
function draw(t) {
  if (!canWrite()) return startNote();      // says why not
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
  if (ruling) { if (Math.min(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)) > 0.01) ruling.box = done; showInk(); return renderTray(); }
  if (Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)) > 0.01) shapes.push(done);      // a plain click isn't a mark
  showInk(); $("noteText").focus();
};
ink.onpointercancel = () => { live = null; showInk(); };
for (const x of ["seeked", "play", "pause", "loadedmetadata"]) v.addEventListener(x, showInk);
new ResizeObserver(showInk).observe(v);

/* ---------- find silences: free, without AI ---------- */
let quiet = null;      // while it is open: { path, heard, longer, keep, cutting, part, skip, until }
const LONGER = [[0.5, "Half a second"], [1, "1 second"], [2, "2 seconds"]];
const pauses = () => (quiet.heard?.pauses || []).filter(([p, q]) => q - p >= quiet.longer);
/* What goes: a little of the pause stays next to the words. At the very start and end there are none on one side. */
function cuts() {
  const stay = quiet.longer < 1 ? 0.15 : 0.25, end = quiet.heard?.duration;
  return pauses().filter(([p]) => !quiet.keep.has(p)).map(([p, q]) => [p ? p + stay : 0, q < end ? q - stay : end]);
}
const drawSilence = () => { renderStrip(); renderStory(); renderTray(); };
function closeSilence() { v.pause(); quiet = null; render(); }
async function findSilences() {
  if (pendingAt !== null && ($("noteText").value.trim() || shapes.length)) return status("Save or cancel your note first.");
  cancelNote(); v.pause(); sel = null;
  const mine = quiet = { path: info.path, stamp: info.stamp, heard: null, longer: 1, keep: new Set(), cutting: false, part: 0, skip: false, until: 0, into: "" };
  render();
  const now = await call("api/silence/cut", { path: mine.path }).catch(() => null);
  if (quiet === mine && now?.state === "working") return followCut(mine);      // it was still cutting
  try {
    for (;;) {
      const r = await call("api/silence", { path: mine.path });
      if (quiet !== mine) return;
      if (r.state !== "working") { mine.heard = r; break; }
      await new Promise(done => setTimeout(done, 400));
    }
  } catch (e) { if (quiet !== mine) return; mine.heard = { why: e.message }; }
  drawSilence(); firstTime("silences");
}
$("cutBtn").onclick = () => quiet ? closeSilence() : findSilences();

function drawSound() {
  const wave = quiet.heard?.wave || [], lane = $("lane");
  lane.style.height = $("labC").style.height = "64px";
  lane.replaceChildren();
  if (!wave.length) { lane.append(el("span", { textContent: quiet.heard || quiet.cutting ? "" : "Listening…" })); return; }
  const s = svg("svg", { viewBox: `0 0 ${wave.length} 100`, preserveAspectRatio: "none", "aria-hidden": "true" });
  s.append(svg("path", { d: wave.map((h, i) => `M${i + 0.5} ${50 - Math.max(1, h * 46)}V${50 + Math.max(1, h * 46)}`).join("") }));
  lane.append(s, ...cuts().map(([p, q]) => {
    const b = el("button", { className: "gap", title: `${fmt(p)} to ${fmt(q)} will be cut`, onclick: () => go(p) });
    b.ariaLabel = b.title; b.style.left = share(p) + "%"; b.style.width = share(q) - share(p) + "%";
    return b;
  }));
}
function silenceStory() {
  const h = quiet.heard, list = h ? pauses() : [], gone = cuts().reduce((s, [p, q]) => s + q - p, 0), free = el("span", { className: "free", textContent: "Free, no AI used" });
  const title = t => el("h2", { textContent: t }), text = t => el("p", { className: "meta", role: "status", textContent: t });
  if (quiet.cutting) return [title("Cutting the silences"), text("Cutwillow is writing the shorter video. A long video takes a while; you can keep working."), free];
  if (!h) return [title("Listening for pauses"), text("A long video can take a minute."), free];
  if (h.why) return [title("Cut silences"), text(h.why)];
  const pick = el("div", { className: "seg", role: "group", ariaLabel: "Look for pauses longer than" }, ...LONGER.map(([n, label]) => {
    const b = el("button", { textContent: label, onclick: () => { quiet.longer = n; quiet.skip = false; v.pause(); drawSilence(); [...$("story").querySelectorAll(".seg button")].find(x => x.textContent === label)?.focus(); } });
    b.setAttribute("aria-pressed", quiet.longer === n);
    return b;
  }));
  return [title(list.length ? `${count(list.length, "silence")} found` : "No long silences"),
    text(!list.length ? "There is no pause this long. Try a shorter one." : gone ? `The video goes from ${short(h.duration)} to ${short(h.duration - gone)}. A little of each pause stays next to the words, so the speech sounds natural.` : "Every pause is kept, so nothing would be cut."),
    free, el("h3", { textContent: "Look for pauses longer than" }), pick, list.length ? el("h3", { textContent: "Untick a pause to keep it" }) : null,
    ...list.map(([p, q]) => {
      const box = el("input", { type: "checkbox", checked: !quiet.keep.has(p), onchange: () => { if (box.checked) quiet.keep.delete(p); else quiet.keep.add(p); const top = $("story").scrollTop; drawSilence(); $("story").scrollTop = top; $("story").querySelector(`[data-at="${p}"]`)?.focus(); } });
      box.dataset.at = p;
      const what = p < 0.05 ? "At the start" : q >= h.duration ? "At the end" : "Pause";
      return el("div", { className: "sil" }, el("label", {}, box, el("time", { textContent: short(p) }), el("span", { textContent: `${what}, ${(q - p).toFixed(1)} seconds` })),
        line("Play", () => { quiet.skip = false; quiet.until = Math.min(h.duration, q + 1); seek(Math.max(0, p - 1)); v.play().catch(() => {}); renderTray(); }, { ariaLabel: `Play the pause at ${short(p)}` }));
    })].filter(Boolean);
}
/* What happens to the versions there are, before a quick edit. It may be made on an older one than the newest. */
const staying = (x, last, what) => x === last ? `${isFirst(x) ? "Your original" : named(x)} stays exactly as it is.`
  : `You are on ${named(x)}. ${what} V${x.number}, and the result is saved as your newest version. All your versions stay as they are.`;
function silenceTray() {
  const x = ver(info.history?.current), last = all().at(-1), n = quiet.heard && !quiet.heard.why ? cuts().length : 0, close = el("button", { textContent: "Cancel", onclick: closeSilence });
  const gold = (text, onclick, off = false) => el("button", { className: "gold wide", textContent: text, onclick, disabled: off });
  if (quiet.cutting) {
    const bar = el("progress", { max: 1, value: quiet.part, ariaLabel: "How much is done" });
    return [el("p", { textContent: "The video you have stays exactly as it is." }), bar, el("div", { className: "acts" }, line("Stop", () => act("api/silence/stop", {}).catch(e => status(e.message))))];
  }
  if (!quiet.heard || quiet.heard.why || !pauses().length) { close.textContent = "Close"; return [el("div", { className: "acts" }, close)]; }
  const listen = line(quiet.skip ? "Stop playing" : "Play it without the silences", () => {
    if (quiet.skip) { quiet.skip = false; v.pause(); } else { quiet.skip = true; quiet.until = 0; seek(0); v.play().catch(() => {}); }
    renderTray();
  }, { disabled: !n });
  const acts = el("div", { className: "acts" }, listen, close);
  const cut = number => gold(`${n === 1 ? "Cut the silence" : "Cut the silences"} and save as V${number}`, cutSilences, !n);
  if (!x) {      // the video as it is now is kept first, by itself
    const into = follows(quiet.into, key => { quiet.into = key; renderTray(); });
    const first = (last?.number || info.histories.find(h => h.key === quiet.into)?.latest || 0) + 1;
    return [into, el("p", { textContent: first === 1 && isNew() ? "Your original is kept first, so you can always go back." : `This video is kept as V${first} first, so you can always go back.` }), cut(first + 1), acts].filter(Boolean);
  }
  return [el("p", { textContent: staying(x, last, "The silences are cut from") }), cut(last.number + 1), acts];
}
function skipSilence() {
  if (!quiet) return;
  if (quiet.until && v.currentTime >= quiet.until) { quiet.until = 0; return v.pause(); }
  const gap = quiet.skip && cuts().find(([p, q]) => v.currentTime >= p && v.currentTime < q - 0.02);
  if (!gap || v.seeking) return;
  if (gap[1] >= v.duration - 0.05) { quiet.skip = false; v.pause(); renderTray(); } else seek(gap[1]);
}
async function cutSilences() {
  const mine = quiet, list = cuts();
  v.pause(); mine.cutting = true; mine.skip = false; mine.part = 0; drawSilence();
  try { await call("api/silence/cut", { path: mine.path }, { cuts: list, longer: mine.longer, into: mine.into || null }); }
  catch (e) { mine.cutting = false; status(e.message); return quiet === mine && drawSilence(); }
  followCut(mine);
}
/* Wait for a video that is being written. -> how it ended */
async function finished(what, path, show) {
  for (let lost = 0;;) {
    await pause(500);
    let r;
    try { r = await call(what, { path }); lost = 0; }
    catch (e) { if (++lost < 10) continue; r = { state: "failed", why: e.message }; }
    if (r.state !== "working") return r;
    show(r.part);
  }
}
async function openMade(video) {
  await openPath(video);
  const x = me(), p = x && parent(x);
  if (p) status(`Saved as V${x.number}. ${isFirst(p) ? "Your original is safe." : `V${p.number} is still there.`}`, { [`Compare with ${isFirst(p) ? "the original" : named(p)}`]: () => compareNew(x) });
}
async function followCut(mine) {
  if (!mine.cutting) { mine.cutting = true; drawSilence(); }
  const r = await finished("api/silence/cut", mine.path, part => { mine.part = part; const bar = quiet === mine && $("request").querySelector("progress"); if (bar) bar.value = part; });
  const here = quiet === mine;
  if (r.state === "done") return here ? openMade(r.video) : undefined;      // elsewhere in the window by now? Then the message about a new version says it.
  if (r.state === "stopped") status("Stopped. No silences were cut."); else status(r.why || "The silences couldn't be cut. Nothing was changed.");
  if (here) { mine.cutting = false; info = await call("api/open", { path: mine.path, refresh: 1 }).catch(() => info); if (quiet !== mine) return; render(); if (mine.heard) drawSilence(); else findSilences(); }
}

/* ---------- captions: written down on this computer, checked by the person, then put on the picture ---------- */
let words = null;      // while it is open: { path, language, said, lines, part, style, tab, detail, chosen, under, adding, until, into, touched, better }
const LANGUAGES = { en: "English", ar: "Arabic", fr: "French", de: "German", id: "Indonesian", pt: "Portuguese", es: "Spanish", tr: "Turkish", ur: "Urdu" };
const drafts = new Map(), draftId = () => info.path + "\n" + info.stamp;      // closed without saving: corrections are still here the next time
const improves = language => language && !["en", "es"].includes(language);      // the larger model is for the others
const drawWords = () => { renderStrip(); renderStory(); renderTray(); showCaption(); };
/* Leave it without a question: what was corrected stays in drafts. */
function leaveWords() {
  if (!words) return;
  const other = words.under;
  words = null; showCaption();
  if (other) load();      // back from the picture without captions
}
function closeWords() {
  if (words.path && !words.said && !words.adding) { act("api/captions/quit", { language: words.language }).catch(() => {}); drafts.delete(words.id); }
  v.pause(); leaveWords(); render();
}
async function openWords() {
  try { await getLooks(); } catch (e) { return status(e.message); }
  if (pendingAt !== null && ($("noteText").value.trim() || shapes.length)) return status("Save or cancel your note first.");
  cancelNote(); v.pause(); sel = null;
  const on = info.history?.captioned, id = draftId(), mine = words = drafts.get(id) || { path: info.path, id, language: "auto", said: null, lines: [], part: 0, style: null, tab: "words", detail: false, chosen: {}, adding: false, until: 0, into: "", touched: false, better: null };
  drafts.set(id, mine);
  mine.until = 0; mine.style ||= { ...looks.last }; mine.tab = "words"; mine.detail = false;
  if (on?.exact && !mine.under) {      // its own captions: correct them, on the picture without them
    const c = ver(on.number).captions;
    Object.assign(mine, { under: on.under, said: {}, language: c.language || "auto", style: c.style || { ...fresh("highlight"), size: c.size, place: c.place || "bottom" }, lines: c.lines.map(x => ({ ...x, heard: wordsOf(x.text), unsure: [] })) });
  }
  render();
  if (mine.under) load();
  if (on && !on.exact) return;
  const now = await call("api/captions/add", { path: mine.path }).catch(() => null);
  if (words !== mine) return;
  if (now?.state === "working") return followWords(mine);      // it was still writing the video
  if (!mine.said) listen(mine); else firstTime("captions");
  call("api/captions/better").then(d => { mine.better = d; if (words !== mine) return; if (d.stage === "downloading") followBetter(mine); else drawWords(); }).catch(() => {});
}
$("captionBtn").onclick = () => words ? closeWords() : openWords();
async function listen(mine) {
  const language = mine.language, still = () => words === mine && mine.language === language;
  Object.assign(mine, { said: null, lines: [], part: 0, touched: false });
  drawWords();
  try {
    for (;;) {
      const r = await call("api/captions", { path: mine.path, language });
      if (!still()) return;
      if (r.state === "done") { mine.said = r; mine.lines = r.lines.map(x => ({ ...x, heard: wordsOf(x.text) })); mine.language = r.language || language; break; }
      if (r.state !== "working") { mine.said = { why: r.why || "Stopped." }; break; }
      mine.part = r.part;
      const bar = $("request").querySelector("progress");
      if (bar) bar.value = r.part;
      await pause(500);
    }
  } catch (e) { if (!still()) return; mine.said = { why: e.message }; }
  drawWords(); firstTime("captions");
}
const captionAt = t => words?.lines.find(x => x.text.trim() && t >= x.start - 0.01 && t < x.end);
/* On the picture, the way the saved video will have it. */
function showCaption() {
  const x = captionAt(v.currentTime), pic = $("picB");
  paintCaption($("caption"), x, v.currentTime, words?.style, pic.clientWidth, pic.clientHeight, { still: v.paused });
}
new ResizeObserver(showCaption).observe($("picB"));
function hear(x) { words.until = x.end; seek(x.start + 0.01); v.play().catch(() => {}); }
function drawCaptions() {
  const lane = $("lane"), d = length();
  lane.style.height = $("labC").style.height = "32px";
  lane.replaceChildren(...(d ? words.lines : []).filter(x => x.text.trim()).map(x => {
    const b = el("button", { className: "chg", textContent: x.text, title: x.text, dir: "auto", onclick: () => { v.pause(); seek(x.start + 0.01); const row = $("story").querySelector(`[data-line="${words.lines.indexOf(x)}"]`); row?.scrollIntoView({ block: "nearest" }); } });
    b.dataset.a = x.start; b.dataset.b = x.end;
    b.style.left = share(x.start) + "%"; b.style.width = `max(3px, calc(${share(x.end) - share(x.start)}% - 2px))`; b.style.top = "3px";
    return b;
  }));
  if (!words.lines.length) lane.append(el("span", { textContent: words.said || info.history?.captioned ? "" : "Listening…" }));
}
/* One line to read and correct. Typing doesn't draw the page again, so the cursor stays where it is. */
function wordLine(x, i) {
  const parts = x.text.split(/(\s+)/), box = el("div", { className: "say", contentEditable: "plaintext-only", dir: "auto", role: "textbox", ariaLabel: `Words at ${short(x.start)}`, spellcheck: true },
    ...parts.map((t, k) => k % 2 === 0 && x.unsure.includes(k / 2) ? el("mark", { textContent: t }) : t));
  const row = el("div", { className: "said" }, el("time", { textContent: short(x.start) }), box);
  if (x.mine) box.dataset.empty = "Type the missing words";
  row.dataset.line = i; row.dataset.a = x.start; row.dataset.b = x.end;
  box.onfocus = () => hear(x);
  box.oninput = () => { x.text = box.textContent.replace(/\s+/g, " ").trim(); retime(x); x.unsure = []; x.fixed = words.touched = true; if (x.mine) { x.end = lasts(x); x.times = null; row.dataset.b = x.end; } showCaption(); };
  box.onblur = () => { if (x.mine && !x.text && words) { words.lines = words.lines.filter(y => y !== x); setTimeout(() => words && drawWords()); return; } if (!x.fixed) return; x.fixed = false; box.replaceChildren(x.text); if (words) { renderStrip(); renderTray(); } };
  box.onkeydown = e => {
    if (e.key === "Enter") { e.preventDefault(); const next = $("story").querySelector(`[data-line="${i + 1}"] .say`); if (next) next.focus(); else box.blur(); }
    if (e.key === "Escape") { e.stopPropagation(); box.blur(); v.pause(); }
  };
  return row;
}
/* A line that the speech tool missed stays as long as it takes to read, and not into the next one. */
const lasts = x => Math.min(x.start + Math.max(1.5, Math.min(7, x.text.length / 14)), length(), ...words.lines.filter(y => y.start > x.start).map(y => y.start));
function addLine() {
  v.pause();
  const t = Math.round(v.currentTime * 100) / 100, in_ = words.lines.find(y => y.text.trim() && t >= y.start && t < y.end - 0.1);
  if (in_) return status(`There are words at ${short(t)} already. Stop the video where the missing words begin.`);
  const x = { start: Math.max(t, ...words.lines.filter(y => y.start < t && y.text.trim()).map(y => y.end)), end: 0, text: "", unsure: [], mine: true };
  x.end = lasts(x);
  if (x.end - x.start < 0.3) return status("There is no room for a line here. Type the words into the next line.");
  words.lines = [...words.lines, x].sort((p, q) => p.start - q.start);
  drawWords();
  const box = $("story").querySelector(`[data-line="${words.lines.indexOf(x)}"] .say`);
  box.scrollIntoView({ block: "center" }); box.focus();
}
/* ---------- caption styles: what is drawn here is what styles.py writes into the video. A change in one needs the same in the other ---------- */
let looks = null;      // the table from styles.py: { styles, fonts, moves, sizes, places, row, tall, linger, last }
async function getLooks() {
  if (looks) return;
  const t = await call("api/captions/styles");
  for (const [id, f] of Object.entries(t.fonts)) document.fonts.add(new FontFace(f.family, `url(/fonts/${id}.ttf)`, { ascentOverride: f.up * 100 + "%", descentOverride: f.down * 100 + "%", lineGapOverride: "0%" }));
  looks = t;
}
const fresh = base => { const { font, color, accent, move } = looks.styles[base]; return { base, font, color, accent, move, size: "medium", place: "bottom" }; };
const isArabic = () => words.lines.some(x => /[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufefc]/.test(x.text));
/* The font that has the letters of these words. */
const boxed = style => !!looks.styles[style.base].band || looks.styles[style.base].words === "box";
function fontFor(style, arabic = isArabic()) {
  const id = looks.fonts[style.font].arabic === arabic ? style.font : looks.fonts[style.font].other;
  return boxed(style) && looks.fonts[id].boxed || id;
}
const isLight = c => 0.3 * parseInt(c.slice(1, 3), 16) + 0.59 * parseInt(c.slice(3, 5), 16) + 0.11 * parseInt(c.slice(5), 16) > 140;
const wordsOf = text => text.split(/\s+/).filter(Boolean);
/* Times for words that have none: a longer word takes longer. */
function spreadWords(list, start, end) {
  const size = list.reduce((n, w) => n + w.length + 1, 0);
  let at = start;
  return list.map(w => { const from = at; at += (end - start) * (w.length + 1) / size; return [from, at]; });
}
const timesOf = x => { const list = wordsOf(x.text); return x.times?.length === list.length ? x.times : spreadWords(list, x.start, x.end); };
/* After a correction: words that stayed keep their time, and the new ones share what is between them. */
function retime(x) {
  if (!x.times) return;
  x.first ||= { list: x.heard || [], times: x.times };
  const { list, times } = x.first, now = wordsOf(x.text), n = list.length, m = now.length;
  if (!m || m === n || !n) { if (m === n) x.times = times; return; }
  let p = 0, q = 0;
  while (p < Math.min(n, m) && list[p] === now[p]) p++;
  while (q < Math.min(n, m) - p && list[n - 1 - q] === now[m - 1 - q]) q++;
  const from = () => p ? times[p - 1][1] : x.start, to = () => q ? times[n - q][0] : x.end;
  while ((p || q) && m - p - q > 0 && to() - from() < 0.1 * (m - p - q)) { if (p) p--; if (q) q--; }
  x.times = [...times.slice(0, p), ...(m - p - q > 0 ? spreadWords(now.slice(p, m - q), from(), to()) : []), ...times.slice(n - q)];
}
const ruler = document.createElement("canvas").getContext("2d");
const asSaid = (style, list) => looks.styles[style.base].caps ? list.map(w => w.toLocaleUpperCase(words.language === "tr" ? "tr" : "en")) : list;
/* The size of the letters, of a picture this large. A very long word is written smaller. */
function letterSize(list, style, w, h, arabic) {
  const s = looks.styles[style.base], f = looks.fonts[fontFor(style, arabic)], em = Math.min(w, h) * s.em * f.grow * looks.sizes[style.size] * (w > h ? 1 : looks.tall);
  return Math.min(em, looks.row * w / (f.wide * (s.caps ? 1.25 : 1)) / Math.max(1, ...list.map(x => [...x].length)));
}
/* How many words go on each row: as few rows as possible, about equally long. */
function rowsOf(x, style, w, h) {
  const list = wordsOf(x.text), said = asSaid(style, list);
  ruler.font = `100px "${looks.fonts[fontFor(style)].family}"`;
  const most = looks.row * w / letterSize(list, style, w, h) * 100, wide = said.map(t => ruler.measureText(t).width), space = ruler.measureText(" ").width;
  const fill = most => { const out = [0]; let at = 0; for (const n of wide) { if (out.at(-1) && at + space + n > most) { out.push(0); at = 0; } at += (out.at(-1) ? space : 0) + n; out[out.length - 1]++; } return out; };
  const rows = fill(most).length;
  let low = Math.max(...wide) - 1, high = most;
  for (let i = 0; i < 14; i++) { const half = (low + high) / 2; if (fill(half).length <= rows) high = half; else low = half; }
  return fill(high);
}
/* One caption at one moment. box fills the picture. how: { still: no coming in, em, rows, arabic } */
function paintCaption(box, x, t, style, w, h, how = {}) {
  box.hidden = !x;
  if (!x) return;
  const s = looks.styles[style.base], arabic = how.arabic ?? isArabic(), id = fontFor(style, arabic), f = looks.fonts[id], list = wordsOf(x.text), times = timesOf(x), em = how.em || letterSize(list, style, w, h, arabic), high = em * (f.up + f.down);
  const last = times.length - 1, until = i => i < last ? times[i + 1][0] : x.end;
  let a = x.start, b = x.end, one = -1;
  if (s.words === "one") {
    one = times.findIndex((y, i) => t >= y[0] - 0.011 && t < Math.min(until(i), y[1] + looks.linger));
    if (one < 0) return void (box.hidden = true);
    a = times[one][0]; b = Math.min(until(one), times[one][1] + looks.linger);
  }
  const key = [x.text, JSON.stringify(style), id, w, h, em, one, document.fonts.check(`20px "${f.family}"`)].join("\n"), edge = isLight(style.color) ? "#000" : "#fff";
  if (box.dataset.key !== key) {      // the words are only built again when they change, not for every picture
    box.dataset.key = key;
    const said = asSaid(style, list).map((textContent, i) => el("span", { className: "w" }, el("b", { textContent }), s.words === "box" ? el("i") : "")), rows = [];
    let at = 0;
    for (const n of one >= 0 ? [1] : how.rows || rowsOf(x, style, w, h)) { rows.push(el("div", { dir: "auto" }, el("span", {}, ...said.slice(one >= 0 ? one : at, (one >= 0 ? one : at) + n).flatMap((y, i) => i ? [" ", y] : [y]), s.band ? el("i") : ""))); at += n; }
    const all = el("div", { className: "cap" }, ...rows);
    Object.assign(all.style, { font: `${em}px/${high}px "${f.family}", sans-serif`, color: style.color, textShadow: s.band || s.outline ? "none" : `${em * 0.05}px ${em * 0.05}px 0 ${edge}`, webkitTextStroke: s.outline ? `${em * 0.22}px ${edge}` : "", transformOrigin: style.place === "middle" ? "center" : style.place });
    all.style.setProperty("--pad", em * (s.band ? -0.18 : -0.15) + "px");
    all.style.setProperty("--back", s.band ? (edge === "#000" ? "#101010b7" : "#f4f4f4b7") : style.accent);
    box.replaceChildren(all);
    const side = h * (w > h ? 0.07 : 0.16);
    Object.assign(box.style, { alignItems: { bottom: "flex-end", middle: "center", top: "flex-start" }[style.place], padding: how.em ? 0 : `${side}px 0` });
  }
  const all = box.firstChild, now = t - a, left = b - t;
  let seen = 1, move = "";
  if (!how.still) {
    if (style.move === "fade") seen = Math.min(1, now / 0.14, left / 0.1);
    if (style.move === "pop") { seen = Math.min(1, now / 0.05); move = `scale(${now < 0.09 ? 0.7 + 4 * Math.max(0, now) : now < 0.16 ? 1.06 - (now - 0.09) / 0.07 * 0.06 : 1})`; }
    if (style.move === "slide") { seen = Math.min(1, now / 0.11, left / 0.08); move = `translateY(${(style.place === "top" ? -1 : 1) * high / 2 * (1 - Math.min(1, Math.max(0, now) / 0.13))}px)`; }
  }
  all.style.opacity = Math.max(0, seen); all.style.transform = move;
  if (s.words === "line" || one >= 0) return;
  [...all.querySelectorAll(".w")].forEach((y, i) => {
    const on = t >= times[i][0] - 0.001 && t < until(i);
    if (s.words === "build") y.style.opacity = t < times[i][0] ? 0 : how.still ? 1 : Math.min(1, (t - times[i][0]) / 0.07);
    else if (s.words === "color") y.style.color = on ? style.accent : "";
    else { y.style.color = on ? (isLight(style.accent) ? "#111" : "#fff") : ""; y.lastChild.hidden = !on; }
  });
}
/* The caption on screen, or the nearest one, played once to show the style. */
function showStyle() {
  const t = v.currentTime, some = words.lines.filter(x => x.text.trim()), far = x => t < x.start ? x.start - t : Math.max(0, t - x.end), x = captionAt(t) || some.sort((p, q) => far(p) - far(q))[0];
  if (x) hear(x);
}
const pressed = (b, on) => { b.setAttribute("aria-pressed", on); return b; };
/* Change the style, draw the same panel again, and keep the place in it. */
function setStyle(change, play = true) {
  words.style = { ...words.style, ...change }; words.chosen[words.style.base] = words.style;
  const box = $("story"), top = box.scrollTop, label = document.activeElement?.ariaLabel;
  renderStory(); box.scrollTop = top;
  if (label) [...box.querySelectorAll("[aria-label]")].find(x => x.ariaLabel === label)?.focus({ preventScroll: true });
  if (play) showStyle(); else showCaption();
}
function styleTiles() {
  const arabic = isArabic(), sample = { text: arabic ? "قل كل كلمة" : "Say every word", start: 0, end: 2.4, times: [[0, 0.6], [0.6, 1.2], [1.2, 1.8]] }, drawn = [];
  const tiles = Object.entries(looks.styles).map(([base, s]) => {
    const on = words.style.base === base, style = { ...(on ? words.style : words.chosen[base] || fresh(base)), place: "middle" }, pic = el("span", { className: "capbox" }), f = looks.fonts[fontFor(style, arabic)];
    drawn.push(t => paintCaption(pic, sample, t, style, 160, 66, { em: (base === "one" ? 30 : 15) * f.grow * (arabic && base !== "one" ? 1.15 : 1), rows: [3], arabic, still: t === 0.7 }));
    return pressed(el("button", { className: "tile", ariaLabel: s.label, onclick: () => setStyle({ ...(words.chosen[base] || fresh(base)), size: words.style.size, place: words.style.place }) }, el("span", { className: "pv" }, pic), s.label), on);
  });
  const grid = el("div", { className: "tiles" }, ...tiles), calm = matchMedia("(prefers-reduced-motion: reduce)").matches, began = performance.now();
  const draw = now => { for (const d of drawn) d(calm ? 0.7 : ((now - began) / 1000 + 0.7) % 2.6); if (!calm && grid.isConnected) requestAnimationFrame(draw); };
  setTimeout(() => draw(performance.now()));
  return [grid, el("button", { className: "line restyle", onclick: () => { words.detail = true; words.chosen[words.style.base] = words.style; renderStory(); $("story").scrollTop = 0; } }, "Change this style", el("span", { textContent: "›", ariaHidden: "true" })),
    el("p", { className: "meta", textContent: "Font, colors, movement, size and place. Your style is remembered for the next video." })];
}
const COLORS = { White: "#ffffff", Black: "#111111", Yellow: "#ffd84d", Green: "#a9d46f", Blue: "#6cc6ff", Coral: "#ff8f78" };
function styleDetail() {
  const style = words.style, s = looks.styles[style.base], font = fontFor(style);
  const part = (name, ...x) => el("div", { className: "opt", role: "group", ariaLabel: name }, el("h3", { textContent: name }), ...x);
  const pick = (name, what, labels) => part(name, el("div", { className: "seg" }, ...Object.entries(labels).map(([id, label]) => pressed(el("button", { textContent: label, ariaLabel: `${name}: ${label}`, onclick: () => setStyle({ [what]: id }, what === "move") }), style[what] === id))));
  const colors = (name, what) => {
    const own = !Object.values(COLORS).includes(style[what]), any = el("input", { type: "color", value: style[what], ariaLabel: `${name}: another color`, title: "Another color", oninput: () => { words.style = { ...words.style, [what]: any.value }; showCaption(); }, onchange: () => setStyle({ [what]: any.value }, false) });
    return part(name, el("div", { className: "colors" }, ...Object.entries(COLORS).map(([label, c]) => { const b = pressed(el("button", { title: label, ariaLabel: `${name}: ${label}`, onclick: () => setStyle({ [what]: c }, false) }), style[what] === c); b.style.background = c; return b; }), el("label", { className: own ? "any own" : "any" }, any, own ? "" : "+")));
  };
  const fonts = el("div", { className: "fonts" }, ...Object.entries(looks.fonts).filter(([, f]) => f.arabic === looks.fonts[font].arabic && !(f.boxed && boxed(style))).map(([id, f]) => {
    const b = pressed(el("button", { textContent: f.label, ariaLabel: `Font: ${f.label}`, onclick: () => setStyle({ font: id }, false) }), id === font);
    b.style.font = `${16 * f.grow}px/1.2 "${f.family}"`;
    return b;
  }));
  return [el("button", { className: "back", textContent: "‹ All styles", onclick: () => { words.detail = false; renderStory(); } }), part("Font", fonts), colors("Letters", "color"),
    s.words === "color" || s.words === "box" ? colors(s.words === "box" ? "Box behind the spoken word" : "The word being spoken", "accent") : null,
    pick("How captions come in", "move", { none: "At once", fade: "Fade", pop: "Pop", slide: "Slide" }), pick("Size", "size", { small: "Small", medium: "Medium", large: "Large" }), pick("Place", "place", { bottom: "Bottom", middle: "Middle", top: "Top" })].filter(Boolean);
}
function wordsStory() {
  const on = info.history?.captioned, title = t => el("h2", { textContent: t }), text = t => el("p", { className: "meta", role: "status", textContent: t }), free = el("span", { className: "free", textContent: "Free, on this computer" }), s = words.said;
  if (words.adding) return [title("Adding the captions"), text("Cutwillow is writing the video with captions. A long video takes a while; you can keep working."), free];
  if (on && !on.exact) return [title("Automatic captions"), text(`This video already has the captions from V${on.number}. New ones would cover them. To change the words or the style, open V${on.number}. Silences that were cut after it have to be cut again.`)];
  const pick = el("select", { id: "spoken", onchange: () => {
    if (words.touched && !confirm("Write the words down again? Your corrections will be replaced.")) { pick.value = words.language; return; }
    if (!s) act("api/captions/quit", { language: words.language }).catch(() => {});
    words.language = pick.value; listen(words);
  } }, el("option", { value: "auto", textContent: "Find out by itself" }), ...Object.entries(LANGUAGES).map(([value, textContent]) => el("option", { value, textContent })));
  pick.value = words.language;
  const spoken = el("label", { className: "spoken" }, "Spoken language", pick), slow = words.better?.have && words.language !== "en" && words.language !== "es";
  if (!s) return [title("Writing down the words"), text(slow ? "With the better words, 10 minutes of video can take 5 to 7 minutes or more. You can keep working." : "10 minutes of video takes about 1 to 2 minutes, or longer on an older computer. You can keep working."), free, spoken];
  if (s.why) return [title("Automatic captions"), text(s.why), spoken, betterCard()].filter(Boolean);
  const tabs = el("div", { className: "seg tabs", role: "group", ariaLabel: "Words or style" }, ...[["words", "Words"], ["style", "Style"]].map(([id, textContent]) => pressed(el("button", { textContent, onclick: () => { words.tab = id; words.detail = false; v.pause(); renderStory(); $("story").scrollTop = 0; } }), words.tab === id)));
  const top = [title(words.under ? "Correct the captions" : "Automatic captions"), tabs];
  if (words.tab === "style") return [...top, ...(words.detail ? styleDetail() : styleTiles())];
  const hint = el("p", { className: "meta" }, words.under ? "" : "Cutwillow wrote these words from the voice. ", "Click a line to hear it and fix it. ");
  if (words.lines.some(x => x.unsure.length)) hint.append("It isn't sure about the ", el("mark", { textContent: "yellow words" }), ", but others can be wrong too, so read every line. ");
  else hint.append("Read every line before you save. ");
  hint.append("Empty a line to leave it out.");
  const missing = el("div", { className: "missing" }, line("Add a missing line", addLine), el("small", { textContent: "Stop the video where the missing words begin." }));
  return [...top, hint, ...words.lines.map(wordLine), missing, words.under ? null : spoken, words.under ? null : betterCard()].filter(Boolean);
}
/* The download for better words. Nothing is fetched before the button is pressed. */
function betterCard() {
  const d = words.better, name = LANGUAGES[words.language];
  if (!d || d.have || !improves(words.language) || words.language === "auto") return null;
  const mb = Math.round(d.size / 1e6), card = (title, small, ...more) => el("div", { className: "rule", id: "better" }, el("div", {}, el("b", { textContent: title }), el("small", { textContent: small }), ...more));
  if (d.stage === "downloading") return card("Getting better words", "You can keep working.", el("div", { className: "bar" }, el("i")), el("div", { className: "acts" }, line("Cancel", async () => { words.better = await call("api/captions/better", {}, { stop: true }); drawWords(); })));
  return card(`Better words in ${name}`, (d.why ? d.why + " " : "") + `A free download of ${mb} MB, once. In our tests it got more words right in ${name}, but it is slower: 10 minutes of video can take 5 to 7 minutes or more. Your video stays on this computer.`,
    el("div", { className: "acts" }, line(d.why ? "Try again" : `Download (${mb} MB)`, async () => {
      const mine = words;
      try { mine.better = await call("api/captions/better", {}, { start: true }); } catch (e) { return status(e.message); }
      if (words === mine) followBetter(mine);
    })));
}
async function followBetter(mine) {
  if (mine.getting) return;
  mine.getting = true;
  try {
    while (words === mine && mine.better.stage === "downloading") {
      if (!$("better")?.querySelector(".bar")) drawWords();
      const i = $("better")?.querySelector(".bar i");
      if (i) i.style.width = mine.better.got / mine.better.size * 100 + "%";
      await pause(500);
      mine.better = await call("api/captions/better");
    }
  } catch (e) { status(e.message); }
  mine.getting = false;
  if (words !== mine || mine.adding) return;
  if (!mine.better.have || mine.under || !improves(mine.language)) return drawWords();
  if (mine.touched && !confirm("The better words are ready. Write the words down again? Your corrections will be replaced.")) return drawWords();
  listen(mine);
}
function wordsTray() {
  const x = ver(info.history?.current), last = all().at(-1), on = info.history?.captioned, close = el("button", { textContent: "Cancel", onclick: closeWords }), some = words.lines.some(y => y.text.trim());
  const gold = (text, onclick, off = false) => el("button", { className: "gold wide", textContent: text, onclick, disabled: off }), bar = () => el("progress", { max: 1, value: words.part, ariaLabel: "How much is done" });
  if (words.adding) return [el("p", { textContent: "The video you have stays exactly as it is." }), bar(), el("div", { className: "acts" }, line("Stop", () => act("api/captions/stop", {}).catch(e => status(e.message))))];
  if (on && !on.exact) { close.textContent = "Close"; return [gold(`Open V${on.number}`, async () => { await watch(ver(on.number)); if (info.history?.captioned?.exact && !old) openWords(); }), el("div", { className: "acts" }, close)]; }
  if (!words.said) return [bar(), el("div", { className: "acts" }, close)];
  if (words.said.why) { close.textContent = "Close"; return [el("div", { className: "acts" }, close)]; }
  const acts = el("div", { className: "acts" }, line("Save as a subtitle file", saveSubtitles, { disabled: !some, title: "For YouTube and other programs. It goes next to your video." }), close);
  const add = number => gold(`${words.under ? "Save the corrections" : "Add captions and save"} as V${number}`, addCaptions, !some);
  if (!x) {      // the video as it is now is kept first, by itself
    const into = follows(words.into, key => { words.into = key; renderTray(); });
    const first = (last?.number || info.histories.find(h => h.key === words.into)?.latest || 0) + 1;
    return [into, el("p", { textContent: first === 1 && isNew() ? "Your original is kept first, so you can always go back." : `This video is kept as V${first} first, so you can always go back.` }), add(first + 1), acts].filter(Boolean);
  }
  return [el("p", { textContent: staying(x, last, "The captions go on") }), add(last.number + 1), acts];
}
const plain = () => words.lines.filter(x => x.text.trim()).map(x => ({ start: x.start, end: x.end, text: x.text, times: timesOf(x), rows: rowsOf(x, words.style, v.videoWidth, v.videoHeight) }));
async function saveSubtitles() {
  try { const r = await act("api/captions/file", { lines: plain() }); status(`Saved next to your video as ${r.name}`); } catch (e) { status(e.message); }
}
async function addCaptions() {
  const mine = words;
  await document.fonts.load(`20px "${looks.fonts[fontFor(mine.style)].family}"`).catch(() => {});      // the rows are measured with it
  const lines = plain();
  v.pause(); mine.adding = true; mine.part = 0; drawWords();
  try { await call("api/captions/add", { path: mine.path }, { lines, style: mine.style, language: mine.language, into: mine.into || null }); }
  catch (e) { mine.adding = false; status(e.message); return words === mine && drawWords(); }
  followWords(mine);
}
async function followWords(mine) {
  if (!mine.adding) { mine.adding = true; drawWords(); }
  const r = await finished("api/captions/add", mine.path, part => { mine.part = part; const bar = words === mine && $("request").querySelector("progress"); if (bar) bar.value = part; });
  const here = words === mine;
  mine.adding = false;
  if (r.state === "done") { looks.last = { ...mine.style }; drafts.delete(mine.id); if (here) await openMade(r.video); return; }
  status(r.state === "stopped" ? "Stopped. No captions were added." : r.why || "The captions couldn't be added. Nothing was changed.");
  if (!here) return;
  info = await call("api/open", { path: mine.path, refresh: 1 }).catch(() => info);
  if (words !== mine) return;
  render(); if (!mine.said) listen(mine);
}

/* ---------- rules: written once, sent with every request, and checked in every version ---------- */
let ruling = null;      // while the panel is open: { add: null or "logo", box, busy, ending, length, text, into }
/* The rules that hold now: none while they are switched off. */
const holding = () => info.history?.paused ? [] : info.history?.rules || [];
const heldTo = new Map(), ruleId = y => info.folder + "\n" + info.history.key + "\n" + y.number + "\n" + holding().map(r => [r.id, r.version]).join();
const ruleAnswer = y => heldTo.get(ruleId(y));
/* The answers, with "It's fine here" from what is saved now. */
const answers = y => (ruleAnswer(y)?.rules || []).map(r => ({ ...r, fine: !!info.history.fine?.[y.number]?.includes(r.id) }));
/* Beside a version in the tree, once it was checked. */
const broke = y => { const n = y ? answers(y).filter(r => r.state === "broken" && !r.fine).length : 0; return n ? el("span", { className: "badge broke", textContent: `${count(n, "rule")} broken` }) : null; };
const brokenRules = () => !cmp && me() ? answers(me()).filter(r => r.state === "broken" && !r.fine) : [];
const checkable = r => r.kind !== "tell";
const typing = () => document.activeElement?.tagName === "INPUT" && $("story").contains(document.activeElement);      // what someone is writing stays
let askingRules = false;
async function askRules() {
  if (askingRules) return;
  askingRules = true;
  try {
    for (;;) {
      const y = info?.history && !cmp && me();
      if (!y || !holding().some(r => checkable(r) && r.version <= y.number)) break;
      const id = ruleId(y), was = heldTo.get(id)?.state;
      if (was && was !== "working") break;
      const c = await call("api/rules/check", { path: info.path, key: info.history.key, n: y.number });
      heldTo.set(id, c);
      if (c.state !== was) { renderTop(); renderTree(); renderStrip(); if (!typing()) renderStory(); renderTray(); showPlaces(); }
      if (c.state === "working") await new Promise(r => setTimeout(r, 600));
    }
  } catch { /* asked again the next time something is drawn */ }
  askingRules = false;
}
async function ruleAct(what, body) {
  try { info = await act("api/rule/" + what, { key: info.history.key, ...body }); if (old) old = ver(old.number); return true; }
  catch (e) { status(e.message); return false; }
}
function ruleCard(kind, sign, title, small, ...more) {
  return el("div", { className: "rule " + kind }, el("span", { className: "sign" + (sign === "–" ? " none" : ""), textContent: sign, ariaHidden: "true" }), el("div", {}, el("b", { textContent: title }), small ? el("small", { textContent: small }) : null, ...more));
}
/* In a version's story: how it did. */
function ruleAnswers(x) {
  const mine = holding().filter(r => checkable(r) && r.version <= x.number), c = ruleAnswer(x), head = text => el("h3", { textContent: text });
  if (info.history.rulesDamaged) return [head("Your rules"), el("p", { className: "error", textContent: info.history.rulesDamaged })];
  if (!mine.length) return [];
  if (!c || c.state === "working") return [head("Your rules"), el("p", { className: "meta", role: "status", textContent: "Checking your rules in this version. A long video takes a few minutes." })];
  if (c.state === "failed") return [head("Your rules"), el("p", { className: "meta", textContent: c.why })];
  const list = answers(x), bad = list.filter(r => r.state === "broken" && !r.fine).length, order = r => r.state === "broken" && !r.fine ? 0 : 1;
  return [head(bad ? `Your rules: ${bad} of ${list.length} broken` : "Your rules: no problem found"), ...list.sort((p, q) => order(p) - order(q)).map(r => {
    if (r.state === "failed") return ruleCard("", "–", r.title, r.small);
    if (r.state === "kept") return ruleCard("", "✓", r.title, r.small);
    if (r.fine) return ruleCard("", "✓", r.title, "You said it's fine here.", el("div", { className: "acts" }, line("Undo", async () => { if (await ruleAct("fine", { id: r.id, number: x.number, on: false })) render(); })));
    return ruleCard("broken", "!", r.title, r.small, el("div", { className: "acts" },
      line("Show me", () => r.kind === "ending" && r.version !== x.number ? lookAt(x, r.version, r.places[0].start) : go(Math.min(r.places[0].start, Math.max(0, length() - 0.1)))),
      line("It's fine here", async () => { if (await ruleAct("fine", { id: r.id, number: x.number })) render(); }, { title: "Only for this version" }),
      r.kind === "ending" ? line("Keep this new ending", async () => { if (await ruleAct("ending", { id: r.id, number: x.number })) { render(); status(`From now on, your ending stays as it is in V${x.number}.`); } }) : null));
  })];
}
function lookAt(x, before, at) {
  cancelNote(); v.pause(); sel = null; flipped = false; old = null; cmp = { a: before, b: x.number };
  render(); load(at + 0.02);
  if (v.readyState) seek(at + 0.02);
}
/* On the strip, and on the picture itself. */
function drawRules() {
  const d = length(), list = quiet || words || ruling ? [] : brokenRules().flatMap(r => r.places.map(p => ({ ...p, r })));
  $("laneR").hidden = $("labR").hidden = !list.length || !d;
  $("laneR").replaceChildren(...(d ? list : []).map(({ start, end, r }) => {
    const b = el("button", { className: "brk", textContent: { logo: "Logo not seen", ending: "Ending changed", length: "Too long" }[r.kind], title: `${r.title}, ${fmt(start)} to ${fmt(end)}`, onclick: () => go(start) });
    b.style.left = `min(${share(start)}%, calc(100% - 12px))`; b.style.width = `max(12px, ${share(end) - share(start)}%)`;
    return b;
  }));
}
function showPlaces() {
  const list = !info?.history || cmp || quiet || words || pendingAt !== null || ruling?.add ? []
    : ruling ? holding().filter(r => r.kind === "logo").map(r => ({ r, text: "Always here" }))
    : brokenRules().filter(r => r.kind === "logo" && r.places.some(p => v.currentTime >= p.start - 0.02 && v.currentTime < p.end)).map(r => ({ r: info.history.rules.find(y => y.id === r.id), bad: true, text: "Your logo should be here" })).filter(y => y.r);
  const key = JSON.stringify(list.map(y => [y.r.id, y.text]));
  if ($("places").dataset.now === key) return;
  $("places").dataset.now = key;
  $("places").replaceChildren(...list.map(({ r, bad, text }) => {
    const [x, y, w, h] = r.box, b = el("div", { className: "place" + (bad ? " broken" : "") + (y < 0.12 ? " low" : "") + (x + w / 2 > 0.5 ? " right" : "") }, el("span", { textContent: text }));
    Object.assign(b.style, { left: x * 100 + "%", top: y * 100 + "%", width: w * 100 + "%", height: h * 100 + "%" });
    return b;
  }));
}

async function openRules() {
  if (ruling) return closeRules();
  if (pendingAt !== null && ($("noteText").value.trim() || shapes.length)) return status("Save or cancel your note first.");
  if (cmp) await watch(me());
  cancelNote(); v.pause(); sel = null;
  ruling = { add: null, ending: 3, length: info.history?.rules?.find(r => r.kind === "length")?.seconds || 30, text: "", into: "" };
  render(); firstTime("rules");
}
function closeRules() { setTool(null); ruling = null; render(); }
$("rulesBtn").onclick = openRules;
const RULE_ICONS = { logo: "M3 7V4a1 1 0 0 1 1-1h3M13 3h3a1 1 0 0 1 1 1v3M17 13v3a1 1 0 0 1-1 1h-3M7 17H4a1 1 0 0 1-1-1v-3M10 7.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z", ending: "M4.5 4v12l8-6zM15.5 4v12", length: "M10 2.5a7.5 7.5 0 1 0 0 15 7.5 7.5 0 0 0 0-15zM10 6v4l2.8 1.8" };
/* One thing that must stay, with a switch. r: the rule when it is on. */
function ruleSwitch(kind, name, small, r, turn) {
  const a = r && me() && answers(me()).find(y => y.id === r.id), broken = a?.state === "broken" && !a.fine;
  const said = !r ? null : broken ? el("small", { className: "bad", textContent: `Broken in V${me().number}` }) : a?.state === "kept" ? el("small", { className: "good", textContent: `No problem seen in V${me().number}` }) : el("small", { className: "good", textContent: "On. Checked in every new version" });
  const b = el("button", { className: "switch", role: "switch", ariaLabel: name, disabled: !!ruling.busy, onclick: () => turn(!r) }), icon = svg("svg", { viewBox: "0 0 20 20", "aria-hidden": "true" });
  b.setAttribute("aria-checked", !!r); b.dataset.kind = kind;
  icon.append(svg("path", { d: RULE_ICONS[kind] }));
  return el("div", { className: "must" }, icon, el("div", {}, el("b", { textContent: name }), el("small", {}, ...small), said), b);
}
function rulesStory() {
  const list = info.history?.rules || [], title = t => el("h2", { textContent: t }), text = t => el("p", { className: "meta", textContent: t }), head = t => el("h3", { textContent: t });
  if (ruling.add === "logo") return [title("My logo is always there"), text("Stop the video where your logo is easy to see. Then draw a box closely around it, on the picture."),
    ruling.busy ? el("p", { className: "meta", role: "status", textContent: "Learning what your logo looks like…" }) : null].filter(Boolean);
  const one = kind => list.find(r => r.kind === kind), logos = list.filter(r => r.kind === "logo"), ending = one("ending"), longest = one("length");
  const number = (kind, most, label, changed) => { const i = el("input", { type: "number", min: 1, max: most, step: 1, value: ruling[kind], ariaLabel: label, oninput: () => { ruling[kind] = i.value; }, onchange: changed || null }); i.onkeydown = e => { if (e.key === "Enter") i.blur(); }; return i; };
  const off = r => ruleRemove(r), logo = () => { ruling.add = "logo"; ruling.box = null; v.pause(); setTool("box"); render(); };
  const own = el("input", { id: "ownRule", type: "text", maxLength: 300, value: ruling.text, placeholder: "Keep the mood calm", ariaLabel: "Your own rule", oninput: () => { ruling.text = own.value; } });
  const add = async () => { if (own.value.trim() && await ruleAdd("tell", { text: own.value })) { ruling.text = ""; render(); } $("ownRule")?.focus(); };
  own.onkeydown = e => { if (e.key === "Enter") add(); };
  const paused = !!info.history?.paused, main = list.length ? el("button", { className: "switch", role: "switch", ariaLabel: "My rules", onclick: async () => { if (await ruleAct("pause", { paused: !paused })) { render(); $("story").querySelector(".all .switch")?.focus(); } } }) : null;
  main?.setAttribute("aria-checked", !paused);
  const top = el("div", { className: "all" }, title("My rules"), main ? el("span", { textContent: paused ? "Off" : "On" }) : null, main);
  const sets = info.ruleSets || [], mine = sets.find(s => s.id === info.history?.set), pick = !list.length && !sets.length ? null : ruleSets(sets, mine, list);
  if (paused) return [top, pick, el("p", { className: "lead", textContent: "Your rules are off for this video. Nothing is checked, and your assistant doesn't get them. They are all kept for when you switch them on again." }), ...list.map(r => el("div", { className: "rule" }, el("div", {}, el("b", { textContent: r.title }))))].filter(Boolean);
  return [top, pick, mine ? null : el("p", { className: "lead", textContent: "An edit can break something you care about. Switch on what must stay, and Cutwillow checks it in every new version." }),
    info.history?.rulesDamaged ? el("p", { className: "error", textContent: info.history.rulesDamaged }) : null,
    head("What must stay?"),
    ...(logos.length ? logos : [null]).map(r => ruleSwitch("logo", "My logo is always there", r ? ["In the place it has in V" + r.version] : [mine?.logos ? "The one in this set is for videos of another shape. Draw a box around it here, once" : "Draw a box around it, once"], r, on => on ? logo() : confirm("Switch this off? To switch it on again, you draw the box again.") && off(r))),
    logos.length ? el("button", { className: "again", textContent: "Watch another logo too", onclick: logo }) : null,
    ruleSwitch("ending", "My ending stays the same", ending ? [`The last ${count(ending.seconds, "second")}, as in V${ending.version}`] : ["The last ", number("ending", 30, "Seconds at the end"), " seconds"], ending, on => on ? ruleAdd("ending", { seconds: ruling.ending }) : off(ending)),
    ruleSwitch("length", "Never longer than", [number("length", 86400, "The most seconds", async () => { if (longest) await ruleAdd("length", { seconds: ruling.length }); }), " seconds"], longest, on => on ? ruleAdd("length", { seconds: ruling.length }) : off(longest)),
    ...(list.some(checkable) ? [] : [head("If Cutwillow sees one broken, it says so"), el("div", { className: "rule example" }, el("span", { className: "sign", textContent: "!", ariaHidden: "true" }), el("div", {}, el("small", { textContent: "Example" }), el("b", { textContent: "Your logo wasn't seen" }), el("small", { textContent: "From 0:04 to 0:06, with a button to look" })))]),
    head("Write your own rules"), text("Add as many as you need. Your assistant gets them with every request. Cutwillow can't check these, so look for yourself."),
    ...list.filter(r => !checkable(r)).map(r => el("div", { className: "rule" }, el("div", {}, el("b", { textContent: r.title })), el("button", { className: "x", textContent: "Remove", ariaLabel: `Remove the rule: ${r.title}`, onclick: () => confirm(`Remove the rule “${r.title}”?`) && off(r) }))),
    el("div", { className: "own" }, own, line("Add", add))].filter(Boolean);
}
/* Which set of rules this video uses, and the others to choose from. */
function ruleSets(sets, mine, list) {
  const open = ruling.sets, naming = ruling.naming, shut = () => { ruling.sets = false; ruling.naming = null; renderStory(); $("setBtn")?.focus(); };
  const btn = el("button", { id: "setBtn", disabled: !!ruling.busy, onclick: () => { if (open) return shut(); ruling.sets = true; ruling.naming = null; renderStory(); $("story").querySelector(".sets button")?.focus(); } }, el("span", { textContent: mine ? mine.name : list.length ? "This video only" : "Choose a set" }), el("span", { textContent: "▾", ariaHidden: "true" }));
  btn.setAttribute("aria-expanded", !!open);
  const go = async run => { if (ruling.busy) return; ruling.busy = true; let ok = false; try { ok = await run(); } catch (e) { status(e.message); } if (!ruling) return; ruling.busy = false; if (ok) { ruling.sets = false; ruling.naming = null; ruling.length = info.history.rules.find(r => r.kind === "length")?.seconds || 30; } render(); if (ok) $("setBtn")?.focus(); };
  const replaces = !mine && list.length > 0;
  const item = (name, small, on, run) => { const b = el("button", { onclick: run }, el("b", { textContent: (on ? "✓ " : "") + name }), small ? el("small", { textContent: small }) : ""); if (on) b.setAttribute("aria-current", "true"); return b; };
  let more = null;
  if (naming) {
    const name = el("input", { id: "setName", type: "text", maxLength: 40, value: naming.name, placeholder: "Short videos", ariaLabel: "Name of the set", oninput: () => { naming.name = name.value; } });
    const copy = el("input", { type: "checkbox", checked: naming.copy, onchange: () => { naming.copy = copy.checked; } });
    const save = () => {
      if (!name.value.trim()) return name.focus();
      if (naming.id) return go(() => ruleAct("set/rename", { id: naming.id, name: name.value }));
      if (replaces && !naming.copy && !confirm("The rules on this video aren't in a set. Start without them?")) return;
      go(async () => { await keptFirst(); return ruleAct("set/new", { name: name.value, copy: naming.copy }); });
    };
    name.onkeydown = e => { if (e.key === "Enter") save(); };
    more = el("div", { className: "sets naming" }, el("b", { textContent: naming.id ? "Rename this set" : "New set of rules" }), name, naming.id || !list.length ? "" : el("label", {}, copy, "Start with the rules I have now"), el("div", { className: "acts" }, line(naming.id ? "Rename" : "Make the set", save), line("Cancel", shut)));
  } else if (open) more = el("div", { className: "sets" },
    ...sets.map(s => item(s.name, s.small, s === mine, () => s === mine && !confirm(`Use “${s.name}” as it is now? It takes the place of the rules on this video.`) || replaces && !confirm(`The rules on this video aren't in a set. Replace them with “${s.name}”?`) ? 0 : go(async () => { await keptFirst(); return ruleAct("set/use", { id: s.id, number: me().number }); }))),
    mine && list.length ? item("This video only", "Keep these rules, but leave the set alone", false, () => go(() => ruleAct("set/use", { id: null }))) : "",
    item("+ New set of rules", "", false, () => { ruling.naming = { name: "", copy: !mine }; renderStory(); $("setName").focus(); }),
    mine ? el("div", { className: "acts" }, line("Rename", () => { ruling.naming = { id: mine.id, name: mine.name }; renderStory(); $("setName").select(); }), line("Delete this set", () => confirm(`Delete the set “${mine.name}”? Videos that use it keep their rules.`) && go(() => ruleAct("set/remove", { id: mine.id })))) : "");
  if (more) more.onkeydown = e => { if (e.key === "Escape") { e.stopPropagation(); shut(); } };
  return el("div", { className: "pick" }, el("span", { textContent: "Rules for" }), btn, more || "", mine && !more ? el("small", { textContent: "You can use this set on any video. What you change here is changed in the set too. Other videos keep the rules they have." }) : "");
}
/* A rule holds from a version on. A video that isn't one yet is kept first, by itself. */
async function keptFirst() {
  if (me()) return;
  status("Keeping a copy of your video first…"); info = await act("api/version/keep", { into: ruling?.into || null }); status("");
}
async function ruleRemove(r) { if (await ruleAct("remove", { id: r.id })) render(); }
async function ruleAdd(kind, body) {
  const mine = ruling;
  if (mine.busy) return false;
  mine.busy = true; renderTray();
  let ok = false;
  try {
    await keptFirst();
    ok = await ruleAct("add", { kind, number: me().number, ...body });
  } catch (e) { status(e.message); }
  mine.busy = false;
  if (ruling === mine) {
    if (ok && kind === "logo") { setTool(null); mine.add = null; status("Cutwillow now looks for your logo in every new version."); }
    render();
    $("story").querySelector(`.switch[data-kind="${kind}"]`)?.focus();
  }
  return ok;
}
function rulesTray() {
  if (ruling.add === "logo") return [el("button", { className: "gold wide", textContent: ruling.box ? "Save this rule" : "Draw the box first", disabled: !!ruling.busy || !ruling.box, onclick: saveLogo }),
    el("div", { className: "acts" }, line("Cancel", () => { setTool(null); ruling.add = null; render(); }, { disabled: !!ruling.busy }))];
  const into = me() ? null : follows(ruling.into, key => { ruling.into = key; });
  return [into, me() ? "" : el("p", { textContent: "When you add the first rule, Cutwillow keeps this video as a version, so it has something to compare with." }), el("div", { className: "acts" }, line("Done", closeRules))].filter(Boolean);
}
function saveLogo() {
  const [[x1, y1], [x2, y2]] = ruling.box.points, at = v.currentTime, done = ruleAdd("logo", { box: [Math.min(x1, x2), Math.min(y1, y2), Math.abs(x2 - x1), Math.abs(y2 - y1)], at });
  renderStory();
  return done;
}

/* ---------- saving, going back, branches ---------- */
$("saveVersionBtn").onclick = () => {
  const h = info.history;
  menu(false); v.pause();
  $("saveWhat").textContent = info.name + (h ? `, as V${h.versions.at(-1).number + 1} of ${h.title}` : "");
  $("intoRow").hidden = !!h || !info.histories.length;
  $("into").replaceChildren(...info.histories.map(x => el("option", { value: x.key, textContent: `the next version of ${x.title} (after V${x.latest})` })), el("option", { value: "", textContent: "a separate video" }));
  $("savePrompt").value = $("saveSummary").value = $("saveError").textContent = "";
  showFixes();
  $("keepProject").checked = !!h?.project;
  $("saveDialog").showModal();
  showProject(h?.project || info.folder);
};
/* The folder the video is made from. What would be kept is shown before saving. */
let projectDir = null, scanning = 0;
async function showProject(dir) {
  projectDir = dir;
  $("projectRow").hidden = !$("keepProject").checked;
  if ($("projectRow").hidden) return;
  const mine = ++scanning;
  $("projectInfo").textContent = `Looking in ${dir}…`; $("saveError").textContent = ""; $("setupBtn").hidden = true;
  try {
    const d = await call("api/project", { dir });
    if (mine !== scanning) return;
    $("projectInfo").textContent = `${files(d.files)}, ${size(d.bytes)}, from ${d.folder}. Files that are already stored take no extra space.`
      + (d.leftOut.length ? ` Left out for safety: ${d.leftOut.map(x => x.path).slice(0, 5).join(", ")}${d.leftOut.length > 5 ? "…" : ""}` : "");
    $("setupBtn").hidden = d.assistant;
  } catch (e) { if (mine === scanning) { projectDir = null; $("projectInfo").textContent = e.message; } }
}
$("keepProject").onchange = () => showProject(projectDir || info.history?.project || info.folder);
$("projectPick").onclick = async () => {
  const r = await call("api/pick", { folder: 1, dir: projectDir || info.folder });
  if (r.path) showProject(r.path);
};
$("setupBtn").onclick = async () => {
  try {
    const r = await call("api/setup", {}, { folder: projectDir });
    $("setupBtn").hidden = true;
    status("Your assistant will now save versions here. Updated " + r.changed.map(p => p.split(/[\\/]/).pop()).join(" and ") + ".");
    showProject(projectDir);
  } catch (e) { $("saveError").textContent = e.message; }
};
function tickbox(n) { const b = el("input", { type: "checkbox", value: n.id }); b.dataset.text = n.text; return b; }
function showFixes() {
  const open = info.history ? openNotes() : info.histories.find(x => x.key === $("into").value)?.open || [];
  $("fixes").hidden = !open.length;
  $("fixList").replaceChildren(...open.map(n => el("label", {}, tickbox(n), ` ${fmt(n.seconds)}${n.version ? ` in V${n.version}` : ""}: ${n.text}`)));
}
$("into").onchange = showFixes;
$("saveGo").onclick = async () => {
  const into = info.history ? null : $("into").value, keep = $("keepProject").checked;
  if (keep && !projectDir) return void ($("saveError").textContent = "Choose the project folder, or untick the project files.");
  $("saveGo").disabled = true; $("saveError").textContent = ""; status("Saving this version…");
  const fixed = [...$("fixList").querySelectorAll(":checked")];
  try {
    info = await act("api/version/save", {      // with nothing typed, the ticked notes are what was asked for
      prompts: [$("savePrompt").value.trim() || fixed.map(x => x.dataset.text).join("\n")], summary: $("saveSummary").value, video: into || null, new: !info.history && !into, project: keep ? projectDir : false,
      resolves: fixed.map(x => x.value) });
    $("saveDialog").close(); sel = null; render(); status(`Saved as V${info.history.current}.`);
  } catch (e) { $("saveError").textContent = e.message; status("Not saved."); }
  $("saveGo").disabled = false;
};

async function bringBack(x) {
  if (!confirm(x.project
    ? `Bring back V${x.number}?\n\nThe video is added as a new file and a new version. Project files that have changed go back to how they were in V${x.number}, and today's copies are kept in the history first.\n\nClose any program that has the project open.`
    : `Bring back V${x.number}? It is added as a new file and a new version. Nothing is overwritten.`)) return;
  status("Bringing back V" + x.number + "…");
  try { const r = await act("api/version/restore", { key: info.history.key, number: x.number }); await openPath(r.path); status("V" + x.number + " is back as " + r.name + (r.history.versions.at(-1).replaced ? ". Unsaved project files were kept: press “Get the replaced files”." : "")); }
  catch (e) { status(e.message); }
}

let forking = null;
function askFork(x) {
  forking = x;
  $("forkWhat").textContent = `Starts a separate video: a new folder with a copy of V${x.number}${x.project ? ` and its ${files(x.project.files)}` : ""}. The original stays as it is.`
    + (x.project ? "" : " Only the video was kept with this version, not its project files.");
  $("forkTitle").value = info.history.title + " remix"; $("forkError").textContent = "";
  $("forkDialog").showModal(); $("forkTitle").select();
}
$("forkGo").onclick = async () => {
  $("forkGo").disabled = true; $("forkError").textContent = ""; status("Starting the new video…");
  try {
    const r = await act("api/version/fork", { key: info.history.key, number: forking.number, title: $("forkTitle").value });
    $("forkDialog").close(); await openPath(r.path); status(`Your new video is in ${r.folder}`);
  } catch (e) { $("forkError").textContent = e.message; status("Not started."); }
  $("forkGo").disabled = false;
};
async function rescue(x) {
  try { const r = await act("api/version/rescue", { key: info.history.key, number: x.number }); status(`The replaced files are in ${r.folder}`); }
  catch (e) { status(e.message); }
}

/* ---------- library: requests and templates ---------- */
let templateOf = null;
async function openLibrary(x = null) {
  templateOf = x;
  $("libraryAddTitle").textContent = x ? `New template from ${info.history.title} V${x.number}` : "Add a request";
  $("libName").value = ""; $("libText").value = ""; $("libError").textContent = "";
  $("libText").placeholder = x ? "Change the title to {title} and the first shot to {clip}" : "Make a {seconds}-second Short about {topic}";
  if (!$("libraryDialog").open) $("libraryDialog").showModal();
  await renderLibrary();
  if (x) $("libName").focus();
}
async function libraryAct(run) {
  $("libError").textContent = "";
  try { await run(); } catch (e) { $("libError").textContent = e.message; }
}
const renderLibrary = () => libraryAct(async () => {
  const list = await call("api/library");
  $("libraryList").replaceChildren(...list.map(x => {
    const inputs = x.blanks.map(b => [b, el("input", { type: "text", ariaLabel: b, placeholder: b })]);
    const name = x.from ? el("input", { type: "text", ariaLabel: "Name of the new video", placeholder: "Name of the new video (optional)" }) : null;
    const go = el("button", { className: "gold", textContent: x.from ? "Start new video" : "Copy request", onclick: () => libraryAct(async () => {
      go.disabled = true;
      try {
        const r = await call("api/library/use", {}, { id: x.id, values: Object.fromEntries(inputs.map(([b, i]) => [b, i.value])), title: name?.value });
        $("libraryDialog").close();
        if (r.video) await openPath(r.video);
        await copy(r.request, (r.video ? "New video started. " : "") + "The request is copied. Paste it into your assistant (Ctrl+V).");
      } finally { go.disabled = false; }
    }) });
    return el("div", { className: "card" },
      el("b", { textContent: x.name }),
      el("span", { className: "small", textContent: x.from ? `  template from ${x.from.title} V${x.from.number}` : "" }),
      el("p", { textContent: x.text }), ...inputs.map(([, i]) => i), name,
      el("div", { className: "acts" }, go, line("Remove", () => { if (confirm(`Remove "${x.name}"? Your videos aren't touched.`)) libraryAct(async () => { await call("api/library/remove", {}, { id: x.id }); await renderLibrary(); }); })));
  }));
  if (!list.length) $("libraryList").replaceChildren(el("p", { className: "small", textContent: "Nothing here yet." }));
});
$("libraryBtn").onclick = () => openLibrary();
$("libClose").onclick = () => $("libraryDialog").close();
$("libAdd").onclick = () => libraryAct(async () => {
  await call("api/library/add", {}, { name: $("libName").value, text: $("libText").value, from: templateOf ? [info.folder, info.history.key, templateOf.number] : null });
  await openLibrary();
});

/* ---------- the tour: one real round on a sample film ---------- */
const DEMO = "Move the caption up a little";
const para = text => el("p", { textContent: text });
/* One idea in each step, and not more than seven between the first and the last: a new tool gets a small tour of its own, below. at: what the arrow points at, then what else stays bright. before: does the step for you, so you see it happen. */
const STEPS = [
  { title: "Welcome to Cutwillow", next: "Show me how", stay: "Not now",
    text: () => [para("Your AI assistant edits the video. Cutwillow helps you tell it what to fix, and keeps every version safe."), para("Let's try it once on a sample film. It takes a minute, and you can't break anything."), para("No account needed. Your videos stay on this computer.")] },
  { at: ["#playBtn", "#screen"], title: "Watch your video", text: () => [para("Press Play and look for anything you want changed. Here, the caption is too low.")],
    before: () => go(4.4) },
  { at: ["#noteBtn"], title: "Something wrong? Press here", text: () => [para("The video stops, so your assistant knows the exact moment you mean.")] },
  { at: ["#compose", "#screen"], title: "Say what to change", text: () => [para(`Write it in your own words, or ${canTalk ? "press Talk and say it" : "press Windows + H and say it"}. You can also draw on the picture to show where. We did one for you.`)],
    before: () => showDemo(), undo: () => cancelNote() },
  { at: ["#request"], title: "Give it to your assistant", text: () => [para("Press this button, then paste into your assistant, such as Claude Code. It makes the new version for you.")],
    before: async () => { if (pendingAt === null) return; if (openNotes().some(n => n.text === DEMO)) cancelNote(); else { await saveNote(); status(""); } } },
  { at: ["#rail", "#story"], title: "Your new version appears here", text: () => [para("The newest is on top. Older ones stay, so you can always go back."), para("On the right you see what changed. Press Undo beside a change you don't want.")] },
  { at: ["#mCompare", "#screen"], title: "Compare old and new", text: () => [para("Press Compare, then drag the line to see what changed.")],
    before: async () => { how = "wipe"; setCompare(true); go(1.5); slideDemo(); }, after: () => { if (cmp) return watch(me(), 4.4); } },
  { at: ["#quick", "#rulesBtn"], title: "More that Cutwillow can do", text: () => [para("Cut silences and Automatic captions work right here, free and without an assistant."), para("My rules, at the top, keeps what must never change. Each one shows you how when you first open it.")] },
  { title: "You're ready", next: "Open my video", stay: "Stay with the sample", last: true,
    text: () => [el("ol", {}, el("li", { textContent: "Open your video. Cutwillow keeps the original for you." }), el("li", { textContent: canTalk ? "Press T where something is wrong, and say it. Or N to type." : "Press N where something is wrong." }), el("li", { textContent: "Copy the request into your assistant." })), para("The bottom right corner always shows your next step. Help shows this tour again.")] },
];
/* The small tours: shown once, on the person's own video, when a tool is opened for the first time. Help shows them again. */
const SMALL = {
  captions: { name: "Automatic captions", ready: () => words && !words.adding && words.lines.some(x => x.text.trim()), run: () => words || $("captionBtn").click(), wait: "The short tour starts when the words are written.",
    end: () => { if (words) { words.tab = "words"; words.detail = false; renderStory(); $("story").scrollTop = 0; } },
    steps: [
      { at: [".said", "#screen"], title: "The words are written for you", text: () => [para("Click a line to hear it, and type over what is wrong."), para("Read every line. Yellow words are the ones Cutwillow is unsure about, but others can be wrong too.")],
        before: () => { words.tab = "words"; renderStory(); v.pause(); const x = words.lines.find(y => y.text.trim()); if (!captionAt(v.currentTime)) seek(x.start + 0.01); } },
      { at: [".tiles", "#screen"], title: "Choose how they look", text: () => [para("Click a style. You see it on your own video right away."), para("Change this style has the fonts, colors, movement, size and place.")],
        before: () => { words.tab = "style"; words.detail = false; renderStory(); } },
      { at: ["#request .gold"], title: "Save it as a new version", text: () => [para("The video you have stays as it is. You can correct the words or the style later.")] }] },
  silences: { name: "Cut silences", ready: () => quiet && !quiet.cutting && quiet.heard && !quiet.heard.why && pauses().length, run: () => quiet || $("cutBtn").click(),
    steps: [
      { at: [".sil", "#lane"], title: "The pauses it found", text: () => [para("These can go. Untick a pause to keep it, or press Play to hear it.")] },
      { at: ["#request .line", "#request .gold"], title: "Listen first, then cut", text: () => [para("Play the video without the silences. If it sounds good, save it. The video you have stays as it is.")] }] },
  rules: { name: "My rules", ready: () => ruling && !ruling.add && $("ownRule"), run: () => ruling || $("rulesBtn").click(),
    steps: [
      { at: ["#story .must"], title: "What must stay?", text: () => [para("Switch it on once. Cutwillow checks every new version, and says so if it sees that one is broken.")] },
      { at: ["#ownRule"], title: "Write your own rules", text: () => [para("Your assistant gets them with every request."), para("Do you make different kinds of videos? Keep a set of rules for each, at the top.")] }] },
};
/* Shown once after an update, to people who had Cutwillow already. A release with something new in it gets a new version and a new list here; tour: a small tour. */
const NEWS = { version: "0.6.0", list: [
  { title: "Automatic captions", text: "Written from the voice, in six styles", tour: "captions" },
  { title: "My rules", text: "What must stay the same in every version", tour: "rules" },
  { title: "Cut silences", text: "Now a button of its own, under your video", tour: "silences" },
  { title: "Undo one change", text: "Press Undo beside it, also from earlier versions" },
  { title: "Copy notes", text: "A list with times, for a client or an editor" }] };
const shown = new Set();      // small tours and news that were seen, kept by the helper
function remember(name) { shown.add(name); call("api/tour", {}, { shown: name }).catch(() => {}); }
let small = null;      // the small tour on screen
/* A tool was opened and has something to show. The first time, its small tour starts by itself. */
function firstTime(name) {
  if (shown.has(name) || touring() || document.querySelector("dialog[open]") || !SMALL[name].ready()) return;
  small = SMALL[name]; tourSteps = small.steps; tourBack = null;
  remember(name);
  v.pause(); menu(false); closeNews(); status("");
  $("tour").hidden = false;
  showStep(0);
}
/* From Help or What's new: open the tool on the person's own video, and show its small tour again. */
async function showTool(name) {
  $("help").hidePopover(); $("newsDialog").close();
  shown.delete(name);
  if (!info) return status(`Open a video first. Then press ${SMALL[name].name}, and you see how it works.`);
  if (pendingAt !== null && ($("noteText").value.trim() || shapes.length)) return status("Save or cancel your note first.");
  if (cmp || old) await watch(ver(info.history.current));
  if (SMALL[name].ready()) return firstTime(name);
  SMALL[name].run();
  if (SMALL[name].wait && !touring()) status(SMALL[name].wait);
}
function showNews() {
  $("help").hidePopover(); remember("news-" + NEWS.version);
  $("newsHave").textContent = `You have version ${updates.version}. Your videos and versions are as you left them.`;
  $("newsList").replaceChildren(...NEWS.list.map(x => el("li", {}, el("div", {}, el("b", { textContent: x.title }), el("small", { textContent: x.text })), x.tour ? el("button", { textContent: "Show me", ariaLabel: `Show me ${x.title}`, onclick: () => showTool(x.tour) }) : null)));
  $("newsDialog").showModal();
}
$("newsOk").onclick = () => $("newsDialog").close();
$("helpNews").onclick = showNews;
for (const b of document.querySelectorAll("[data-tour]")) b.onclick = () => showTool(b.dataset.tour);
async function showDemo() { await startNote(); $("noteText").value = DEMO; shapes = [{ tool: "box", points: [[0.225, 0.75], [0.775, 0.91]] }]; showInk(); }
let tourAt = -1, tourBack = null, tourBusy = false, tourSteps = STEPS;
const touring = () => tourAt >= 0;
async function slideDemo() {      // the line moves by itself for a moment, to show what it does
  const until = performance.now() + 2400, mine = tourAt;
  if (matchMedia("(prefers-reduced-motion:reduce)").matches) return;
  const move = now => {
    if (tourAt !== mine || !cmp) return;
    wipe = 50 + 30 * Math.sin(Math.max(0, until - now) / 2400 * Math.PI * 2);
    $("picA").style.clipPath = `inset(0 ${100 - wipe}% 0 0)`; $("wipeBar").style.left = wipe + "%"; $("wipe").value = wipe;
    if (now < until) requestAnimationFrame(move);
  };
  requestAnimationFrame(move);
}
async function startTour() {
  if (touring()) return;
  menu(false); $("help").hidePopover(); closeNews(); cancelNote();
  small = null; tourSteps = STEPS;
  tourBack = info && !info.sample ? { path: info.path, at: v.currentTime } : null;
  $("tour").hidden = false;
  await showStep(0);
}
async function showStep(i) {
  if (tourBusy) return;
  tourBusy = true;
  try {
    const s = tourSteps[i];
    if (!small && i === 1 && !info?.sample) {
      const r = await call("api/tour", {}, {});
      await openPath(r.video);
      if (info?.path !== r.video) throw new Error("The sample film couldn't be opened.");
      if (document.body.classList.contains("focus")) togglePanels();
      if (v.readyState < 2) await new Promise(ok => { v.addEventListener("loadeddata", ok, { once: true }); setTimeout(ok, 5000); });
    }
    tourAt = i;
    await s.before?.();
    const steps = small ? tourSteps.length : STEPS.length - 2, inside = !!small || i > 0 && !s.last, at = small ? i + 1 : i;
    $("dots").replaceChildren(...(inside ? Array.from({ length: steps }, (_, n) => el("i", { className: n + 1 === at ? "on" : n + 1 < at ? "past" : "" })) : []));
    $("dots").setAttribute("aria-label", inside ? `Step ${at} of ${steps}` : ""); $("dots").hidden = !inside;
    $("tipTitle").textContent = s.title; $("tipText").replaceChildren(...s.text());
    $("tipNextText").textContent = s.last && tourBack ? "Back to my video" : s.next || (small && at === steps ? "Done" : "Next");
    $("tipStay").textContent = s.stay || ""; $("tipStay").hidden = !s.stay; $("tipBack").hidden = !inside || !i; $("tipLogo").hidden = !!s.at;
    $("tip").classList.toggle("wide", !s.at);
    placeTip(true);
    for (const x of [$("tip"), $("point")]) { x.classList.remove("new"); void x.getBoundingClientRect(); x.classList.add("new"); }
    $("tour").classList.add("moving");      // from now on the light and the card glide to the next place
    $("tipNext").focus({ preventScroll: true });
  } catch (e) { tourBusy = false; await endTour(); status(e.message); }
  tourBusy = false;
}
function placeTip(scroll) {
  if (!touring()) return;
  const lit = (tourSteps[tourAt].at || []).map(q => document.querySelector(q)).filter(t => t?.getClientRects().length), tip = $("tip"), W = innerWidth, H = innerHeight, gap = 92;
  if (scroll) lit.forEach(t => t.scrollIntoView({ block: "nearest" }));
  const boxes = lit.map(t => { const r = t.getBoundingClientRect(); return { l: Math.max(3, r.left - 6), t: Math.max(3, r.top - 6), r: Math.min(W - 3, r.right + 6), b: Math.min(H - 3, r.bottom + 6) }; }).filter(x => x.r > x.l && x.b > x.t);
  /* Always two holes, so the light can glide from one step to the next. An unused one has no size. */
  const none = { l: W / 2, t: H / 2, r: W / 2, b: H / 2 }, holes = [boxes[0] || none, boxes[1] || none];
  const hole = x => { const c = Math.min(12, (x.r - x.l) / 2, (x.b - x.t) / 2); return `M${x.l + c} ${x.t}H${x.r - c}a${c} ${c} 0 0 1 ${c} ${c}V${x.b - c}a${c} ${c} 0 0 1 ${-c} ${c}H${x.l + c}a${c} ${c} 0 0 1 ${-c} ${-c}V${x.t + c}a${c} ${c} 0 0 1 ${c} ${-c}Z`; };
  $("dim").style.clipPath = `path(evenodd, "M0 0H${W}V${H}H0Z${holes.map(hole).join("")}")`;
  document.querySelectorAll(".spot").forEach((s, i) => { const x = holes[i]; s.hidden = !boxes[i]; Object.assign(s.style, { left: x.l + "px", top: x.t + "px", width: x.r - x.l + "px", height: x.b - x.t + "px" }); });
  /* The card goes near what the arrow points at, with room for the arrow, where it covers the least. */
  const w = tip.offsetWidth, h = tip.offsetHeight, aim = boxes[0], places = [];
  const fit = (n, most) => Math.min(Math.max(12, n), Math.max(12, most));
  const over = (l, t, x) => Math.max(0, Math.min(l + w, x.r) - Math.max(l, x.l)) * Math.max(0, Math.min(t + h, x.b) - Math.max(t, x.t));
  if (!aim) places.push([(W - w) / 2, (H - h) / 2]);
  else {
    const mx = (aim.l + aim.r) / 2, my = (aim.t + aim.b) / 2;
    for (const y of [my - h / 2, my - h - 24, my + 24]) places.push([aim.r + gap, y], [aim.l - gap - w, y]);
    for (const x of [mx - w / 2, mx - w - 40, mx + 40]) places.push([x, aim.t - gap - h], [x, aim.b + gap]);
  }
  const cost = ([l, t]) => boxes.reduce((s, x, i) => s + over(l, t, x) * (i ? 1 : 50), 0);
  const [l, t] = places.map(([l, t]) => [fit(l, W - w - 12), fit(t, H - h - 12)]).reduce((best, q) => cost(q) < cost(best) - 1 ? q : best);
  tip.style.left = l + "px"; tip.style.top = t + "px";
  drawArrow({ l, t, r: l + w, b: t + h }, aim);
}
/* A curved arrow from the card to the edge of what it is about. */
function drawArrow(from, to) {
  const near = (n, a, b) => Math.min(Math.max(n, a), b), mid = x => [(x.l + x.r) / 2, (x.t + x.b) / 2];
  const show = (d, tip) => { $("pointLine").setAttribute("d", d); $("pointTip").setAttribute("d", tip); };
  if (!to) return show("", "");
  const across = from.l >= to.r || from.r <= to.l, [fx, fy] = mid(from), [tx, ty] = mid(to);
  const inset = (a, b) => Math.min(26, (b - a) / 2);
  let sx, sy, ex, ey, bx, by;      // start, end, and the bend between them
  if (across) {
    const right = from.l >= to.r;
    sx = right ? from.l : from.r; ex = right ? to.r + 7 : to.l - 7;
    ey = near(fy, to.t + inset(to.t, to.b), to.b - inset(to.t, to.b)); sy = near(ey + (ey > fy ? -34 : 34), from.t + 24, from.b - 24);
    bx = (sx + ex) / 2; by = ey;
  } else {
    const below = from.t >= to.b;
    if (!below && from.b > to.t) return show("", "");      // the card had to cover it
    sy = below ? from.t : from.b; ey = below ? to.b + 7 : to.t - 7;
    ex = near(fx, to.l + inset(to.l, to.r), to.r - inset(to.l, to.r)); sx = near(ex + (ex > fx ? -44 : 44), from.l + 30, from.r - 30);
    bx = ex; by = (sy + ey) / 2;
  }
  const turn = Math.atan2(ey - by, ex - bx), wing = side => `${ex - 13 * Math.cos(turn + side)} ${ey - 13 * Math.sin(turn + side)}`;
  show(`M${sx} ${sy}Q${bx} ${by} ${ex} ${ey}`, `M${wing(0.55)}L${ex} ${ey}L${wing(-0.55)}`);
}
async function moveTour(by) {
  if (tourBusy || !touring()) return;
  const s = tourSteps[tourAt];
  if (small && !tourSteps[tourAt + by]) return by > 0 ? endTour() : undefined;
  if (by > 0 && s.last) { await endTour(false); return tourBack ? openPath(tourBack.path, tourBack.at) : pick(); }
  await s.after?.();
  if (by < 0) await s.undo?.();
  await showStep(tourAt + by);
}
async function endTour(goBack = true) {
  const s = tourSteps[tourAt], left = tourAt;
  tourAt = -1; $("tour").hidden = true; $("tour").classList.remove("moving");
  if (small) { const { end } = small; small = null; tourSteps = STEPS; return end?.(); }
  await s?.after?.();
  if (pendingAt !== null) cancelNote();
  call("api/tour", {}, { done: true }).catch(() => {});
  if (goBack && tourBack && !(s?.last)) await openPath(tourBack.path, tourBack.at);
  else if (!left) $("pickBtn").focus();
}
$("tipNext").onclick = () => moveTour(1);
$("tipBack").onclick = () => moveTour(-1);
$("tipSkip").onclick = $("tipStay").onclick = () => endTour();
document.querySelectorAll(".spot").forEach(s => { s.onclick = () => moveTour(1); });
$("helpTour").onclick = startTour;
addEventListener("resize", () => placeTip(false));
$("tour").addEventListener("keydown", e => {
  if (e.key === "Tab") {      // stay inside the card
    const all = [...$("tip").querySelectorAll("button:not([hidden])")], i = all.indexOf(document.activeElement);
    e.preventDefault(); all[(i + (e.shiftKey ? -1 : 1) + all.length) % all.length].focus();
  }
});

/* ---------- the Help menu, a new version, and the star ---------- */
let updates = null;      // the choices the helper keeps: { on, version, ask, star }
const keep = body => call("api/update", {}, body);
function closeNews() { $("news").hidden = true; }
/* A small card in the corner. It waits for an answer and never gets in the way of the video. */
/* shut: what the X does. Without it there is no X. */
function news(title, text, acts, shut) {
  $("newsTitle").textContent = title; $("newsText").replaceChildren(...text);
  $("newsActs").replaceChildren(...Object.entries(acts).map(([name, run], i) => el("button", { className: i ? "quiet" : "gold", textContent: name, onclick: () => Promise.resolve(run()).catch(e => status(e.message)) })));
  $("newsShut").hidden = !shut; $("newsShut").onclick = () => Promise.resolve(shut()).catch(e => status(e.message));
  $("news").hidden = false;
}
/* The newest release on GitHub: a plain question, with nothing in it about the person, their videos or this copy. */
async function newest() {
  const r = await fetch(updates.ask, { credentials: "omit", referrerPolicy: "no-referrer", cache: "no-store", signal: AbortSignal.timeout(8000) });
  if (!r.ok) throw new Error("GitHub didn't answer.");
  const d = await r.json();
  if (!d.assets?.some(x => x.name === "Cutwillow-Setup.exe")) throw new Error("That release isn't ready.");
  return d;
}
/* asked: the person pressed the button, so it answers even when there is nothing new. Otherwise it stays quiet. */
async function checkNew(asked) {
  if (!asked && !updates.on) return;
  let d;
  try { d = await newest(); } catch { if (asked) status("Couldn't reach GitHub. Check your internet connection and try again."); return; }
  const { new: n, rest } = await keep({ found: d.tag_name });
  if (!n) { if (asked) status(`You have the newest version, ${updates.version}.`); return; }
  $("newBtn").hidden = false; $("newBtn").onclick = () => tellNew(n, d.body);
  if (asked || !rest && !touring()) tellNew(n, d.body);
}
/* One line about it: the first sentence of the first point in the release notes. The rest is behind "What's new". */
function tellNew(n, body) {
  const point = String(body || "").split("\n").find(x => /^[-*] /.test(x))?.slice(2).replace(/[`*]/g, "").trim().replace(/^(.+?[.!?])\s.*$/, "$1");
  news(`Cutwillow ${n} is ready`, [para(point || `You have ${updates.version}.`)],
  { [updates.self ? "Update now" : "Download"]: updates.self ? () => updateNow(n) : byHand,
    "What's new": () => keep({ get: "notes" }) },
  () => { closeNews(); return keep({ later: n }); });
}
/* The normal download in the browser: for copies that can't replace themselves, and when Update now didn't work. */
async function byHand() {
  const { installer } = await keep({ get: "app" });
  if (!installer) return closeNews();
  news("Your download has started", [el("ol", {}, el("li", { textContent: "Look for Cutwillow-Setup.exe in your browser's downloads." }), el("li", { textContent: "If Edge says it isn't commonly downloaded, point at the file and choose the three dots (...), then Keep. If it asks again, choose Show more or the small arrow, then Keep anyway." }), el("li", { textContent: "Close this window, then open that file." }), el("li", { textContent: "If Windows says it protected your PC, choose More info, then Run anyway." })), para("Your videos, notes and versions stay as they are.")], { "OK": closeNews });
}
/* Update now: the helper downloads and checks the new version, then this window waits while it is installed. */
let fetching = false, leaving = false;
const unfinished = () => pendingAt !== null || talk ? "Finish your note first." : savingNote || quiet || words || ruling || touring() || document.querySelector("dialog[open]") || document.activeElement?.id === "why" ? "Finish what you're doing first." : "";
async function updateNow(n) {
  if (fetching) return;
  fetching = true;
  const shown = el("p"), bar = el("i"), show = () => news(`Downloading Cutwillow ${n}`, [shown, el("div", { className: "bar" }, bar)], {}, async () => { closeNews(); fetching = false; await keep({ now: "stop" }); });
  const again = $("newBtn").onclick;
  try {
    let d = await keep({ now: "start" });
    shown.textContent = "You can keep working."; show(); $("newBtn").onclick = show;
    while (fetching && d.stage === "downloading") {
      if (d.size) { n = d.version; $("newsTitle").textContent = `Downloading Cutwillow ${n}`; bar.style.width = d.got / d.size * 100 + "%"; shown.textContent = `${Math.floor(d.got / 1e6)} of ${size(d.size)}. You can keep working.`; }
      await pause(500);
      d = await call("api/update/progress");
    }
    if (!fetching) return void ($("newBtn").onclick = again);
    if (d.stage !== "ready") throw new Error(d.error);
    $("newBtn").onclick = () => readyNow(n, "");
    if (unfinished() || !v.paused) readyNow(n, unfinished()); else await restartNow(n);
  } catch (e) { $("newBtn").onclick = again; updateFailed(e.message); }
  finally { fetching = false; }
}
const readyNow = (n, why) => news(`Cutwillow ${n} is downloaded`, [para(`${why} Cutwillow closes for a moment to install it, then opens again.`.trim())], { "Restart now": () => restartNow(n) }, closeNews);
const updateFailed = why => news("The update didn't work", [para(`${why} You can download it in your browser instead. Nothing of yours has changed.`.trim())], { "Download": byHand }, closeNews);
async function restartNow(n) {
  const why = unfinished();
  if (why) return readyNow(n, why);
  closeNews(); v.pause(); a.pause();
  $("updatingTitle").textContent = `Installing Cutwillow ${n}`; $("updating").showModal(); leaving = true;
  try { await keep({ now: "restart" }); }
  catch (e) {
    const d = await call("api/update/progress").catch(() => null);      // no answer at all: the installer already closed the helper
    if (d) { leaving = false; $("updating").close(); return d.stage === "ready" ? readyNow(n, e.message) : updateFailed(e.message); }
  }
  let gone = false;
  for (const end = Date.now() + 300000; Date.now() < end; await pause(700)) {
    try {
      const r = await fetch(url("api/ping", { w: windowId }), { signal: AbortSignal.timeout(3000) }), d = await r.json();
      if (gone || d.version !== updates.version) return location.reload();
    } catch { gone = true; }
  }
  $("updatingTitle").textContent = "Cutwillow didn't come back";
  $("updating").querySelector("p").textContent = "Close this window and open Cutwillow from its icon. If that doesn't work, download it again from cutwillow.com. Your videos, notes and versions are still there.";
  $("updating").querySelector(".bar").hidden = true;
}
$("updating").addEventListener("cancel", e => e.preventDefault());
/* Once ever, after a third version of the person's own video, and only while nothing is going on. */
let lastTouch = performance.now();
for (const kind of ["pointerdown", "pointermove", "keydown", "wheel"]) addEventListener(kind, () => { lastTouch = performance.now(); }, { passive: true, capture: true });
function maybeStar() {
  const calm = performance.now() - lastTouch > 8000 && performance.now() > 120000 && !document.hidden && v.paused && !cmp && !talk && pendingAt === null;
  if (!calm || !updates?.star || !info || info.sample || all().length < 3 || touring() || document.querySelector("dialog[open]") || !$("news").hidden || !$("newBtn").hidden || !$("toast").hidden) return;
  updates.star = false; keep({ star: false }).catch(() => {});
  news("Is Cutwillow useful to you?", [para("A star on GitHub helps other people find it.")], { "Star on GitHub": () => { closeNews(); return keep({ star: true }); }, "No thanks": closeNews });
}
$("help").addEventListener("toggle", e => {
  if (e.newState !== "open") return;
  const r = $("helpBtn").getBoundingClientRect();
  $("help").style.top = r.bottom + 6 + "px"; $("help").style.right = Math.max(8, innerWidth - r.right) + "px";
});
$("helpNew").onclick = () => { $("help").hidePopover(); if (updates) checkNew(true); };
$("helpStar").onclick = () => { $("help").hidePopover(); if (updates) updates.star = false; keep({ star: true }).catch(e => status(e.message)); };
$("updatesOn").onchange = async e => {
  try { updates = await keep({ on: e.target.checked }); if (!updates.on) { closeNews(); $("newBtn").hidden = true; } }
  catch (x) { e.target.checked = !e.target.checked; status(x.message); }
};

/* ---------- keyboard ---------- */
document.addEventListener("keydown", e => {
  if (touring()) {
    if (e.key === "Escape") endTour();
    else if (e.key === "ArrowRight") moveTour(1);
    else if (e.key === "ArrowLeft" && tourAt && !tourSteps[tourAt].last) moveTour(-1);
    return;
  }
  if (document.querySelector("dialog[open]")) return;
  const k = e.key.toLowerCase();
  if (e.target.isContentEditable) return;
  if (/^(TEXTAREA|INPUT|SELECT)$/.test(e.target.tagName) && e.target.type !== "range") {
    if (e.target.id === "noteText") {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); saveNote(); }
      if (e.key === "Escape") { cancelNote(); e.target.blur(); }
      if (k === "z" && (e.ctrlKey || e.metaKey) && !e.target.value && shapes.length) { e.preventDefault(); undo(); }
    }
    return;
  }
  if (k === "o" && e.ctrlKey) { e.preventDefault(); return pick(); }
  if (!info || e.ctrlKey || e.altKey || e.metaKey) return;
  if (k === "escape" && talk) { stopTalk(false); return $("noteText").focus(); }      // only the recording goes, not the note
  if (k === "escape" && pendingAt !== null) return cancelNote();
  if (k === "escape" && quiet) return closeSilence();
  if (k === "escape" && words) return closeWords();
  if (k === "escape" && ruling && !ruling.busy) return closeRules();
  if (e.target.type === "range" && k.startsWith("arrow")) return;      // the slider moves
  const does = { n: startNote, t: () => talk ? stopTalk() : startTalk(), d: () => draw(lastTool), f: togglePanels, x: flip, m: nextSound, " ": toggle, arrowleft: () => jump(-5), arrowright: () => jump(5),
    ",": () => step(-1), ".": () => step(1) }[k];
  if (does && !(k === " " && e.target.tagName === "BUTTON")) { e.preventDefault(); does(); }
});

/* Check in every few seconds: keeps the helper alive and shows versions and fixes an assistant just saved. */
setInterval(async () => {
  if (leaving) return;
  try {
    if (!info) return void await call("api/ping");
    maybeStar();
    const path = info.path, d = await call("api/open", { path, refresh: 1 });
    if (!info || info.path !== path || document.querySelector("dialog[open]") || document.activeElement?.id === "why" || touring()) return;
    const { stamp } = info, before = all().length, had = new Set(info.videos.map(f => f.path));
    if (JSON.stringify(d) === JSON.stringify(info)) return;
    const wasOld = old?.number;
    info = d;
    if (d.stamp !== stamp) { quiet = ruling = words = null; if (!d.history) replaced.add(path); }
    if (wasOld) old = ver(wasOld) || null;
    if (cmp && !(ver(cmp.a) && ver(cmp.b))) cmp = null;
    render();
    if (d.stamp !== stamp && !old && !cmp && pendingAt === null) { load(); status(d.history ? "The file changed, so it was loaded again." : "Another program changed this file before Cutwillow made a copy. You see it as it is now."); }
    else if (before && all().length > before) {
      const x = all().at(-1);
      status(`V${x.number} was just saved: ${x.summary}`, { "See it": () => watch(x, 0), [`Compare with ${isFirst(parent(x)) ? "the original" : named(parent(x))}`]: () => compareNew(x) });
    } else {
      const f = d.videos.find(f => !had.has(f.path) && !all().some(x => x.file === f.name));
      if (f) status(`A new video is in this folder: ${f.name}`, { "Open it": () => openPath(f.path) });
    }
  } catch (e) { if (!leaving) status(e.message); }
}, 5000);

(async () => {
  const { seen, shown: had } = await call("api/tour");
  for (const x of had) shown.add(x);
  if (!seen) remember("news-" + NEWS.version);      // for a new person everything is new, and the first tour shows it
  const fresh = !shown.has("news-" + NEWS.version);
  updates = await call("api/update");
  $("helpVersion").textContent = updates.version; $("updatesOn").checked = updates.on;
  const { updated } = updates, told = () => { if (fresh) showNews(); else if (updated?.done) status(`Cutwillow is now version ${updates.version}.`); };
  if (seen) checkNew().catch(() => {}).then(() => { if (updated && !updated.done) updateFailed("The new version wasn't installed."); });      // not on the very first opening: that one starts with the tour, and is new anyway
  if (qs.get("video")) {
    await openPath(qs.get("video")); told();
    if (!seen) startTour();
    return;
  }
  told();
  if (!seen) startTour();
  const r = await call("api/recent");
  if (r.length) $("recent").replaceChildren("Recent videos", ...r.slice(0, 5).map(p => el("button", { textContent: base(p), title: p, onclick: () => openPath(p) })));
})();
