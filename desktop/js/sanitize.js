/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
// Clean HTML from an opened document using an allowlist. Parsed with DOMParser, so nothing runs or loads.
const TAGS = new Set("a b blockquote br code col colgroup div em font h1 h2 h3 h4 h5 h6 hr i img li mark ol p pre s span strike strong sub sup table tbody td tfoot th thead tr u ul".split(" "));
const ATTRS = new Set("align alt border cellpadding cellspacing color colspan data-comment face height href rowspan size src style title width".split(" "));
// Removed together with their contents. Other unknown tags are unwrapped so their text is kept.
const DROP = "script,style,iframe,frame,object,embed,link,meta,base,svg,math,template,noscript,select,textarea";

const safeAttr = (tag, name, value) => {
  if (!ATTRS.has(name)) return false;
  const v = value.replace(/[\u0000-\u0020]/g, "").toLowerCase();
  if (name === "href") return tag === "a" && /^(https?:|mailto:|#)/.test(v);
  if (name === "src") return tag === "img" && /^data:image\/(png|jpe?g|gif|webp);/.test(v);   // no remote tracking images
  if (name === "style") return !/url\(|image-set|expression|@import|\\|\/\*|position:(fixed|absolute|sticky)/.test(v);
  return true;
};

export function sanitizeHtml(src) {
  const doc = new DOMParser().parseFromString(src, "text/html");
  doc.querySelectorAll(DROP).forEach((e) => e.remove());
  for (const el of [...doc.body.querySelectorAll("*")]) {
    const tag = el.localName;
    if (!TAGS.has(tag)) { el.replaceWith(...el.childNodes); continue; }
    for (const { name, value } of [...el.attributes]) if (!safeAttr(tag, name, value)) el.removeAttribute(name);
  }
  return doc.body.innerHTML;
}
