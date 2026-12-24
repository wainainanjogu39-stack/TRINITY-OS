// Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
// SPDX-License-Identifier: GPL-3.0-only
// Pure helpers for the office apps.

/** Shift relative row numbers in a formula by d, as when its row moves. Strings and $rows are left alone. */
export const shiftFormula = (f, d) => f.replace(/"[^"]*"|(\$?[A-Z]{1,3})(\$?)(\d+)/gi, (m, col, abs, row) => (col === undefined || abs ? m : col + Math.max(1, +row + d)));

/** Sort data rows 2..max by the computed value in col. Trailing total rows (formulas over a range) stay put. */
export function sortCells(cells, col, asc, valueOf) {
  const rows = new Map();
  for (const [a, v] of Object.entries(cells)) { const [, c, r] = a.match(/^([A-Z]+)(\d+)$/); if (+r > 1) (rows.get(+r) || rows.set(+r, {}).get(+r))[c] = v; }
  const slots = [...rows.keys()].sort((a, b) => a - b);
  const isTotal = (r) => Object.values(rows.get(r)).some((v) => String(v).startsWith("=") && /[A-Z]\$?\d+:\$?[A-Z]+\$?(\d+)/i.test(v) && [...String(v).matchAll(/:\$?[A-Z]+\$?(\d+)/gi)].some((m) => +m[1] !== r));
  while (slots.length && isTotal(slots[slots.length - 1])) slots.pop();
  const data = slots.map((r) => ({ r, row: rows.get(r), key: valueOf(col + r) }));
  data.sort((a, b) => {
    const x = a.key, y = b.key;
    if (x === "" || y === "") return (x === "") - (y === "");   // blanks last either way
    const n = typeof x === "number" && typeof y === "number";
    return (n ? x - y : String(x).localeCompare(String(y))) * (asc ? 1 : -1);
  });
  const out = { ...cells };
  for (const r of slots) for (const c of Object.keys(rows.get(r))) delete out[c + r];
  data.forEach(({ r, row }, i) => { for (const [c, v] of Object.entries(row)) out[c + slots[i]] = String(v).startsWith("=") ? shiftFormula(String(v), slots[i] - r) : v; });
  return out;
}

/** "find => replace" -> [find, replace]; replace is null when there is no "=>", so nothing gets deleted. */
export function parseReplace(q) {
  const i = q.indexOf("=>");
  return i < 0 ? [q.trim(), null] : [q.slice(0, i).trim(), q.slice(i + 2).trim()];
}

/** Replace text inside root's text only, never its markup. Returns the number of matches. */
export function replaceInDocument(root, find, repl) {
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), hits = [];
  for (let n; (n = walk.nextNode()); ) for (let i = n.data.indexOf(find); find && i >= 0; i = n.data.indexOf(find, i + find.length)) hits.push([n, i]);
  if (repl === null) return hits.length;
  root.focus();
  for (const [n, i] of hits.reverse()) {                        // back to front keeps earlier offsets valid
    const range = document.createRange(); range.setStart(n, i); range.setEnd(n, i + find.length);
    const sel = getSelection(); sel.removeAllRanges(); sel.addRange(range);
    document.execCommand(repl ? "insertText" : "delete", false, repl);   // stays on the undo stack
  }
  return hits.length;
}
