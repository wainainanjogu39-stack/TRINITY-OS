/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
import { h, registerApp, toast } from "../js/core.js";
import * as m from "./scholar_math.js";
import * as x from "./scholar_more.js";

const FIELDS = {
  "Social science": [
    ["Descriptives", m.describe, "Numbers", "12 15 11 18 20 14 16"],
    ["Regression", x.regression, "One x, y pair per line", "1, 2.1\n2, 3.9\n3, 6.2\n4, 7.8"],
    ["t-test", x.tTest, "Two groups, one per line", "12 14 15 16 18\n10 11 12 13 15"],
    ["ANOVA", x.anova, "One group per line", "4 5 6 5\n6 7 8 7\n9 8 10 9"],
    ["Chi-square", m.chiSquare, "Table of observed counts", "30, 20\n15, 35"],
  ],
  "Surveying": [
    ["Traverse", m.traverse, "Bearing (decimal degrees), distance (m)", "0, 100\n90, 100.02\n180, 99.97\n270, 100"],
    ["Levelling", x.levelling, "Line 1: benchmark RL. Then BS, IS or FS with its reading", "100\nBS 1.5\nIS 1.2\nFS 0.9\nBS 1.1\nFS 1.8"],
    ["Area", x.coordinates, "Easting, northing of each corner, in order", "0, 0\n40, 0\n45, 30\n5, 35"],
    ["Curve", x.curve, "Radius (m), deflection angle (degrees)", "200, 45"],
  ],
  "Engineering": [
    ["Beam", x.beam, "Span m, UDL kN/m, central load kN, E GPa, I cm⁴", "6, 10, 20, 200, 20000"],
    ["Column", x.column, "Length m, E GPa, I cm⁴, effective length factor K", "3, 200, 2000, 1"],
  ],
  "Architecture": [["Rooms", m.areas, "Line 1: gross floor area, plot area (m²). Then: room, length, width (m)", "120, 300\nLiving, 6, 4.5\nBedroom, 4, 3.5\nKitchen, 4, 3"]],
};

const METHODS = {
  Descriptives: "Sample SD uses n − 1. Quartiles use linear interpolation.",
  Regression: "Ordinary least squares, one predictor. Check the graph for curvature and outliers.",
  "t-test": "Welch, two-tailed, independent groups. Assumes roughly normal data. Cohen's d uses the pooled SD.",
  ANOVA: "One-way, independent groups. Assumes similar variances and roughly normal data. No post-hoc tests.",
  "Chi-square": "Pearson test of independence on counts, without continuity correction.",
  Traverse: "Bearings clockwise from north. Misclosure distributed by the Bowditch rule.",
  Levelling: "Height of plane of collimation method. The arithmetic check does not prove field accuracy.",
  Area: "Shoelace formula on plane coordinates. Boundary must not cross itself.",
  Curve: "Simple circular curve.",
  Beam: "Linear elastic, simply supported, point load at midspan. Self-weight only if included in the UDL. No code checks.",
  Column: "Euler elastic buckling. Does not check slenderness, yield or design code factors.",
  Rooms: "Rectangular rooms. Area definitions vary between local standards.",
};

function graph({ dots, line, equal }) {
  const all = [...dots, ...line], ax = (i) => all.map((p) => p[i]);
  const x0 = Math.min(...ax(0)), y0 = Math.min(...ax(1));
  let w = Math.max(...ax(0)) - x0 || 1, hh = Math.max(...ax(1)) - y0 || 1;
  let sx = 520 / w, sy = 220 / hh; if (equal) sx = sy = Math.min(sx, sy);
  const at = ([a, b]) => [40 + (a - x0) * sx, 240 - (b - y0) * sy];
  const svg = (tag, attrs, text) => { const e = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); if (text) e.textContent = text; return e; };
  const g = svg("svg", { viewBox: "0 0 600 280", width: "100%", style: "max-width:600px" });
  g.append(svg("polyline", { points: line.map((p) => at(p).join(",")).join(" "), fill: "none", stroke: "#2dd4bf", "stroke-width": 2 }),
    ...dots.map((p) => svg("circle", { cx: at(p)[0], cy: at(p)[1], r: 4, fill: "#60a5fa" })),
    svg("text", { x: 40, y: 270, fill: "currentColor", "font-size": 12 }, `x: ${+x0.toFixed(2)} to ${+(x0 + w).toFixed(2)}   y: ${+y0.toFixed(2)} to ${+(y0 + hh).toFixed(2)}`));
  return g;
}

registerApp({ id: "scholar", name: "Academic Lab", icon: "grid", cat: "Office", desc: "Statistics, surveying, engineering and architecture tools", singleton: true, w: 820, h: 640, open({ el }) {
  const method = h("p", { class: "sm" }), title = h("input", { placeholder: "Project title" }), by = h("input", { placeholder: "Prepared by" }), hint = h("p"), input = h("textarea", { rows: 7, style: { width: "100%" } }), out = h("pre", { class: "mono", style: { whiteSpace: "pre-wrap" } });
  const chart = h("div"), bar = h("div", { class: "flex", style: { flexWrap: "wrap" } });
  let tool;
  const clear = () => { out.textContent = ""; chart.replaceChildren(); };
  const pick = (t) => { tool = t; hint.textContent = t[2]; method.textContent = "Method: " + METHODS[t[0]]; input.value = t[3]; clear(); };
  const field = (name) => { bar.replaceChildren(...FIELDS[name].map((t) => h("button", { onclick: () => pick(t) }, t[0]))); pick(FIELDS[name][0]); };
  const run = () => { clear(); try { const r = tool[1](input.value); out.textContent = r.text ?? r; if (r.line) chart.append(graph(r)); } catch (e) { out.textContent = "Error: " + e.message; } };
  const report = () => {
    if (!out.textContent || out.textContent.startsWith("Error:")) return toast("Academic Lab", "Calculate a valid result first", "warn");
    const text = [`${title.value || "Untitled project"}`, `Prepared by: ${by.value || "-"}`, `Date: ${new Date().toISOString().slice(0, 10)}`, `Calculation: ${tool[0]}`,
      "", "INPUT", tool[2], input.value, "", "METHOD AND ASSUMPTIONS", METHODS[tool[0]], "", "RESULTS", out.textContent, "", "Checked by: ____________   Date: ________"].join("\n");
    const a = h("a", { href: URL.createObjectURL(new Blob([text], { type: "text/plain" })), download: `${tool[0]}-report.txt` });
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  input.addEventListener("input", clear);
  const file = h("input", { type: "file", accept: ".csv,.txt", onchange: async (e) => {
    const f = e.target.files[0]; if (!f) return;
    if (f.size > 200000) return toast("Academic Lab", "File is too large (limit 200 KB)", "warn");
    input.value = await f.text(); clear(); e.target.value = "";
  } });
  const copy = async () => { try { await navigator.clipboard.writeText(out.textContent); toast("Academic Lab", "Results copied"); } catch { toast("Academic Lab", "Could not copy", "warn"); } };
  el.append(h("div", { class: "sec", style: { overflow: "auto", height: "100%" } },
    h("div", { class: "flex", style: { flexWrap: "wrap" } }, ...Object.keys(FIELDS).map((n) => h("button", { class: "pri", onclick: () => field(n) }, n))),
    bar, h("div", { class: "flex" }, title, by), hint, method, input,
    h("div", { class: "flex" }, h("button", { class: "pri", onclick: run }, "Calculate"), h("button", { onclick: copy }, "Copy results"), h("button", { onclick: report }, "Download report"), h("label", {}, "Load CSV or text: ", file)),
    out, chart, h("p", { class: "sm" }, "For study only. Check results independently before real design, survey or research use.")));
  field("Social science");
} });
