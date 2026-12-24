// Behaviour tests for the office apps: Grid sort, Write find/replace, autosave recovery.
// Run:  node tests/test_office.js   (needs playwright + chromium)
const { chromium } = require("playwright"); const { spawn } = require("child_process"); const fs = require("fs"), os = require("os"), path = require("path");
(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "trinity-ui-")); fs.mkdirSync(tmp + "/user");
  const srv = spawn("python3", ["-m", "trinity_core"], { cwd: path.join(__dirname, "..", "core"), env: { ...process.env, TRINITY_HOME: tmp + "/home", TRINITY_USER_DIR: tmp + "/user", TRINITY_PORT: "7794" } });
  await new Promise((r) => setTimeout(r, 2500)); const tok = fs.readFileSync(tmp + "/home/session.token", "utf8").trim();
  const b = await chromium.launch(); const pg = await (await b.newContext({ viewport: { width: 1366, height: 800 } })).newPage(); const errs = [];
  pg.on("pageerror", (e) => errs.push("PAGEERR " + e.message));
  pg.on("response", (r) => r.status() >= 400 && !r.url().includes("/api/apps/undefined") && errs.push("HTTP" + r.status() + " " + r.url()));
  let fail = 0; const ok = (n, c) => { console.log((c ? "  ok   " : "  FAIL ") + n); if (!c) fail++; };
  for (let i = 0; ; i++) { try { await pg.goto("http://127.0.0.1:7794/?t=" + tok); break; } catch (e) { if (i > 20) throw e; await pg.waitForTimeout(500); } } await pg.waitForTimeout(1500);
  for (let i = 0; i < 8; i++) { for (const x of await pg.$$("input")) { const t = await x.getAttribute("type"), ph = (await x.getAttribute("placeholder")) || ""; try { if (t === "password") await x.fill("Correct-Horse-9!"); else if (/name/i.test(ph)) await x.fill("Tester"); } catch {} } const btn = await pg.$('button:has-text("Finish"), button:has-text("Continue"), button:has-text("Start")'); if (!btn) break; await btn.click().catch(() => {}); await pg.waitForTimeout(400); }
  await pg.waitForTimeout(1200); ok("first-run wizard completes and desktop appears", await pg.evaluate(() => !!document.querySelector("#bar button, #bar .tb, #bar *")));
  await pg.evaluate(() => document.querySelectorAll(".ov").forEach((x) => x.remove()));
  const r = await pg.evaluate(async () => {
    const U = await import("/js/officeutil.js"), { api } = await import("/js/core.js"), out = {};
    const cells = { A1: "Item", B1: "Qty", C1: "Double", A2: "b", B2: "3", C2: "=B2*2", A3: "a", B3: "1", C3: "=B3*2", A5: "Total", B5: "=SUM(B2:B3)" };
    const s = U.sortCells(cells, "B", true, (a) => (/^\d+$/.test(cells[a]) ? +cells[a] : cells[a] ?? ""));
    out.sort = s.A2 === "a" && s.C2 === "=B2*2" && s.C3 === "=B3*2" && s.B5 === "=SUM(B2:B3)";
    out.shift = U.shiftFormula('=A2+$B$1+C$4&"A2"', 3) === '=A5+$B$1+C$4&"A2"';
    const d = document.body.appendChild(Object.assign(document.createElement("div"), { contentEditable: "true", innerHTML: '<p class="x">class <b>p</b> p</p>' }));
    const n = U.replaceInDocument(d, "p", "q");
    out.replace = n === 2 && d.innerText.trim() === "class q q" && !!d.querySelector("p.x b");
    out.findOnly = U.parseReplace("word")[1] === null && U.replaceInDocument(d, "class", null) === 1 && d.innerText.includes("class");
    d.remove();
    await api.post("/api/files/write", { path: "Documents/r.twd", content: "<p>saved</p>" });
    await api.post("/api/files/write", { path: "Documents/r.twd.autosave", content: "<p>unsaved work</p>" });
    window.trinity.launch("write", { path: "Documents/r.twd" });
    return out;
  });
  for (const [k, v] of Object.entries(r)) ok(k, v);
  await pg.waitForTimeout(1500); await pg.click(".ov button.pri, .ov button.danger"); await pg.waitForTimeout(500);
  ok("autosave is restored", /unsaved work/.test(await pg.evaluate(() => [...document.querySelectorAll(".pgs")].map((x) => x.innerText).join())));
  const f = await pg.evaluate(async () => { const T = await import("/js/tridoc.js"), s = T.pack("grid", '{"cells":{}}');
    return { roundtrip: T.unpack(s, "grid").body === '{"cells":{}}' && !T.unpack(s.replace(/\n/g, "\r\n"), "grid").damaged, damage: T.unpack(s + "x", "grid").damaged, legacy: T.unpack("<p>old</p>", "text").body === "<p>old</p>" }; });
  for (const [k, v] of Object.entries(f)) ok("format " + k, v);
  // saved files reopen in their apps
  await pg.evaluate(async () => { const T = await import("/js/tridoc.js"), { api } = await import("/js/core.js");
    const put = (path, kind, body) => api.post("/api/files/write", { path, content: T.pack(kind, body) });
    await put("Documents/a.twd", "text", "<p>reopened text</p>"); await put("Documents/a.tmo", "motion", JSON.stringify({ clips: [{ type: "title", text: "reopened clip", dur: 3 }] }));
    window.trinity.launch("write", { path: "Documents/a.twd" }); window.trinity.launch("motion", { path: "Documents/a.tmo" }); });
  await pg.waitForTimeout(1500);
  const shown = await pg.evaluate(() => document.body.innerText);
  ok("text document reopens", shown.includes("reopened text") && !shown.includes("TRINITY-OFFICE")); ok("motion project reopens", shown.includes("reopened clip"));
  // Notes: switching notes straight after typing must not overwrite the other one
  await pg.evaluate(() => window.trinity.launch("notes"));
  const body = 'textarea[placeholder^="Write… use"]', add = async () => { await pg.click('button:has-text("+ New note")'); await pg.waitForTimeout(700); };
  await add(); await pg.fill(body, "first text"); await pg.waitForTimeout(900);
  await add(); await pg.fill(body, "second text");
  await pg.locator(".it", { hasText: "first text" }).click(); await pg.waitForTimeout(1200);
  const notes = await pg.evaluate(async () => (await (await import("/js/core.js")).api.get("/api/c/notes")));
  const all = JSON.stringify(notes); ok("notes keep their own text", all.includes("first text") && all.includes("second text"));
  if (errs.length) console.log(errs.join("\n")); await b.close(); srv.kill(); fs.rmSync(tmp, { recursive: true, force: true }); console.log(fail || errs.length ? "OFFICE FAILED" : "OFFICE PASSED"); process.exit(fail || errs.length ? 1 : 0);
})();
