// Run: node tests/test_sanitize.js (needs playwright + chromium)
const { chromium } = require("playwright"); const fs = require("fs"), path = require("path");
(async () => {
  const b = await chromium.launch(), pg = await b.newPage();
  const code = fs.readFileSync(path.join(__dirname, "../desktop/js/sanitize.js"), "utf8").replace("export function", "function");
  const out = await pg.evaluate(([c]) => new Function("s", c + ";return sanitizeHtml(s)")(
    `<h1>Title</h1><img src=x onerror=alert(1)><img src="data:image/png;base64,AA=="><a href=" JaVaScRiPt:alert(1)">a</a><a href="https://example.com">b</a><svg onload=alert(1)></svg><iframe srcdoc="x"></iframe><p ONCLICK='x()'><mark data-comment="n">m</mark></p><img src="https://track.example/p.gif"><div style="background:url(https://track.example/b)">d</div><form><button>keepme</button></form><font face="Georgia" size="5">f</font><table border="1"><tr><td>c</td></tr></table>`), [code]);
  await b.close();
  const good = !/onerror|onload|onclick|javascript|<svg|<iframe|src="x"/i.test(out) && /<h1>Title/.test(out) && /data:image\/png/.test(out) && /https:\/\/example.com/.test(out) && /data-comment/.test(out) && !/track\.example|<form|<button/.test(out) && /keepme/.test(out) && /face="Georgia"/.test(out) && /<td>c/.test(out);
  console.log(good ? "SANITIZE PASSED" : "SANITIZE FAILED: " + out); process.exit(good ? 0 : 1);
})();
