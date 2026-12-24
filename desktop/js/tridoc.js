// Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
// SPDX-License-Identifier: GPL-3.0-only
// TRINITY Office format 1: a readable header, one blank line, then the content. See docs/FORMATS.md.

const checksum = (s) => { let h = 0x811c9dc5; for (const b of new TextEncoder().encode(s)) h = Math.imul(h ^ b, 0x01000193) >>> 0; return h.toString(16).padStart(8, "0"); };

export const pack = (kind, body) => `TRINITY-OFFICE 1\nkind: ${kind}\nsaved: ${new Date().toISOString()}\ncheck: ${checksum(body)}\n\n${body}`;

/** Returns { body, damaged }. Files saved before this format have no header and are returned unchanged. */
export function unpack(content, kind) {
  if (!content.startsWith("TRINITY-OFFICE ")) return { body: content, damaged: false };
  const text = content.replace(/\r\n/g, "\n"), cut = text.indexOf("\n\n");
  const head = text.slice(0, cut).split("\n"), body = text.slice(cut + 2);
  const get = (k) => head.find((l) => l.startsWith(k + ": "))?.slice(k.length + 2);
  if (head[0] !== "TRINITY-OFFICE 1") throw new Error("This file needs a newer TRINITY Office");
  if (get("kind") !== kind) throw new Error(`This is a ${get("kind")} file, not a ${kind} file`);
  return { body, damaged: get("check") !== checksum(body) };
}
