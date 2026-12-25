/* SPDX-License-Identifier: GPL-3.0-only */
// Run: node tests/test_scholar.mjs
import assert from "node:assert/strict";
import * as m from "../desktop/apps/scholar_math.js";
import * as x from "../desktop/apps/scholar_more.js";
const has = (r, ...want) => { const t = r.text ?? r; for (const w of want) assert.ok(t.includes(w), `missing "${w}" in:\n${t}`); };
has(m.describe("2 4 4 4 5 5 7 9"), "Mean = 5", "Sample SD = 2.138");
has(x.regression("1,3\n2,5\n3,7"), "y = 1 + 2x");
has(x.tTest("1 2 3 4 5\n3 4 5 6 7"), "t = -2", "df = 8", "p = 0.081");
has(x.anova("1 2 3\n2 3 4\n5 6 7"), "F(2, 6) = 13", "p = 0.007");
has(m.chiSquare("30,20\n15,35"), "Chi-square = 9.091", "p = 0.003");
has(m.traverse("0,100\n90,100\n180,100\n270,100"), "closes exactly");
has(x.levelling("100\nBS 1.5\nFS 0.9"), "RL 100.6");
has(x.coordinates("0,0\n10,0\n10,10\n0,10"), "Area = 100 m²");
has(x.curve("200,90"), "Tangent length = 200 m");
has(x.beam("6,10,20,200,20000"), "Max bending moment = 75", "6.47 mm");
has(x.column("3,200,2000,1"), "4386.5 kN");
has(m.areas("120,300\nA,6,4"), "Plot ratio = 0.4");
assert.throws(() => m.describe("1 a"));
assert.throws(() => x.tTest("1 1\n1 1"));
console.log("Academic Lab: all checks passed");
