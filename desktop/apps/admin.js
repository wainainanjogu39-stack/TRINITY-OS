/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
import { h, api, toast, registerApp } from "../js/core.js";

registerApp({ id: "admin", name: "Repair & Policy", icon: "sentinel", cat: "Security", desc: "Self-healing and organisation policy", singleton: true, w: 640, h: 560, async open({ el }) {
  const safe = (fn) => async () => { try { await fn(); } catch (e) { toast("Error", e.message, "warn"); } };
  const report = h("pre", { class: "mono sm" });
  const heal = (method, path) => safe(async () => { const r = await api[method]("/api/heal/" + path); report.textContent = `Missing: ${r.missing.join(", ") || "none"}\nChanged: ${r.changed.join(", ") || "none"}`; });
  const p = await api.get("/api/gov/policy");
  const boxes = p.rules.map((k) => { const c = h("input", { type: "checkbox" }); c.checked = p.blocked.includes(k); return [k, c]; });
  const pw = h("input", { type: "password", placeholder: "Admin password (10+ characters)" });
  el.append(h("div", { class: "sec" }, h("h3", {}, "System repair"), h("button", { onclick: heal("get", "check") }, "Check"), h("button", { onclick: heal("post", "repair") }, "Restore snapshot"), h("button", { onclick: heal("post", "accept") }, "Trust current files"), report),
    h("div", { class: "sec" }, h("h3", {}, "Organisation policy: block"), ...boxes.map(([k, c]) => h("label", { class: "pill" }, c, k)), pw,
      h("button", { class: "pri", onclick: safe(async () => { await api.post("/api/gov/policy", { password: pw.value, blocked: boxes.filter(([, c]) => c.checked).map(([k]) => k) }); pw.value = ""; toast("Policy", "Saved"); }) }, "Save policy"),
      h("button", { onclick: safe(async () => { const a = h("a", { href: URL.createObjectURL(new Blob([JSON.stringify(await api.get("/api/gov/audit"))])), download: "audit.json" }); a.click(); }) }, "Export audit log")));
} });
