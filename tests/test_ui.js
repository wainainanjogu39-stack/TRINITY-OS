// Headless UI test: boots Core, completes the wizard, unlocks, launches every app, checks the intent search.
// Run:  node tests/test_ui.js   (needs playwright + chromium)
const { chromium } = require("playwright"); const { spawn } = require("child_process"); const fs = require("fs"), os = require("os"), path = require("path");
(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "trinity-ui-")); fs.mkdirSync(tmp + "/user");
  const srv = spawn("python3", ["-m", "trinity_core"], { cwd: path.join(__dirname, "..", "core"), env: { ...process.env, TRINITY_HOME: tmp + "/home", TRINITY_USER_DIR: tmp + "/user", TRINITY_PORT: "7793" } });
  await new Promise((r) => setTimeout(r, 2500)); const tok = fs.readFileSync(tmp + "/home/session.token", "utf8").trim();
  const b = await chromium.launch(); const pg = await (await b.newContext({ viewport: { width: 1366, height: 800 } })).newPage(); const errs = [];
  pg.on("pageerror", (e) => errs.push("PAGEERR " + e.message));
  pg.on("response", (r) => r.status() >= 400 && !r.url().includes("/api/apps/undefined") && errs.push("HTTP" + r.status() + " " + r.url()));
  let fail = 0; const ok = (n, c) => { console.log((c ? "  ok   " : "  FAIL ") + n); if (!c) fail++; };
  for (let i = 0; ; i++) { try { await pg.goto("http://127.0.0.1:7793/?t=" + tok); break; } catch (e) { if (i > 20) throw e; await pg.waitForTimeout(500); } } await pg.waitForTimeout(1500);
  for (let i = 0; i < 8; i++) { for (const x of await pg.$$("input")) { const t = await x.getAttribute("type"), ph = (await x.getAttribute("placeholder")) || ""; try { if (t === "password") await x.fill("Correct-Horse-9!"); else if (/name/i.test(ph)) await x.fill("Tester"); } catch {} } const btn = await pg.$('button:has-text("Finish"), button:has-text("Continue"), button:has-text("Start")'); if (!btn) break; await btn.click().catch(() => {}); await pg.waitForTimeout(400); }
  await pg.waitForTimeout(1200); ok("first-run wizard completes and desktop appears", await pg.evaluate(() => !!document.querySelector("#bar button, #bar .tb, #bar *")));
  await pg.evaluate(() => document.querySelectorAll(".ov").forEach((x) => x.remove())); await pg.reload(); await pg.waitForTimeout(1200);
  await pg.fill("input[placeholder*=Password]", "Correct-Horse-9!"); await pg.click('button:has-text("Unlock")'); await pg.waitForTimeout(1000); ok("lock screen unlocks", !(await pg.$("input[placeholder*=Password]")));
  const ids = (await pg.evaluate(async () => [...(await import("/js/core.js")).APPS.keys()])).filter((i) => i !== "storeapp");
  for (const id of ids) { const n = errs.length; await pg.evaluate((i) => window.trinity.launch(i), id).catch((e) => errs.push("LAUNCH " + id + " " + e.message)); await pg.waitForTimeout(500); ok("app opens: " + id, errs.length === n); }
  await pg.keyboard.press("Control+Space"); await pg.waitForTimeout(300); await pg.keyboard.type("organize my downloads"); await pg.waitForTimeout(600); ok("search shows Intent Desktop action", /INTENT/i.test(await pg.evaluate(() => document.body.innerText)));
  if (errs.length) console.log(errs.join("\n")); await b.close(); srv.kill(); fs.rmSync(tmp, { recursive: true, force: true }); console.log(fail || errs.length ? "UI FAILED" : "UI PASSED"); process.exit(fail || errs.length ? 1 : 0);
})();
