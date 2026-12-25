/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
import { h, $, $$, api, fmt, state, APPS, on, emit, toast, ctxMenu, dlg, icon, tile, sw, openWith, esc, visible } from "./core.js";
import { openWindow, wins, wm, switchDesk, tile as tileWins, snapKey, cycle, layout, moveToDesk } from "./wm.js";
import "../apps/system.js"; import "../apps/security.js"; import "../apps/office.js"; import "../apps/pim.js"; import "../apps/web_ai.js"; import "../apps/creative.js"; import "../apps/data.js"; import "../apps/experiment.js"; import "../apps/admin.js"; import "../apps/publisher.js"; import "../apps/aimanager.js"; import "../apps/scholar.js";

const PIN = ["files", "web", "write", "grid", "notes", "terminal", "sentinel", "ai", "settings"];
let installedApps = [];
export async function launch(id, args = {}) {
  let def = APPS.get(id);
  if (!def && id.startsWith("x:")) def = APPS.get("storeapp");
  if (!def) return toast("App not found", id, "warn");
  if (def.singleton) { const w = wins.find((w) => w.appId === id); if (w) { if (w.desk !== wm.desk) switchDesk(w.desk); w.focus(); def.onArgs?.(w, args); return w; } }
  $("#launch")?.remove();
  return openWindow({ appId: id, title: def.name, w: def.w, h: def.h, args, build: (body, win) => def.open({ el: body, win, args }) });
}
on("open-app", (d) => launch(d.id, d.args || {}));
on("open-path", (p) => openWith(p));

// ---------- settings application ----------
export function applySettings(s) {
  state.settings = s; const r = document.documentElement;
  r.dataset.theme = s.theme === "auto" ? (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark") : s.theme; r.dataset.accent = s.accent; r.dataset.motion = s.animations ? "full" : "reduced";
  document.body.dataset.wall = s.wallpaper; document.body.dataset.dock = s.dock === "left" ? "left" : "bottom"; r.style.setProperty("--fs", s.font_scale || 1);
  renderWidgets(); renderIcons();
}
export async function saveSettings(p) { applySettings(await api.post("/api/settings", p)); }
export function applyAccessibility(a) {
  const p = a.profiles[a.active] || {}; const r = document.documentElement;
  r.style.setProperty("--fs", (state.settings.font_scale || 1) * (p.scale || 1)); r.dataset.contrast = p.contrast === "high" ? "high" : "normal";
  if (p.motion === "reduced") r.dataset.motion = "reduced"; r.dataset.focus = p.focus_ring ? "on" : "off"; r.dataset.font = p.dyslexic_font ? "dyslexic" : "";
}

// ---------- taskbar ----------
const bar = $("#bar");
const clock = h("span", { class: "sm" });
const bell = h("button", { class: "tray", "aria-label": "Notifications", onclick: () => toggleNC() }, h("span", { html: icon("bell") }), h("span", { id: "ncount" }));
const shield = h("button", { class: "tray", "aria-label": "Security status", onclick: () => launch("sentinel") }, h("span", { html: icon("shield") }));
const batt = h("button", { class: "tray", onclick: () => toggleCC() }, h("span", { html: icon("battery") }), h("span", { class: "sm" }));
const net = h("button", { class: "tray", "aria-label": "Quick settings", onclick: () => toggleCC() }, h("span", { html: icon("wifi") }), h("span", { html: icon("volume") }));
const deskSw = h("div", { class: "flex", style: { gap: "2px" } });
const tasks = h("div", { id: "tasks" });
function renderBar() {
  tasks.innerHTML = "";
  const running = new Map(); wins.forEach((w) => { (running.get(w.appId) || running.set(w.appId, []).get(w.appId)).push(w); });
  const ids = [...PIN, ...[...running.keys()].filter((k) => !PIN.includes(k))];
  for (const id of ids) {
    const d = APPS.get(id); if (!d) continue; const ws = running.get(id) || [];
    const b = h("button", { class: "bb" + (ws.length ? " run" : "") + (ws.some((w) => w === wm.focused) ? " act" : ""), title: d.name, "aria-label": d.name,
      onclick: () => { if (!ws.length) return launch(id); const f = ws.find((w) => w === wm.focused); if (f) f.minimize(); else (ws[ws.length - 1].desk !== wm.desk && switchDesk(ws[ws.length - 1].desk), ws[ws.length - 1].focus()); },
      oncontextmenu: (e) => { e.preventDefault(); ctxMenu(e.clientX, e.clientY, [{ label: "New window", run: () => (d.singleton ? launch(id) : openWindow({ appId: id, title: d.name, w: d.w, h: d.h, build: (b, w) => d.open({ el: b, win: w, args: {} }) })) }, ...ws.map((w) => ({ label: "Close: " + w.title.slice(0, 28), run: () => w.close() }))]); } }, h("span", { html: tile(d.icon, 34) }));
    tasks.append(b);
  }
  deskSw.innerHTML = ""; for (let i = 0; i < wm.desks; i++) deskSw.append(h("button", { class: "tray", style: { padding: "2px 7px", color: i === wm.desk ? "var(--accent)" : "var(--muted)", fontWeight: i === wm.desk ? 700 : 400 }, title: "Workspace " + (i + 1), onclick: () => switchDesk(i) }, i + 1));
}
bar.append(h("button", { class: "bb", id: "lbtn", title: "TRINITY Launch Center (Super)", "aria-label": "Launch Center", onclick: () => toggleLaunch() }, h("span", { html: tile("compass", 36), style: { filter: "hue-rotate(0deg)" } })),
  h("button", { class: "bb", title: "Search & Intent (Ctrl+Space)", "aria-label": "Search", onclick: () => openSearch() }, h("span", { html: icon("search", "ico") })), tasks, h("div", { class: "sp" }),
  h("div", { id: "tray" }, deskSw, h("button", { class: "tray", title: "Tile windows", onclick: tileWins, "aria-label": "Tile windows" }, "▦"), shield, net, batt, h("button", { class: "tray", onclick: () => toggleNC() }, clock), bell));
on("wm-change", renderBar);
setInterval(() => (clock.textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) + "  " + new Date().toLocaleDateString([], { day: "numeric", month: "short" })), 1000);

// ---------- flyouts ----------
function closeFly(except) { ["#launch", "#cc", "#nc"].forEach((s) => s !== except && $(s)?.remove()); }
function toggleLaunch() {
  if ($("#launch")) return closeFly();
  closeFly(); const q = h("input", { placeholder: "Search apps…", style: { width: "100%", marginBottom: "10px" } }); const g = h("div", { class: "grid-apps" });
  const draw = () => {
    g.innerHTML = ""; const f = q.value.toLowerCase(); const cats = {};
    [...APPS.values()].filter((a) => visible(a) && a.name.toLowerCase().includes(f)).forEach((a) => (cats[a.cat] ||= []).push(a));
    for (const [c, l] of Object.entries(cats)) { g.append(h("div", { class: "cat" }, c)); l.forEach((a) => g.append(h("button", { class: "app-t", onclick: () => launch(a.id) }, h("span", { html: tile(a.icon, 46) }), a.name))); }
    installedApps.filter((a) => a.name.toLowerCase().includes(f)).forEach((a, i) => { if (!i) g.append(h("div", { class: "cat" }, "Store apps")); g.append(h("button", { class: "app-t", onclick: () => launch("x:" + a.id, a) }, h("span", { class: "ti", style: { width: "46px", height: "46px", background: "var(--panel2)", fontSize: "24px" } }, a.icon || "◼"), a.name)); });
  };
  q.oninput = draw; q.onkeydown = (e) => { if (e.key === "Enter") { const t = $(".app-t", g); t && t.click(); } if (e.key === "Escape") closeFly(); };
  const el = h("div", { class: "flyout", id: "launch" }, q, g, h("div", { class: "flex", style: { justifyContent: "space-between", marginTop: "10px" } },
    h("span", { class: "muted sm" }, "TRINITY OS · " + (state.user || "Guest")), h("span", { class: "flex" }, h("button", { onclick: () => { closeFly(); lock(); } }, "Lock"), h("button", { onclick: () => { closeFly(); powerMenu(); } }, "Power"))));
  document.body.append(el); draw(); q.focus();
}
async function toggleCC() {
  if ($("#cc")) return closeFly(); closeFly();
  const c = await api.get("/api/control").catch(() => ({ capabilities: {} })), hw = await api.get("/api/health");
  const tg = (ico, label, on_, fn) => { const b = h("button", { class: "tg" + (on_ ? " on" : ""), onclick: async () => { await fn(); b.classList.toggle("on"); } }, h("span", { html: icon(ico) }), label); return b; };
  const slider = (ico, label, val, key, ok) => h("div", { class: "flex" }, h("span", { html: icon(ico) }), h("input", { type: "range", min: 0, max: 100, value: val ?? 50, disabled: !ok, title: ok ? label : label + " control not available on this device", onchange: (e) => api.post("/api/control/set", { key, value: +e.target.value }) }));
  const prof = h("select", { onchange: (e) => api.post("/api/control/set", { key: "profile", value: e.target.value }).then(() => toast("Power profile", e.target.value)) }, ["performance", "quiet", "battery-saving", "presentation", "creative-work"].map((p) => h("option", { value: p, selected: p === (state.settings.power_profile === "auto" ? "quiet" : state.settings.power_profile) }, p)));
  const el = h("div", { class: "flyout", id: "cc" },
    h("div", { class: "tgl" },
      tg("wifi", "Wi-Fi", true, () => api.post("/api/control/set", { key: "wifi_power", value: true }).then((r) => !r.ok && toast("Wi-Fi", r.note, "warn"))),
      tg("bluetooth", "Bluetooth", false, () => api.post("/api/control/set", { key: "bluetooth", value: true }).then((r) => !r.ok && toast("Bluetooth", r.note, "warn"))),
      tg("moon", "Quiet mode", state.settings.dnd, () => saveSettings({ dnd: !state.settings.dnd })),
      tg("moon", "Dark mode", state.settings.theme !== "light", () => saveSettings({ theme: state.settings.theme === "light" ? "dark" : "light" })),
      tg("focus", "Focus", document.body.classList.contains("focusmode"), () => setFocus(!document.body.classList.contains("focusmode"))),
      tg("lock", "Lock", false, () => { closeFly(); lock(); })),
    slider("volume", "Volume", c.volume, "volume", c.capabilities.volume), slider("settings", "Brightness", c.brightness, "brightness", c.capabilities.brightness),
    h("div", { class: "flex" }, h("span", { class: "muted sm" }, "Power profile"), h("span", { class: "grow" }), prof),
    h("div", { class: "kpi" }, h("div", {}, h("b", {}, hw.cpu_percent + "%"), h("span", {}, "CPU")), h("div", {}, h("b", {}, fmt.bytes(hw.mem_used)), h("span", {}, "Memory")), h("div", {}, h("b", {}, hw.battery ? hw.battery.percent + "%" : "AC"), h("span", {}, "Power"))),
    h("div", { class: "flex" }, h("button", { class: "grow", onclick: () => { closeFly(); launch("settings"); } }, "All settings"), h("button", { onclick: () => { closeFly(); powerMenu(); } }, "Power")));
  document.body.append(el);
}
let seenNotifs = []; let lastN = 0;
async function toggleNC() {
  if ($("#nc")) return closeFly(); closeFly();
  const el = h("div", { class: "flyout", id: "nc" }, h("div", { class: "flex", style: { marginBottom: "8px" } }, h("b", { class: "grow" }, "Notifications"), h("button", { onclick: () => { seenNotifs = []; updateCount(); $("#nc .list").innerHTML = '<div class="muted">All clear</div>'; } }, "Clear"), h("button", { class: state.settings.dnd ? "pri" : "", onclick: (e) => saveSettings({ dnd: !state.settings.dnd }).then(() => e.target.classList.toggle("pri")) }, "Quiet")), h("div", { class: "list", style: { overflow: "auto" } }));
  const l = $(".list", el); const byApp = {}; seenNotifs.slice().reverse().forEach((n) => (byApp[n.app] ||= []).push(n));
  if (!seenNotifs.length) l.append(h("div", { class: "muted", style: { padding: "20px", textAlign: "center" } }, "All clear"));
  for (const [app, ns] of Object.entries(byApp)) { l.append(h("div", { class: "cat", style: { margin: "6px 0" } }, app)); ns.forEach((n) => l.append(h("div", { class: "notif " + n.level }, h("b", {}, n.title), h("div", { class: "sm" }, n.body), h("small", {}, fmt.ago(n.t)), n.actions?.map((a) => h("button", { class: "ghost sm", onclick: () => { a.open && launch(a.open); a.url && launch("web", { url: a.url }); closeFly(); } }, a.label))))); }
  document.body.append(el);
}
function updateCount() { $("#ncount").textContent = seenNotifs.length || ""; }
async function pollNotifs() {
  try { const r = await api.get("/api/notifications", { since: lastN }); lastN = r.t; for (const n of r.items) { seenNotifs.push(n); seenNotifs = seenNotifs.slice(-100); toast(n.title, n.body, n.level); } updateCount(); } catch {}
}
async function pollStatus() {
  try {
    const s = await api.get("/api/sentinel/status"); shield.style.color = s.score >= 80 ? "var(--ok)" : s.score >= 50 ? "var(--warn)" : "var(--danger)"; shield.title = "Security score " + s.score;
    const hw = await api.get("/api/health"); $(".sm", batt).textContent = hw.battery ? hw.battery.percent + "%" : "";
  } catch {}
}
function powerMenu() {
  const act = async (v, l) => { if (await dlg.confirm(l + "?", "Unsaved work in open apps may be lost.", true)) { const r = await api.post("/api/control/set", { key: "power_action", value: v }).catch((e) => ({ ok: false, note: e.message })); if (!r.ok) dlg.alert(l, r.note || "Not available in this session (running inside another OS / without permission)."); } };
  const ov = h("div", { class: "ov", onclick: (e) => e.target === ov && ov.remove() }, h("div", { class: "card dlg" }, h("h3", {}, "Power"), h("button", { onclick: () => { ov.remove(); lock(); } }, "Lock"), h("button", { onclick: () => { ov.remove(); act("suspend", "Sleep"); } }, "Sleep"), h("button", { onclick: () => { ov.remove(); act("reboot", "Restart"); } }, "Restart"), h("button", { class: "dng", onclick: () => { ov.remove(); act("poweroff", "Shut down"); } }, "Shut down")));
  document.body.append(ov);
}

// ---------- search + intent ----------
let ovSearch;
export async function openSearch(initial = "", intent = false) {
  if (ovSearch) { ovSearch.remove(); ovSearch = null; return; } closeFly();
  const inp = h("input", { placeholder: "Search apps, files, settings, people… or type a command (organize my downloads, prepare my meeting)", value: initial, "aria-label": "Search" });
  const res = h("div", { class: "res" }); let items = [], sel = 0, timer, mode = "search", plan = null;
  const close = () => { ovSearch.remove(); ovSearch = null; };
  const paint = () => { res.innerHTML = ""; items.forEach((it, i) => res.append(h("div", { class: "row" + (i === sel ? " sel" : ""), onclick: () => run(it), onmouseenter: () => { sel = i; $$(".row", res).forEach((r, j) => r.classList.toggle("sel", j === i)); } }, h("span", { html: it.ico || icon("file") }), h("div", { class: "grow" }, h("div", {}, it.title), h("div", { class: "sub" }, it.sub || "")), h("span", { class: "badge" }, it.kind)))); };
  async function search() {
    if (mode !== "search") return; const q = inp.value.trim(); items = [];
    if (!q) { items = [...APPS.values()].filter((a) => visible(a) && PIN.includes(a.id)).map((a) => ({ kind: "app", title: a.name, sub: a.desc || a.cat, ico: tile(a.icon, 28), run: () => launch(a.id) })); sel = 0; return paint(); }
    const ql = q.toLowerCase();
    items = [...APPS.values()].filter((a) => visible(a) && (a.name + " " + (a.desc || "")).toLowerCase().includes(ql)).slice(0, 5).map((a) => ({ kind: "app", title: a.name, sub: a.desc || a.cat, ico: tile(a.icon, 28), run: () => launch(a.id) }));
    if (q.length > 3) items.push({ kind: "intent", title: "⚡ Run as command: " + q, sub: "Intent Desktop · preview before anything changes", ico: tile("ai", 28), run: () => startIntent(q) });
    paint();
    try {
      const r = await api.get("/api/search", { q }); if (inp.value.trim() !== q) return;
      const more = r.results.map((x) => ({ kind: x.type, title: x.title, sub: x.subtitle, ico: icon(x.type === "setting" ? "settings" : x.type === "person" ? "mail" : x.type === "event" ? "calendar" : x.type === "note" ? "notes" : "file"),
        run: () => x.type === "setting" ? launch("settings", { section: x.cat }) : x.type === "note" ? launch("notes", { id: x.id }) : x.type === "event" ? launch("calendar") : x.type === "task" ? launch("tasks") : x.path ? openWith(x.path) : null }));
      items = [...items.filter((i) => i.kind !== "intent"), ...more, ...items.filter((i) => i.kind === "intent"),
        { kind: "web", title: "Search the web for “" + q + "”", sub: "TRINITY Web", ico: icon("web"), run: () => launch("web", { q }) }]; sel = 0; paint();
    } catch {}
  }
  async function startIntent(text) {
    mode = "intent"; res.innerHTML = '<div class="muted" style="padding:20px">Planning…</div>';
    const r = await api.post("/api/intent/plan", { text }); res.innerHTML = "";
    if (!r.plan) { res.append(h("div", { class: "muted", style: { padding: "16px" } }, r.hint), h("button", { onclick: () => { mode = "search"; search(); } }, "Back")); return; }
    plan = r.plan;
    res.append(h("div", { style: { padding: "10px 14px" } }, h("div", { class: "muted sm" }, "Plan for: “" + text + "”"),
      ...plan.steps.map((s, i) => h("div", { class: "sec", style: { margin: "8px 0" } }, h("b", {}, (i + 1) + ". " + s.label), s.consequential && h("span", { class: "badge warn", style: { marginLeft: "8px" } }, "changes data"),
        s.preview?.moves && h("div", { class: "sm muted mono", style: { marginTop: "6px", maxHeight: "120px", overflow: "auto" } }, s.preview.moves.map((m) => h("div", {}, m.from + "  →  " + m.to)), s.preview.total > s.preview.moves.length && "… " + s.preview.total + " files in total"),
        s.preview?.moves?.length === 0 && h("div", { class: "sm muted" }, "Nothing to move."))),
      h("div", { class: "flex" }, h("button", { onclick: () => { mode = "search"; search(); } }, "Back"), h("span", { class: "grow" }), h("button", { class: "pri", id: "runplan", onclick: () => execPlan() }, plan.needs_confirmation ? "Confirm & run" : "Run"))));
  }
  async function execPlan() {
    try {
      const r = await api.post("/api/intent/run", { id: plan.id, confirmed: true }); res.innerHTML = "";
      res.append(h("div", { style: { padding: "12px 16px" } }, ...r.results.map((x) => h("div", { class: "row" }, h("span", { class: "badge " + (x.ok ? "ok" : "danger") }, x.ok ? "done" : "failed"), h("div", { class: "grow" }, x.step, x.result?.results && h("div", { class: "sub" }, x.result.results.slice(0, 6).map((f) => f.title + (f.path ? "  (" + f.path + ")" : "")).join(" · ") || "No matches"), x.error && h("div", { class: "sub" }, x.error)))),
        h("div", { class: "flex", style: { marginTop: "8px" } }, r.can_undo && h("button", { onclick: async () => { const u = await api.post("/api/intent/undo", { id: r.id }); toast("Undone", u.reverted + " change(s) reverted", "ok"); close(); } }, "↶ Undo"), h("span", { class: "grow" }), h("button", { class: "pri", onclick: close }, "Close"))));
      for (const x of r.results) { const ui = x.result?.ui; if (!ui) continue; if (ui.open) launch(ui.open, ui); if (ui.focus != null) setFocus(ui.focus); if (ui.workspace) emit("restore-workspace", ui.workspace); }
    } catch (e) { toast("Intent", e.message, "danger"); }
  }
  inp.oninput = () => { mode = "search"; clearTimeout(timer); timer = setTimeout(search, 120); };
  inp.onkeydown = (e) => { if (e.key === "Escape") close(); else if (e.key === "ArrowDown") { sel = Math.min(sel + 1, items.length - 1); paint(); e.preventDefault(); } else if (e.key === "ArrowUp") { sel = Math.max(0, sel - 1); paint(); e.preventDefault(); } else if (e.key === "Enter") { if (mode === "intent") return $("#runplan")?.click(); items[sel] ? items[sel].run() & close() : (inp.value.trim() && startIntent(inp.value.trim())); } else if (e.key === "Tab" && inp.value.trim()) { e.preventDefault(); startIntent(inp.value.trim()); } };
  ovSearch = h("div", { class: "ov", onclick: (e) => e.target === ovSearch && close() }, h("div", { class: "card", id: "search" }, inp, res, h("div", { class: "muted sm", style: { padding: "6px 14px", borderTop: "1px solid var(--line)" } }, "↵ open · Tab run as command · Esc close")));
  document.body.append(ovSearch); inp.focus(); mode = intent ? "intent" : "search"; intent && initial ? startIntent(initial) : search();
}

// ---------- desktop icons + widgets ----------
export function setFocus(on_) { document.body.classList.toggle("focusmode", on_); $("#widgets").style.display = on_ ? "none" : ""; $("#icons").style.display = on_ ? "none" : ""; if (on_) toast("Focus workspace", "Unrelated notifications and desktop clutter hidden", "ok"); state.settings.dnd = on_ || state.settings.dnd; }
async function renderIcons() {
  const box = $("#icons"); box.innerHTML = "";
  const base = [["files", "Files", () => launch("files")], ["trash", "Trash", () => launch("files", { trash: true })]];
  base.forEach(([ic, n, f]) => box.append(h("div", { class: "dicon", tabindex: "0", ondblclick: f, onkeydown: (e) => e.key === "Enter" && f() }, h("span", { html: ic === "trash" ? `<span class="ti" style="width:44px;height:44px;background:linear-gradient(145deg,#4a6a94,#8fb0d8)">${icon("trash", "")}</span>` : tile(ic, 44) }), n)));
  try { const d = await api.get("/api/files/list", { path: "Desktop" }); d.items.filter((i) => !i.hidden).slice(0, 14).forEach((it) => box.append(h("div", { class: "dicon", tabindex: "0", ondblclick: () => (it.dir ? launch("files", { path: it.path }) : openWith(it.path)), oncontextmenu: (e) => { e.preventDefault(); ctxMenu(e.clientX, e.clientY, [{ label: "Open", run: () => (it.dir ? launch("files", { path: it.path }) : openWith(it.path)) }, { label: "Show in Files", run: () => launch("files", { path: "Desktop" }) }]); } }, h("span", { html: tile(it.dir ? "files" : "write", 44) }), it.name))); } catch {}
}
async function renderWidgets() {
  const w = $("#widgets"); w.innerHTML = ""; const list = state.settings.widgets || [];
  if (list.includes("clock")) { const c = h("div", { class: "widget" }, h("div", { class: "clockw" }), h("div", { class: "muted" })); const t = () => { const d = new Date(); $(".clockw", c).textContent = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); c.lastChild.textContent = d.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" }); }; t(); setInterval(t, 10000); w.append(c); }
  if (list.includes("tasks")) { const c = h("div", { class: "widget" }, h("h4", {}, "Today")); w.append(c); api.get("/api/c/tasks").then((ts) => { const o = ts.filter((x) => !x.done).slice(0, 4); c.append(...(o.length ? o.map((x) => h("div", { class: "sm", style: { padding: "2px 0" } }, "☐ " + x.title)) : [h("div", { class: "muted sm" }, "No open tasks")]), h("button", { class: "ghost sm", onclick: () => launch("tasks") }, "Open Tasks")); }); }
  if (list.includes("security")) { const c = h("div", { class: "widget", onclick: () => launch("sentinel") }, h("h4", {}, "Security")); w.append(c); api.get("/api/sentinel/status").then((s) => c.append(h("div", { class: "flex" }, h("b", { style: { fontSize: "28px", color: s.score >= 80 ? "var(--ok)" : "var(--warn)" } }, s.score), h("div", { class: "muted sm" }, s.score >= 80 ? "Protected" : "Attention needed", h("br"), s.definitions.signatures + " signatures · " + s.quarantined + " quarantined"))));  }
}

// ---------- lock + wizard ----------
let locked = false;
export async function lock() {
  if (locked) return; const a = await api.get("/api/accounts"); if (!a.users.length) return toast("Lock", "Create an account in Settings first", "warn"); locked = true;
  let user = a.users.find((u) => u.name === a.active) || a.users[0]; const msg = h("div", { class: "muted sm" }); const pw = h("input", { type: "password", placeholder: "Password or PIN", style: { width: "100%", textAlign: "center" }, "aria-label": "Password" });
  const clk = h("div", { class: "big" }), dt = h("div", { class: "muted" }); const tick = () => { const d = new Date(); clk.textContent = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); dt.textContent = d.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" }); }; tick(); const iv = setInterval(tick, 5000);
  const who = h("div", { class: "flex", style: { justifyContent: "center", flexWrap: "wrap" } });
  const drawUsers = () => { who.innerHTML = ""; a.users.forEach((u) => who.append(h("button", { class: u === user ? "pri" : "", onclick: () => { user = u; drawUsers(); pw.focus(); } }, (u.avatar || "🧭") + " " + u.name))); }; drawUsers();
  const go = async () => { try { await api.post("/api/accounts/unlock", { name: user.name, secret: pw.value }); state.user = user.name; el.remove(); locked = false; clearInterval(iv); toast("Welcome back, " + user.name, "", "ok"); } catch (e) { msg.textContent = e.message; msg.style.color = "var(--danger)"; pw.value = ""; } };
  pw.onkeydown = (e) => e.key === "Enter" && go();
  const el = h("div", { class: "lock", role: "dialog", "aria-label": "Lock screen" }, h("div", { class: "c" }, clk, dt, h("div", { style: { height: "20px" } }), who, pw, msg, h("button", { class: "pri", onclick: go }, "Unlock"), user.role === "guest" && h("button", { onclick: () => { pw.value = ""; go(); } }, "Continue as guest"))); document.body.append(el); pw.focus();
}
let idleT = Date.now(); ["pointerdown", "keydown", "pointermove"].forEach((e) => addEventListener(e, () => (idleT = Date.now()), { passive: true }));
setInterval(() => { const m = state.settings.autolock_minutes; if (m && !locked && Date.now() - idleT > m * 60000 && state.user) lock(); }, 15000);

async function wizard() {
  const hw = await api.get("/api/hardware"); const d = { name: "", secret: "", secret2: "", method: "password", device_name: hw.hostname || "trinity-pc", telemetry: "off", diagnostics: "off", ai_mode: "local-only", theme: "dark", accent: "cyan", layout: "classic", language: "en", region: "KE", timezone: Intl.DateTimeFormat().resolvedOptions().timeZone, access: "Default" };
  let step = 0; const names = ["Welcome", "Hardware", "Account", "Privacy", "Look & feel", "Ready"]; const root = h("div", { class: "ov", style: { zIndex: 9970, paddingTop: "6vh", background: "linear-gradient(160deg,#061226,#0a2142)" } }); document.body.append(root);
  const opt = (k, items) => h("div", { class: "choice" }, items.map(([v, t, s]) => h("button", { class: d[k] === v ? "on" : "", onclick: () => { d[k] = v; if (k === "theme" || k === "accent") applySettings({ ...state.settings, theme: d.theme, accent: d.accent }); draw(); } }, h("b", {}, t), s && h("div", { class: "muted sm" }, s))));
  const draw = () => {
    root.innerHTML = ""; const body = h("div", { class: "body" });
    if (step === 0) body.append(h("h1", { style: { margin: 0, letterSpacing: ".3em", fontWeight: 300 } }, "TRINITY OS"), h("div", { class: "muted" }, "Explore • Create • Achieve"), h("p", {}, "Welcome. Setup takes about a minute. Everything is local-first: nothing leaves this computer unless you choose it."),
      h("label", {}, "Language"), h("select", { onchange: (e) => (d.language = e.target.value) }, [["en", "English"], ["sw", "Kiswahili"], ["fr", "Français"], ["es", "Español"], ["ar", "العربية"]].map(([v, t]) => h("option", { value: v, selected: v === d.language }, t))),
      h("label", {}, "Region"), h("select", { onchange: (e) => (d.region = e.target.value) }, ["KE", "UG", "TZ", "NG", "ZA", "GB", "US", "IN", "DE", "FR"].map((v) => h("option", { selected: v === d.region }, v))),
      h("label", {}, "Accessibility (you can change this any time)"), h("select", { onchange: (e) => (d.access = e.target.value) }, ["Default", "Low vision", "Hearing", "Motor", "Focus", "Reading"].map((v) => h("option", { selected: v === d.access }, v))));
    if (step === 1) { body.append(h("h2", { style: { margin: 0 } }, "Your hardware"), h("div", { class: "muted" }, "TRINITY identified this computer and matched drivers automatically."),
      h("div", { class: "kpi" }, h("div", {}, h("b", {}, hw.cpu.threads), h("span", {}, "CPU threads")), h("div", {}, h("b", {}, fmt.bytes(hw.memory.total)), h("span", {}, "Memory")), h("div", {}, h("b", {}, hw.firmware), h("span", {}, "Firmware")), h("div", {}, h("b", {}, hw.adaptive.recommended), h("span", {}, "Recommended profile"))),
      h("div", { class: "sec" }, h("h3", {}, hw.cpu.model), h("p", {}, "Disks: " + (hw.disks.map((x) => x.model + " " + x.kind + " " + fmt.bytes(x.size)).join(", ") || "n/a")), h("p", {}, "Network: " + (hw.network.map((n) => n.type).join(", ") || "n/a")), h("p", {}, "Drivers matched: " + (hw.drivers.matched_packages.join(", ") || "generic")), h("p", {}, "Local AI model class: " + hw.adaptive.ai_local_models))); }
    if (step === 2) body.append(h("h2", { style: { margin: 0 } }, "Create your account"), h("input", { placeholder: "Your name", value: d.name, oninput: (e) => (d.name = e.target.value) }), opt("method", [["password", "Password"], ["pin", "PIN", "Numbers only, quick unlock"]]), h("input", { type: "password", placeholder: d.method === "pin" ? "PIN (4+ digits)" : "Password (8+ characters)", value: d.secret, oninput: (e) => (d.secret = e.target.value) }), h("input", { type: "password", placeholder: "Repeat", value: d.secret2, oninput: (e) => (d.secret2 = e.target.value) }), h("input", { placeholder: "Device name", value: d.device_name, oninput: (e) => (d.device_name = e.target.value) }), h("div", { class: "muted sm", id: "werr", style: { color: "var(--danger)" } }));
    if (step === 3) body.append(h("h2", { style: { margin: 0 } }, "Privacy"), h("div", { class: "muted" }, "Defaults protect you. Change them any time in Settings → Privacy."), h("label", {}, "Telemetry"), opt("telemetry", [["off", "Off", "Recommended"], ["basic", "Basic", "Crash counts only"]]), h("label", {}, "AI processing"), opt("ai_mode", [["local-only", "Local only", "Nothing leaves the device"], ["cloud", "Allow cloud AI", "Needs your own API key"]]));
    if (step === 4) body.append(h("h2", { style: { margin: 0 } }, "Look & feel"), h("label", {}, "Theme"), opt("theme", [["dark", "Midnight"], ["light", "Daylight"]]), h("label", {}, "Accent"), opt("accent", [["cyan", "Cyan"], ["teal", "Teal"], ["blue", "Blue"], ["gold", "Gold"], ["violet", "Violet"]]), h("label", {}, "Layout"), opt("layout", [["classic", "Classic desktop"], ["focused", "Focused workspace"], ["touch", "Touch-friendly"]]));
    if (step === 5) body.append(h("h2", { style: { margin: 0 } }, "All set, " + (d.name || "friend")), h("p", {}, "TRINITY will now configure services, take your first restore point and open the Welcome tour."), h("div", { class: "sec" }, h("p", {}, "✓ Sentinel protection active"), h("p", {}, "✓ Time Machine checkpoint scheduled"), h("p", {}, "✓ Privacy-first defaults applied")));
    root.append(h("div", { class: "card wiz" }, h("div", { class: "dots" }, names.map((_, i) => h("i", { class: i <= step ? "on" : "" }))), body, h("div", { class: "ft" }, h("button", { disabled: step === 0, onclick: () => { step--; draw(); } }, "Back"), h("button", { class: "pri", onclick: next }, step === 5 ? "Start using TRINITY" : "Continue"))));
  };
  const next = async () => {
    if (step === 2) { const e = $("#werr"); if (!d.name.trim()) return (e.textContent = "Enter your name"); if (d.method === "pin" ? !/^\d{4,}$/.test(d.secret) : d.secret.length < 8) return (e.textContent = d.method === "pin" ? "PIN must be 4+ digits" : "Password must be 8+ characters"); if (d.secret !== d.secret2) return (e.textContent = "Entries do not match"); }
    if (step < 5) { step++; return draw(); }
    await api.post("/api/setup/complete", { name: d.name, secret: d.secret, method: d.method, device_name: d.device_name, telemetry: d.telemetry, diagnostics: d.diagnostics, ai_mode: d.ai_mode, theme: d.theme, accent: d.accent, layout: d.layout, language: d.language, region: d.region, timezone: d.timezone });
    if (d.access !== "Default") { const a = await api.get("/api/accessibility"); await api.post("/api/accessibility", { save: { name: d.access, settings: a.presets[d.access] }, activate: d.access }); applyAccessibility(await api.get("/api/accessibility")); }
    state.user = d.name; root.remove(); applySettings(await api.get("/api/settings")); tour();
  }; draw();
}
function tour() { launch("welcome"); }

// ---------- global keys ----------
addEventListener("keydown", (e) => {
  if (e.ctrlKey && e.code === "Space") { e.preventDefault(); openSearch(); }
  else if (e.key === "Meta" || (e.ctrlKey && e.key === "Escape")) { /* super */ if (e.key === "Meta") { e.preventDefault(); toggleLaunch(); } }
  else if (e.altKey && e.key === "Tab") { e.preventDefault(); cycle(); }
  else if (e.ctrlKey && e.altKey && /Arrow(Left|Right)/.test(e.key)) { e.preventDefault(); switchDesk(wm.desk + (e.key.endsWith("Left") ? -1 : 1)); }
  else if (e.altKey && e.shiftKey && /Arrow(Left|Right|Up|Down)/.test(e.key)) { e.preventDefault(); snapKey(e.key.slice(5)); }
  else if (e.ctrlKey && e.altKey && e.key.toLowerCase() === "t") { e.preventDefault(); launch("terminal"); }
  else if (e.ctrlKey && e.altKey && e.key.toLowerCase() === "l") { e.preventDefault(); lock(); }
  else if (e.ctrlKey && e.key.toLowerCase() === "k" && !e.altKey) { e.preventDefault(); openSearch("", true); }
});
$("#desk").addEventListener("contextmenu", (e) => { if (e.target.id !== "desk" && e.target.id !== "icons") return; e.preventDefault(); ctxMenu(e.clientX, e.clientY, [{ label: "New note", run: () => launch("notes") }, { label: "Open Files", run: () => launch("files") }, { label: "Tile windows", run: tileWins }, "-", { label: "Wallpaper & appearance…", run: () => launch("settings", { section: "Appearance" }) }, { label: "Settings", run: () => launch("settings") }]); });
$("#desk").addEventListener("pointerdown", (e) => { if (e.target.id === "desk" || e.target.id === "icons") closeFly(); });
window.trinity = { launch, openSearch, wm, wins, lock, setFocus, layout, api };

// ---------- boot ----------
(async function boot() {
  try {
    const [s, info, acc, a11y] = await Promise.all([api.get("/api/settings"), api.get("/api/info"), api.get("/api/accounts"), api.get("/api/accessibility")]);
    applySettings(s); applyAccessibility(a11y); renderBar();
    api.get("/api/apps").then((l) => (installedApps = l)).catch(() => {});
    on("apps-changed", () => api.get("/api/apps").then((l) => (installedApps = l)));
    setTimeout(() => { $("#boot").style.opacity = 0; setTimeout(() => $("#boot").remove(), 600); }, 500);
    if (!info.setup_done) wizard(); else if (acc.users.length) { state.user = null; lock(); } else state.user = "Guest";
    pollNotifs(); pollStatus(); setInterval(pollNotifs, 3000); setInterval(pollStatus, 30000);
    if (s.layout === "focused") setFocus(true);
  } catch (e) { document.body.innerHTML = '<div style="padding:40px;color:#fff">Session expired. Re-open TRINITY from <code>trinity desktop</code>.<br>' + esc(e.message) + "</div>"; }
})();
