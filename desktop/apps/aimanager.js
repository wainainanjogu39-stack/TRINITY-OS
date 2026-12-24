/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
import { h, api, toast, fmt, registerApp } from "../js/core.js";

const RISK = { low: "ok", medium: "warn", high: "danger" };
registerApp({ id: "sysmanager", name: "System Manager", icon: "monitor", cat: "Security", desc: "Policy-controlled system health, diagnosis and repair", singleton: true, w: 760, h: 620, async open({ el }) {
  const guard = (fn) => async () => { try { await fn(); await render(); } catch (e) { if (e.message !== "Cancelled") toast("System Manager", e.message, "warn"); } };
  let lastFindings = [];
  const root = h("div", {}); el.append(root);
  async function render() {
    const [st, recs, actions] = await Promise.all([api.get("/api/aim/status"), api.get("/api/aim/records"), api.get("/api/aim/actions")]);
    const hl = st.health;
    const pill = (txt, k) => h("span", { class: "pill", style: { color: k ? `var(--${k})` : "" } }, txt);
    const metric = (label, v) => h("div", { class: "widget", style: { minWidth: "120px" } }, h("div", { class: "muted sm" }, label), h("b", {}, v));
    const rec = (r) => h("div", { class: "row", style: { alignItems: "flex-start", gap: "8px" } },
      h("div", { class: "grow" }, h("b", {}, r.action), " ", pill(r.risk, RISK[r.risk]), " ", pill(r.status),
        h("div", { class: "muted sm" }, (r.desc || "") + (r.policy ? " · " + r.policy.reason : "")),
        r.finding && h("div", { class: "muted sm" }, "Evidence: " + r.finding.evidence.join("; ") + ` (confidence ${Math.round(r.finding.confidence * 100)}%)`),
        r.dry_run && h("pre", { class: "mono sm", style: { whiteSpace: "pre-wrap", margin: "4px 0 0" } }, "Dry run: " + JSON.stringify(r.dry_run)),
        r.result && h("pre", { class: "mono sm", style: { whiteSpace: "pre-wrap", margin: "4px 0 0" } }, "Result: " + JSON.stringify(r.result))),
      h("div", { class: "flex" },
        r.status === "pending" && h("button", { class: "pri", onclick: guard(() => api.post("/api/aim/approve", { id: r.id })) }, r.risk === "high" ? "Approve…" : "Approve"),
        r.status === "pending" && h("button", { onclick: guard(() => api.post("/api/aim/decline", { id: r.id })) }, "Decline"),
        r.status === "applied" && r.reversible && h("button", { onclick: guard(() => api.post("/api/aim/rollback", { id: r.id })) }, "Undo")));
    const lvl = h("select", { onchange: guard(() => api.post("/api/aim/autonomy", { level: +lvl.value })) },
      ...Object.entries(st.levels).map(([k, v]) => h("option", { value: k, selected: +k === st.autonomy }, `Level ${k}: ${v}`)));
    const findings = h("div", {}, ...lastFindings.map((f) => h("div", { class: "row" }, pill(f.severity, f.severity === "info" ? "" : f.severity === "warn" ? "warn" : "danger"), h("div", { class: "grow" }, h("b", {}, f.title), h("div", { class: "muted sm" }, f.evidence.join("; ") + ` · confidence ${Math.round(f.confidence * 100)}%` + (f.action ? " · proposes " + f.action : " · no automatic action"))))));
    const pending = recs.filter((r) => r.status === "pending"), done = recs.filter((r) => r.status !== "pending").slice(0, 25);
    root.replaceChildren(
      h("div", { class: "sec" }, h("h3", {}, "Health"),
        h("div", { class: "flex", style: { flexWrap: "wrap", gap: "8px" } },
          metric("Disk free", hl.disk_free_pct + "%"), metric("Memory available", hl.mem_available_pct == null ? "n/a" : hl.mem_available_pct + "%"),
          metric("Audit log", hl.audit.ok ? "intact (" + hl.audit.entries + ")" : "BROKEN"),
          metric("Code integrity", hl.code_integrity ? (hl.code_integrity.missing + hl.code_integrity.changed ? hl.code_integrity.missing + " missing, " + hl.code_integrity.changed + " modified" : "intact") : "no snapshot"),
          metric("Last restore point", hl.last_checkpoint ? fmt.ago(hl.last_checkpoint) : "none"),
          metric("Update", hl.update_pending ? "on trial: " + hl.update_pending.pending : "stable")),
        h("p", { class: "muted sm" }, "Metrics are read locally and never leave this device.")),
      h("div", { class: "sec" }, h("h3", {}, "Autonomy"), lvl,
        h("p", { class: "muted sm" }, "Changing this needs administrator confirmation. High-risk actions always need your approval, whatever the level.")),
      h("div", { class: "sec" }, h("h3", {}, "Diagnose"),
        h("button", { class: "pri", onclick: guard(async () => { const d = await api.post("/api/aim/diagnose", { act: false }); lastFindings = d.findings; toast("Diagnosis", d.findings.length ? d.findings.length + " finding(s)" : "Nothing needs attention", d.findings.length ? "warn" : "ok"); }) }, "Run diagnosis"),
        findings),
      h("div", { class: "sec" }, h("h3", {}, `Waiting for your decision (${pending.length})`), pending.length ? pending.map(rec) : h("div", { class: "muted" }, "Nothing pending.")),
      h("div", { class: "sec" }, h("h3", {}, "Allowed actions"), ...actions.map((a) => h("div", { class: "row" }, h("b", {}, a.name), pill(a.risk, RISK[a.risk]), pill(a.reversible ? "reversible" : "irreversible"), h("span", { class: "muted sm grow" }, a.desc)))),
      h("div", { class: "sec" }, h("h3", {}, "History"), done.length ? done.map(rec) : h("div", { class: "muted" }, "No actions yet.")));
    
  }
  await render();
} });
