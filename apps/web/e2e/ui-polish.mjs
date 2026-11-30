// Screenshots of key screens: EN/AR x desktop/mobile. Usage: node e2e/ui-polish.mjs <outdir>
import { chromium } from "playwright-core";
import fs from "node:fs";
const out = process.argv[2] ?? "/tmp/shots-polish";
fs.mkdirSync(out, { recursive: true });
const URL = process.env.WEB_URL ?? "http://localhost:5173";
const PASS = "Nexus#Demo2026";
const browser = await chromium.launch({ executablePath: process.env.CHROME ?? "/usr/bin/google-chrome", args: ["--no-sandbox"] });
const VIEWS = { d: { width: 1280, height: 800 }, m: { width: 390, height: 800 } };
let bad = 0;
async function run(lang, vk, account, label, steps) {
  const ctx = await browser.newContext({ viewport: VIEWS[vk], deviceScaleFactor: vk === "m" ? 2 : 1 });
  await ctx.addInitScript((l) => localStorage.setItem("nexus_lang", l), lang);
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  const tag = `${label}-${lang}-${vk}`;
  await page.goto(URL);
  if (!account) { await page.waitForTimeout(600); await page.screenshot({ path: `${out}/${tag}-1.png` }); await ctx.close(); return; }
  await page.locator("input[type=email], input[autocomplete=username], input").first().fill(account);
  await page.locator("input[type=password]").first().fill(PASS);
  await page.locator("form button[type=submit], form .btn--primary").last().click();
  await page.locator(".side").waitFor({ state: "attached" });
  await page.waitForTimeout(800);
  const menu = async () => { if (vk === "m") await page.locator(".topbar .btn").click(); await page.waitForTimeout(250); };
  let n = 0;
  const shot = async (name) => { await page.waitForTimeout(700); await page.screenshot({ path: `${out}/${tag}-${++n}-${name}.png`, fullPage: false }); };
  await shot("home");
  const navCount = await page.locator(".side__nav .nav").count();
  for (const s of steps) {
    if (s === "desk" || s === "admin") {
      await menu();
      await page.locator(".side__nav .nav").nth(s === "desk" ? 1 : navCount - 1).click();
      await page.waitForTimeout(900);
      const tabs = page.locator('[role=tab]');
      const tc = await tabs.count();
      await shot(s);
      for (let i = 1; i < tc && s === "admin"; i++) { await tabs.nth(i).click(); await shot(`${s}-tab${i}`); }
      if (s === "desk") for (let i = 1; i < tc; i++) { await tabs.nth(i).click(); await shot(`desk-tab${i}`); }
    }
  }
  if (vk === "m") { await menu(); await page.waitForTimeout(300); await page.screenshot({ path: `${out}/${tag}-menu.png` }); }
  console.log(tag, errors.length ? "ERRORS " + errors.join("|") : "ok");
  bad += errors.length;
  await ctx.close();
}
for (const lang of ["en", "ar"]) for (const vk of ["d", "m"]) {
  await run(lang, vk, null, "auth");
  await run(lang, vk, "ana.customer@example.test", "cust", ["desk"]);
  await run(lang, vk, "support@nexusretail.test", "support", ["desk"]);
  await run(lang, vk, "admin@nexusretail.test", "admin", ["admin"]);
}
await run("en", "d", "sales@nexusretail.test", "sales", ["desk"]);
await run("en", "d", "logistics@nexusretail.test", "logi", ["desk"]);
await run("en", "d", "finance@nexusretail.test", "fin", ["desk"]);
await browser.close();
process.exit(bad ? 1 : 0);
