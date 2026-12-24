/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
import { h, api, dlg, toast, registerApp } from "../js/core.js";

registerApp({ id: "publisher", name: "Developer Publishing", icon: "sentinel", cat: "Development", desc: "Register publishers and submit apps", singleton: true, w: 640, h: 520, async open({ el }) {
  const safe = (fn) => async () => { try { await fn(); await draw(); toast("Publishing", "Done"); } catch (e) { toast("Publishing", e.message, "warn"); } };
  const name = h("input", { placeholder: "Publisher name" }), key = h("input", { placeholder: "Public key (base64)" }), pw = h("input", { type: "password", placeholder: "Admin password" }), list = h("div");
  async function draw() {
    const d = await api.get("/api/publish/publishers");
    list.replaceChildren(...Object.entries(d).map(([n, p]) => h("div", { class: "flex" }, h("span", { class: "grow" }, n), h("button", { onclick: safe(() => api.post("/api/publish/approve", { name: n, approved: !p.approved, password: pw.value })) }, p.approved ? "Revoke" : "Approve"))));
  }
  el.append(h("div", { class: "sec" }, h("h3", {}, "Register"), name, key, h("button", { onclick: safe(() => api.post("/api/publish/register", { name: name.value, key: key.value })) }, "Register")),
    h("div", { class: "sec" }, h("h3", {}, "Publishers"), pw, list),
    h("div", { class: "sec" }, h("button", { class: "pri", onclick: safe(async () => { const path = await dlg.pickFile({}); if (path) await api.post("/api/publish/submit", { path }); }) }, "Submit a .tpkg to the store…")));
  await draw();
} });
