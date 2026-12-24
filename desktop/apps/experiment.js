/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
import { h, api, dlg, toast, registerApp } from "../js/core.js";

registerApp({ id: "experiment", name: "Safe Experiment", icon: "sentinel", cat: "Security", desc: "Try unknown scripts in a disposable sandbox", singleton: true, w: 720, h: 560, open({ el, win }) {
  let s;
  const body = h("div", { class: "sec" }), out = h("pre", { class: "mono sm", style: { whiteSpace: "pre-wrap" } });
  const net = h("input", { type: "checkbox" }), files = h("div");
  const guard = (fn) => async () => { try { await fn(); } catch (e) { toast("Experiment", e.message, "warn"); } };
  const discard = async () => { if (!s) return; const id = s.id; s = null; await api.post("/api/experiment/discard", { id }); body.replaceChildren(); files.replaceChildren(); out.textContent = ""; };
  win.onClose(() => discard().catch(() => {}));
  const choose = guard(async () => {
    const path = await dlg.pickFile({}); if (!path) return;
    await discard(); s = await api.post("/api/experiment/new", { path });
    body.replaceChildren(h("b", {}, s.file), h("p", {}, s.findings.length ? "⚠ Sentinel: " + s.findings.map((f) => f.name).join(", ") : "Sentinel found nothing (not a guarantee)."),
      h("label", {}, net, " Allow network"), h("div", { class: "flex" }, h("button", { class: "pri", onclick: run }, "Run in sandbox"), h("button", { class: "dng", onclick: guard(discard) }, "Discard")));
  });
  const run = guard(async () => {
    out.textContent = "Running…"; files.replaceChildren();
    try {
      const r = await api.post("/api/experiment/run", { id: s.id, file: s.file, network: net.checked });
      out.textContent = `exit: ${r.exit}\ncreated: ${r.created.join(", ") || "none"}\nchanged: ${r.changed.join(", ") || "none"}\ndeleted: ${r.deleted.join(", ") || "none"}\n\n${r.output}`;
      files.replaceChildren(...r.files.map((f) => h("button", { onclick: guard(async () => { const x = await api.post("/api/experiment/export", { id: s.id, file: f }); toast("Exported", x.path); }) }, "Export " + f)));
    } catch (e) { out.textContent = ""; throw e; }
  });
  el.append(h("div", { class: "sec" }, h("button", { onclick: choose }, "Choose a file to test…"), h("p", { class: "muted sm" }, "Runs on a copy. Your files are not visible inside, and network is off unless you allow it.")), body, out, files);
} });
