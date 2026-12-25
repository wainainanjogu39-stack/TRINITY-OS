/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
const rows = (t) => t.trim().split("\n").map((l) => l.split(/[,;\t]+|\s+/).filter(Boolean)).filter((r) => r.length);
const num = (s) => { const n = Number(s); if (!Number.isFinite(n)) throw new Error(`"${s}" is not a number`); return n; };
const nums = (t) => rows(t).flat().map(num);
const sum = (a) => a.reduce((x, y) => x + y, 0);
const f = (n, d = 3) => Number(n.toFixed(d)).toString();
const need = (ok, msg) => { if (!ok) throw new Error(msg); };

export function describe(t) {
  const a = nums(t).sort((x, y) => x - y), n = a.length; need(n > 1, "Enter at least two numbers");
  const mean = sum(a) / n, sd = Math.sqrt(sum(a.map((x) => (x - mean) ** 2)) / (n - 1));
  const q = (p) => { const i = (n - 1) * p, l = Math.floor(i); return a[l] + (a[Math.ceil(i)] - a[l]) * (i - l); };
  return `n = ${n}\nMean = ${f(mean)}\nMedian = ${f(q(.5))}\nSample SD = ${f(sd)}\nMin = ${f(a[0])}, Max = ${f(a[n - 1])}\nQ1 = ${f(q(.25))}, Q3 = ${f(q(.75))}`;
}
export function regression(t) {
  const r = rows(t).map((x) => { need(x.length === 2, "Each line needs x and y"); return x.map(num); });
  need(r.length > 2, "Enter at least three x, y pairs");
  const mx = sum(r.map((p) => p[0])) / r.length, my = sum(r.map((p) => p[1])) / r.length;
  const sxx = sum(r.map((p) => (p[0] - mx) ** 2)), syy = sum(r.map((p) => (p[1] - my) ** 2)), sxy = sum(r.map((p) => (p[0] - mx) * (p[1] - my)));
  need(sxx > 0 && syy > 0, "x and y must each vary");
  const b = sxy / sxx, rr = sxy / Math.sqrt(sxx * syy);
  return `y = ${f(my - b * mx)} + ${f(b)}x\nPearson r = ${f(rr)}\nR² = ${f(rr * rr)}`;
}
function upperP(x, df) { // chi-square upper tail
  const a = df / 2, z = x / 2; let term = 1 / a, s = term, lg = 0;
  if (z === 0) return 1;
  for (let k = a; k > 1; k--) lg += Math.log(k - 1);
  if (df % 2) lg += Math.log(Math.PI) / 2;
  for (let n = 1; n < 2000; n++) { term *= z / (a + n); s += term; if (term < s * 1e-14) break; }
  return Math.max(0, 1 - s * Math.exp(-z + a * Math.log(z) - lg));
}
export function chiSquare(t) {
  const m = rows(t).map((r) => r.map(num)), c = m[0]?.length;
  need(m.length > 1 && c > 1 && m.every((r) => r.length === c && r.every((v) => v >= 0)), "Enter a table of counts, at least 2 × 2");
  const R = m.map(sum), C = m[0].map((_, j) => sum(m.map((r) => r[j]))), N = sum(R);
  need(R.every(Boolean) && C.every(Boolean), "No row or column may total zero");
  let x = 0, low = 0;
  m.forEach((r, i) => r.forEach((o, j) => { const e = R[i] * C[j] / N; x += (o - e) ** 2 / e; if (e < 5) low++; }));
  const df = (m.length - 1) * (c - 1), p = upperP(x, df);
  return `Chi-square = ${f(x)}\ndf = ${df}\np ${p < .001 ? "< 0.001" : "= " + f(p)}\nCramér's V = ${f(Math.sqrt(x / (N * (Math.min(m.length, c) - 1))))}` + (low ? `\nWarning: ${low} expected count(s) below 5` : "");
}
export function traverse(t) {
  const L = rows(t).map((r) => { need(r.length === 2, "Each line needs bearing and distance"); return r.map(num); });
  need(L.length > 2 && L.every(([, d]) => d > 0), "Enter at least three lines with positive distances");
  const d = L.map(([b, s]) => [s * Math.cos(b * Math.PI / 180), s * Math.sin(b * Math.PI / 180)]);
  const len = sum(L.map((l) => l[1])), eN = sum(d.map((v) => v[0])), eE = sum(d.map((v) => v[1])), e = Math.hypot(eN, eE);
  return `Misclosure = ${f(e, 4)} m\nPrecision = ${e < 1e-9 ? "closes exactly" : "1 : " + Math.round(len / e)}\n\nBowditch-adjusted lines (ΔN, ΔE):\n` +
    d.map(([n, x], i) => `${i + 1}: ${f(n - eN * L[i][1] / len)}, ${f(x - eE * L[i][1] / len)}`).join("\n");
}
export function beam(t) {
  const v = nums(t); need(v.length === 5, "Enter: span, UDL, central load, E, I");
  const [L, w, P, E, I] = v; need(L > 0 && E > 0 && I > 0 && w >= 0 && P >= 0, "Span, E, I must be positive; loads not negative");
  const EI = E * 1e9 * I * 1e-8 / 1000; // kN·m²
  return `Each reaction = ${f(w * L / 2 + P / 2)} kN\nMax bending moment = ${f(w * L * L / 8 + P * L / 4)} kN·m\nMax deflection = ${f((5 * w * L ** 4 / 384 + P * L ** 3 / 48) / EI * 1000, 2)} mm`;
}
export function areas(t) {
  const L = t.trim().split("\n").map((l) => l.split(",").map((s) => s.trim()));
  const [gross, plot] = L.shift().map(num); need(gross > 0 && plot > 0 && L.length, "Line 1: gross floor area, plot area. Then rooms");
  let net = 0;
  const out = L.map((r) => { need(r.length === 3, "Room lines: name, length, width"); const a = num(r[1]) * num(r[2]); need(a > 0, "Room sizes must be positive"); net += a; return `${r[0]}: ${f(a, 2)} m²`; });
  return out.join("\n") + `\n\nNet room area = ${f(net, 2)} m²\nNet / gross = ${f(net / gross * 100, 1)} %\nPlot ratio = ${f(gross / plot, 2)}`;
}
