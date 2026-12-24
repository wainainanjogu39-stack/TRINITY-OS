/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
import { icon, tile } from "./icons.js";
export { icon, tile };
export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];
export function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "style" && typeof v === "object") Object.assign(e.style, v);
    else if (k === "html") e.innerHTML = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === "value") e.value = v;
    else if (v === true) e.setAttribute(k, "");
    else e.setAttribute(k, v);
  }
  for (const c of kids.flat(Infinity)) { if (c == null || c === false) continue; e.append(c.nodeType ? c : document.createTextNode(c)); }
  return e;
}
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export class ApiError extends Error { constructor(m, status) { super(m); this.status = status; } }
// Step-up authentication: routes marked level="admin" in Core answer 403 "administrator confirmation required".
// We ask the administrator for their password once (valid ~5 minutes) and retry the call transparently.
let elevation = null;
async function elevate() {
  const a = await fetch("/api/accounts", { credentials: "same-origin" }).then((r) => r.json());
  const admins = a.users.filter((u) => u.role === "admin");
  const who = (admins.find((u) => u.name === state.user) || admins[0] || {}).name;
  if (!who) throw new ApiError("No administrator account exists", 403);
  const secret = await dlg.prompt("Administrator confirmation", `Enter the password or PIN for ${who} to continue.`, "", { password: true });
  if (secret == null) throw new ApiError("Cancelled", 403);
  const r = await fetch("/api/auth/elevate", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: who, secret }) });
  const j = await r.json();
  if (!r.ok) throw new ApiError(j.error || "Confirmation failed", r.status);
  elevation = { token: j.elevation, exp: Date.now() + (j.ttl - 10) * 1000 };
}
async function req(method, path, body, raw, ctype, retried) {
  const o = { method, credentials: "same-origin", headers: {} };
  if (elevation && elevation.exp > Date.now()) o.headers["X-Trinity-Elevation"] = elevation.token;
  if (body !== undefined) { o.body = JSON.stringify(body); o.headers["Content-Type"] = "application/json"; }
  else if (raw !== undefined) { o.body = raw; o.headers["Content-Type"] = ctype || "application/octet-stream"; }
  const r = await fetch(path, o);
  const t = await r.text();
  let j; try { j = JSON.parse(t); } catch { j = t; }
  if (!r.ok) {
    if (r.status === 403 && !retried && /confirmation required/.test((j && j.error) || "")) { await elevate(); return req(method, path, body, raw, ctype, true); }
    throw new ApiError((j && j.error) || r.statusText, r.status);
  }
  return j;
}
const qs = (q) => (q ? "?" + new URLSearchParams(Object.entries(q).filter(([, v]) => v != null)).toString() : "");
export const api = {
  get: (p, q) => req("GET", p + qs(q)),
  post: (p, b = {}) => req("POST", p, b),
  upload: (p, q, data, ct) => req("POST", p + qs(q), undefined, data, ct),
  url: (p, q) => p + qs(q),
};
export const fmt = {
  bytes(n) { if (n == null) return ""; const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0; while (n >= 1024 && i < 4) { n /= 1024; i++; } return (i ? n.toFixed(n < 10 ? 1 : 0) : n) + " " + u[i]; },
  date(t) { return new Date(t * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }); },
  ago(t) { const s = Date.now() / 1000 - t; if (s < 60) return "just now"; if (s < 3600) return Math.floor(s / 60) + " min ago"; if (s < 86400) return Math.floor(s / 3600) + " h ago"; return Math.floor(s / 86400) + " d ago"; },
  dur(s) { const d = Math.floor(s / 86400), hh = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60); return (d ? d + "d " : "") + hh + "h " + m + "m"; },
};
export const APPS = new Map();
export const registerApp = (d) => APPS.set(d.id, d);
const ADVANCED = new Set(["admin", "code", "terminal", "experiment", "cloud", "automation"]);
export const visible = (a) => { if (a.hidden) return false; let cyber = false; try { cyber = localStorage.getItem("trinity.cyber") === "1"; } catch {} return cyber || !ADVANCED.has(a.id); };
export const bus = new EventTarget();
export const emit = (n, d) => bus.dispatchEvent(new CustomEvent(n, { detail: d }));
export const on = (n, f) => bus.addEventListener(n, (e) => f(e.detail));
export const state = { settings: {}, user: null };

export function toast(title, body = "", level = "info") {
  if (state.settings.dnd && level === "info") return;
  const t = h("div", { class: "toast " + level }, h("b", {}, title), body && h("div", { class: "sm muted" }, body));
  document.getElementById("toasts").append(t);
  setTimeout(() => t.remove(), 5000);
}
export function ctxMenu(x, y, items) {
  $$(".ctx").forEach((e) => e.remove());
  const m = h("div", { class: "ctx" });
  for (const it of items) {
    if (it === "-") { m.append(h("hr")); continue; }
    m.append(h("div", { class: it.disabled ? "dis" : "", onclick: () => { m.remove(); !it.disabled && it.run(); } }, it.label));
  }
  document.body.append(m);
  const r = m.getBoundingClientRect();
  m.style.left = Math.min(x, innerWidth - r.width - 6) + "px"; m.style.top = Math.min(y, innerHeight - r.height - 6) + "px";
  setTimeout(() => addEventListener("pointerdown", () => m.remove(), { once: true, capture: true }), 0);
}
function modal(content) {
  const ov = h("div", { class: "ov", style: { zIndex: 9980, paddingTop: "18vh" } }, content);
  document.body.append(ov); return ov;
}
export const dlg = {
  prompt(title, label = "", def = "", opts = {}) {
    return new Promise((res) => {
      const inp = h("input", { value: def, type: opts.password ? "password" : "text", placeholder: opts.placeholder || "" });
      let ov; const done = (v) => { ov.remove(); res(v); };
      inp.addEventListener("keydown", (e) => { if (e.key === "Enter") done(inp.value); if (e.key === "Escape") done(null); });
      ov = modal(h("div", { class: "card dlg" }, h("h3", {}, title), label && h("div", { class: "muted" }, label), inp,
        h("div", { class: "btns" }, h("button", { onclick: () => done(null) }, "Cancel"), h("button", { class: "pri", onclick: () => done(inp.value) }, "OK"))));
      inp.focus(); inp.select();
    });
  },
  confirm(title, msg = "", danger = false) {
    return new Promise((res) => {
      let ov; const done = (v) => { ov.remove(); res(v); };
      ov = modal(h("div", { class: "card dlg" }, h("h3", {}, title), h("div", { class: "muted" }, msg),
        h("div", { class: "btns" }, h("button", { onclick: () => done(false) }, "Cancel"), h("button", { class: danger ? "dng" : "pri", onclick: () => done(true) }, "Confirm"))));
    });
  },
  alert(title, msg = "") {
    return new Promise((res) => { let ov; ov = modal(h("div", { class: "card dlg" }, h("h3", {}, title), h("div", { class: "muted", style: { whiteSpace: "pre-wrap" } }, msg), h("div", { class: "btns" }, h("button", { class: "pri", onclick: () => { ov.remove(); res(); } }, "OK")))); });
  },
  async pickFile({ mode = "open", start = "", ext = null, name = "untitled.txt" } = {}) {
    return new Promise(async (res) => {
      let cur = start, sel = null, ov; const done = (v) => { ov.remove(); res(v); };
      const list = h("div", { style: { overflow: "auto", flex: 1, minHeight: "240px", maxHeight: "320px" } });
      const path = h("div", { class: "muted sm mono" });
      const nameIn = h("input", { value: name, style: { display: mode === "save" ? "" : "none" } });
      async function load(p) {
        cur = p; sel = null; path.textContent = "~/" + p;
        const d = await api.get("/api/files/list", { path: p }); list.innerHTML = "";
        if (p) list.append(h("div", { class: "row", onclick: () => load(p.split("/").slice(0, -1).join("/")) }, h("span", { html: icon("up") }), ".."));
        for (const it of d.items) {
          if (it.hidden || (!it.dir && ext && !ext.includes(it.ext) && mode === "open")) continue;
          list.append(h("div", { class: "row", onclick: (e) => { if (it.dir) return load(it.path); $$(".row", list).forEach((r) => r.classList.remove("sel")); e.currentTarget.classList.add("sel"); sel = it.path; nameIn.value = it.name; }, ondblclick: () => { if (!it.dir) done(it.path); } },
            h("span", { html: icon(it.dir ? "folder" : "file") }), h("div", { class: "grow" }, it.name), h("span", { class: "sub" }, it.dir ? "" : fmt.bytes(it.size))));
        }
      }
      ov = modal(h("div", { class: "card dlg", style: { width: "560px" } }, h("h3", {}, mode === "save" ? "Save as" : "Open file"), path, list, nameIn,
        h("div", { class: "btns" }, h("button", { onclick: () => done(null) }, "Cancel"),
          h("button", { class: "pri", onclick: () => done(mode === "save" ? (cur ? cur + "/" : "") + nameIn.value : sel) }, mode === "save" ? "Save" : "Open"))));
      await load(cur);
    });
  },
};
export function sw(checked, onchange) { const i = h("input", { type: "checkbox", onchange: (e) => onchange(e.target.checked) }); i.checked = !!checked; return h("label", { class: "sw" }, i, h("i")); }
export function tabs(items, host, initial) {
  const bar = h("div", { class: "tabs" }), body = h("div", { class: "main", style: { flex: 1 } });
  const show = async (k) => { $$("button", bar).forEach((b) => b.classList.toggle("on", b.dataset.k === k)); body.innerHTML = ""; try { await items.find((i) => i[0] === k)[2](body); } catch (e) { body.append(h("div", { class: "empty" }, "Error: " + e.message)); } };
  items.forEach(([k, label]) => bar.append(h("button", { "data-k": k, onclick: () => show(k) }, label)));
  host.append(bar, body); show(initial || items[0][0]); return { show };
}
export const ext2icon = (e) => ({ ".jpg": "image", ".jpeg": "image", ".png": "image", ".gif": "image", ".webp": "image", ".svg": "image", ".mp3": "music", ".wav": "music", ".flac": "music", ".ogg": "music", ".mp4": "video", ".mkv": "video", ".webm": "video", ".zip": "zip", ".gz": "zip", ".tar": "zip", ".pdf": "pdf", ".twd": "write", ".html": "web", ".py": "code", ".js": "code", ".tgr": "grid", ".csv": "grid", ".tsl": "stage" }[e] || "file");
export function openWith(path) {
  const e = "." + path.split(".").pop().toLowerCase();
  const m = { ".twd": "write", ".html": "write", ".md": "write", ".txt": "write", ".tgr": "grid", ".csv": "grid", ".tsl": "stage", ".tmo": "motion", ".pdf": "pdf", ".png": "pixel", ".jpg": "pixel", ".jpeg": "pixel", ".webp": "pixel", ".gif": "pixel",
    ".mp3": "media", ".wav": "media", ".flac": "media", ".ogg": "media", ".mp4": "media", ".webm": "media", ".zip": "archive", ".tar": "archive", ".gz": "archive", ".tpkg": "store", ".py": "code", ".js": "code", ".json": "code", ".sh": "code", ".css": "code" }[e];
  emit("open-app", { id: m || "code", args: { path } });
}
