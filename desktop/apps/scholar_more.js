/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
import * as m from "./scholar_math.js";
const lines = (t) => t.trim().split("\n").map((l) => l.split(/[,;\s]+/).filter(Boolean)).filter((l) => l.length);
const num = (s) => { const n = Number(s); if (!Number.isFinite(n)) throw new Error(`"${s}" is not a number`); return n; };
const need = (ok, msg) => { if (!ok) throw new Error(msg); };
const sum = (a) => a.reduce((x, y) => x + y, 0), mean = (a) => sum(a) / a.length;
const f = (n, d = 3) => Number(n.toFixed(d)).toString();
const pv = (p) => (p < 0.001 ? "p < 0.001" : "p = " + f(p));

// Upper tail of F(d1, d2), by Simpson integration.
function fTail(F, d1, d2) {
  const g = (x) => Math.sin(x) ** (d1 - 1) * Math.abs(Math.cos(x)) ** (d2 - 1);
  const area = (a, b) => { const n = 4000, h = (b - a) / n; let s = g(a) + g(b); for (let i = 1; i < n; i++) s += g(a + i * h) * (i % 2 ? 4 : 2); return s * h / 3; };
  return area(Math.asin(Math.sqrt(d1 * F / (d1 * F + d2))), Math.PI / 2) / area(0, Math.PI / 2);
}
const groups = (t) => lines(t).map((l) => { need(l.length > 1, "Each group needs at least two values"); return l.map(num); });
const ss = (a) => { const u = mean(a); return sum(a.map((x) => (x - u) ** 2)); };

export function tTest(t) {
  const g = groups(t); need(g.length === 2, "Enter two groups, one per line");
  const [a, b] = g, va = ss(a) / (a.length - 1) / a.length, vb = ss(b) / (b.length - 1) / b.length;
  need(va + vb > 0, "The values must vary");
  const T = (mean(a) - mean(b)) / Math.sqrt(va + vb), df = (va + vb) ** 2 / (va ** 2 / (a.length - 1) + vb ** 2 / (b.length - 1));
  const sp = Math.sqrt((ss(a) + ss(b)) / (a.length + b.length - 2));
  return `Welch t-test (two-tailed)\nMeans: ${f(mean(a))}, ${f(mean(b))}\nt = ${f(T)}\ndf = ${f(df, 2)}\n${pv(fTail(T * T, 1, df))}\nCohen's d = ${f((mean(a) - mean(b)) / sp)}`;
}
export function anova(t) {
  const g = groups(t); need(g.length > 1, "Enter at least two groups, one per line");
  const all = g.flat(), u = mean(all), B = sum(g.map((a) => a.length * (mean(a) - u) ** 2)), W = sum(g.map(ss));
  need(W > 0, "Values within groups must vary");
  const d1 = g.length - 1, d2 = all.length - g.length, F = (B / d1) / (W / d2);
  return `One-way ANOVA\nF(${d1}, ${d2}) = ${f(F)}\n${pv(fTail(F, d1, d2))}\nEta squared = ${f(B / (B + W))}`;
}
export function regression(t) {
  const text = m.regression(t), pts = lines(t).map((l) => l.map(Number));
  const [, a, b] = text.match(/y = (\S+) \+ (\S+)x/).map(Number), xs = pts.map((p) => p[0]);
  return { text, dots: pts, line: [Math.min(...xs), Math.max(...xs)].map((x) => [x, a + b * x]) };
}
export function levelling(t) {
  const L = lines(t), first = num(L.shift()?.[0]); let rl = first, hi = null, bs = 0, fs = 0;
  const out = L.map(([k, v]) => {
    const r = num(v), K = String(k).toUpperCase();
    if (K === "BS") { hi = rl + r; bs += r; return `BS ${f(r)}   HPC ${f(hi)}`; }
    need((K === "IS" || K === "FS") && hi !== null, "Use BS first, then IS or FS");
    rl = hi - r; if (K === "FS") fs += r; return `${K} ${f(r)}   RL ${f(rl)}`;
  });
  need(L.length && String(L.at(-1)[0]).toUpperCase() === "FS", "The last reading must be FS");
  return `Start RL ${f(first)}\n${out.join("\n")}\n\nCheck: ΣBS − ΣFS = ${f(bs - fs)}, last RL − first RL = ${f(rl - first)}`;
}
export function coordinates(t) {
  const p = lines(t).map((l) => { need(l.length === 2, "Each line needs easting and northing"); return l.map(num); });
  need(p.length > 2, "Enter at least three points in order around the boundary");
  const q = [...p.slice(1), p[0]];
  const A = Math.abs(sum(p.map(([x, y], i) => x * q[i][1] - q[i][0] * y))) / 2;
  return { text: `Area = ${f(A)} m² (${f(A / 10000, 4)} ha)\nPerimeter = ${f(sum(p.map(([x, y], i) => Math.hypot(q[i][0] - x, q[i][1] - y))))} m`, dots: p, line: [...p, p[0]], equal: true };
}
export function curve(t) {
  const v = lines(t).flat().map(num); need(v.length === 2 && v[0] > 0 && v[1] > 0 && v[1] < 180, "Enter radius and deflection angle (under 180°)");
  const [R, d] = v, h = d * Math.PI / 360;
  return `Tangent length = ${f(R * Math.tan(h))} m\nCurve length = ${f(2 * R * h)} m\nLong chord = ${f(2 * R * Math.sin(h))} m\nExternal distance = ${f(R * (1 / Math.cos(h) - 1))} m\nMid-ordinate = ${f(R * (1 - Math.cos(h)))} m`;
}
export function beam(t) {
  const text = m.beam(t), [L, w, P] = lines(t).flat().map(Number);
  const line = Array.from({ length: 61 }, (_, i) => { const x = L * i / 60; return [x, w * x * (L - x) / 2 + P * Math.min(x, L - x) / 2]; });
  return { text: text + "\n\nGraph: bending moment (kN·m) along the span (m)", line, dots: [] };
}
export function column(t) {
  const v = lines(t).flat().map(num); need(v.length === 4 && v.every((x) => x > 0), "Enter length, E, I and K (all positive)");
  const [L, E, I, K] = v;
  return `Effective length = ${f(K * L)} m\nEuler critical load = ${f(Math.PI ** 2 * E * 1e6 * I * 1e-8 / (K * L) ** 2, 1)} kN\nElastic theory for slender columns only; no safety factor.`;
}
