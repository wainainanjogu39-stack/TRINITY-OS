/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
import { h, $, emit, icon } from "./core.js";
export const wins = [];
export const wm = { desk: 0, desks: 4, z: 10, seq: 0, focused: null };
const area = () => document.getElementById("desk");
const snapEl = () => document.getElementById("snap");

export function openWindow({ appId, title, w = 760, h: hh = 520, x, y, args = {}, build }) {
  const A = area().getBoundingClientRect();
  w = Math.min(w, A.width - 20); hh = Math.min(hh, A.height - 20);
  const n = wins.length % 8;
  x = x ?? Math.max(10, (A.width - w) / 2 + n * 26 - 60); y = y ?? Math.max(10, (A.height - hh) / 3 + n * 26);
  const body = h("div", { class: "bd" });
  const tt = h("div", { class: "tt" }, title);
  const el = h("div", { class: "win", style: { left: x + "px", top: y + "px", width: w + "px", height: hh + "px" }, role: "dialog", "aria-label": title, tabindex: "-1" },
    h("div", { class: "tb" }, tt,
      h("button", { class: "wb", title: "Minimise", "aria-label": "Minimise", onclick: (e) => { e.stopPropagation(); win.minimize(); } }, "–"),
      h("button", { class: "wb", title: "Maximise", "aria-label": "Maximise", onclick: (e) => { e.stopPropagation(); win.maximize(); } }, "▢"),
      h("button", { class: "wb x", title: "Close", "aria-label": "Close", onclick: (e) => { e.stopPropagation(); win.close(); } }, "✕")),
    body, ...["n", "s", "e", "w", "ne", "nw", "se", "sw"].map((d) => h("div", { class: "rz " + d, "data-d": d })));
  const win = { id: ++wm.seq, appId, el, body, args, title, desk: wm.desk, closers: [], prev: null,
    setTitle(t) { win.title = t; tt.textContent = t; el.setAttribute("aria-label", t); emit("wm-change"); },
    focus() { if (win.el.classList.contains("min")) win.el.classList.remove("min"); el.style.zIndex = ++wm.z; wins.forEach((o) => o.el.classList.toggle("focus", o === win)); wm.focused = win; emit("wm-change"); },
    minimize() { el.classList.add("min"); el.classList.remove("focus"); if (wm.focused === win) wm.focused = null; emit("wm-change"); },
    maximize() { if (el.classList.contains("max")) { el.classList.remove("max"); Object.assign(el.style, win.prev || {}); } else { win.prev = { left: el.style.left, top: el.style.top, width: el.style.width, height: el.style.height }; el.classList.add("max"); } win.focus(); },
    async close() { for (const f of win.closers) { try { if ((await f()) === false) return; } catch {} } el.remove(); wins.splice(wins.indexOf(win), 1); wm.focused === win && (wm.focused = null); emit("wm-change"); },
    onClose(f) { win.closers.push(f); },
    geom() { const r = el.getBoundingClientRect(), a = area().getBoundingClientRect(); return { x: r.left - a.left, y: r.top - a.top, w: r.width, h: r.height, max: el.classList.contains("max") }; },
    place(g) { el.style.left = g.x + "px"; el.style.top = g.y + "px"; el.style.width = g.w + "px"; el.style.height = g.h + "px"; g.max && el.classList.add("max"); },
  };
  el.addEventListener("pointerdown", () => win.focus(), true);
  // drag with edge snapping
  $(".tb", el).addEventListener("pointerdown", (e) => {
    if (e.target.closest("button")) return;
    const A = area().getBoundingClientRect();
    let sx = e.clientX, sy = e.clientY, ox = el.offsetLeft, oy = el.offsetTop, snap = null;
    if (el.classList.contains("max")) { win.maximize(); ox = e.clientX - parseFloat(el.style.width) / 2; oy = 0; el.style.left = ox + "px"; }
    const mv = (m) => {
      el.style.left = ox + m.clientX - sx + "px"; el.style.top = Math.max(0, oy + m.clientY - sy) + "px";
      const rx = m.clientX - A.left, ry = m.clientY - A.top; snap = null;
      if (rx < 8) snap = { x: 0, y: 0, w: A.width / 2, h: A.height }; else if (rx > A.width - 8) snap = { x: A.width / 2, y: 0, w: A.width / 2, h: A.height }; else if (ry < 6) snap = "max";
      const s = snapEl(); if (snap) { const g = snap === "max" ? { x: 0, y: 0, w: A.width, h: A.height } : snap; Object.assign(s.style, { display: "block", left: g.x + "px", top: g.y + "px", width: g.w + "px", height: g.h + "px" }); } else s.style.display = "none";
    };
    const up = () => { removeEventListener("pointermove", mv); removeEventListener("pointerup", up); snapEl().style.display = "none"; if (snap === "max") win.maximize(); else if (snap) { win.prev = { left: el.style.left, top: el.style.top, width: el.style.width, height: el.style.height }; win.place(snap); } };
    addEventListener("pointermove", mv); addEventListener("pointerup", up);
  });
  $(".tb", el).addEventListener("dblclick", (e) => { if (!e.target.closest("button")) win.maximize(); });
  el.querySelectorAll(".rz").forEach((r) => r.addEventListener("pointerdown", (e) => {
    e.preventDefault(); e.stopPropagation(); win.focus();
    const d = r.dataset.d, sx = e.clientX, sy = e.clientY, L = el.offsetLeft, T = el.offsetTop, W = el.offsetWidth, H = el.offsetHeight;
    const mv = (m) => {
      const dx = m.clientX - sx, dy = m.clientY - sy;
      if (d.includes("e")) el.style.width = Math.max(300, W + dx) + "px";
      if (d.includes("s")) el.style.height = Math.max(180, H + dy) + "px";
      if (d.includes("w")) { const nw = Math.max(300, W - dx); el.style.width = nw + "px"; el.style.left = L + W - nw + "px"; }
      if (d.includes("n")) { const nh = Math.max(180, H - dy); el.style.height = nh + "px"; el.style.top = T + H - nh + "px"; }
    };
    const up = () => { removeEventListener("pointermove", mv); removeEventListener("pointerup", up); };
    addEventListener("pointermove", mv); addEventListener("pointerup", up);
  }));
  area().append(el); wins.push(win);
  el.style.display = win.desk === wm.desk ? "" : "none";
  build && build(body, win); win.focus(); return win;
}
export function visible() { return wins.filter((w) => w.desk === wm.desk && !w.el.classList.contains("min")); }
export function switchDesk(i) {
  wm.desk = (i + wm.desks) % wm.desks;
  wins.forEach((w) => (w.el.style.display = w.desk === wm.desk ? "" : "none"));
  const v = visible(); v.length ? v[v.length - 1].focus() : (wm.focused = null); emit("wm-change");
}
export function moveToDesk(win, i) { win.desk = i; win.el.style.display = i === wm.desk ? "" : "none"; emit("wm-change"); }
export function tile() {
  const v = visible(); if (!v.length) return; const A = area().getBoundingClientRect();
  const cols = Math.ceil(Math.sqrt(v.length)), rows = Math.ceil(v.length / cols), cw = A.width / cols, ch = A.height / rows;
  v.forEach((w, i) => { w.el.classList.remove("max"); w.place({ x: (i % cols) * cw, y: Math.floor(i / cols) * ch, w: cw - 4, h: ch - 4 }); });
}
export function snapKey(dir) {
  const w = wm.focused; if (!w) return; const A = area().getBoundingClientRect();
  if (dir === "Up") return w.el.classList.contains("max") || w.maximize();
  if (dir === "Down") return w.el.classList.contains("max") ? w.maximize() : w.minimize();
  w.el.classList.remove("max"); w.place(dir === "Left" ? { x: 0, y: 0, w: A.width / 2, h: A.height } : { x: A.width / 2, y: 0, w: A.width / 2, h: A.height });
}
let altIdx = 0;
export function cycle() { const v = visible(); if (v.length < 2) return; altIdx = (altIdx + 1) % v.length; const order = [...v].sort((a, b) => parseInt(a.el.style.zIndex) - parseInt(b.el.style.zIndex)); order[0].focus(); }
export const layout = () => visible().map((w) => ({ app: w.appId, args: w.args, ...w.geom() }));
