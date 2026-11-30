// Screenshots of the customer and staff desks (EN and AR). Usage: node e2e/features.mjs <outdir>
import { chromium } from "playwright-core";
import fs from "node:fs";
const out = process.argv[2] ?? "/tmp/shots";
fs.mkdirSync(out, { recursive: true });
const URL = process.env.WEB_URL ?? "http://localhost:5173";
const PASS = "Nexus#Demo2026";
const browser = await chromium.launch({ executablePath: process.env.CHROME ?? "/usr/bin/google-chrome", args: ["--no-sandbox"] });
let bad = 0;
async function go(email, name, tabs, ar = false) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 860 } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("response", (r) => { if (r.status() >= 400) errors.push(`${r.status()} ${r.url()}`); });
  await page.goto(URL);
  await page.getByLabel(/^(Email|البريد الإلكتروني)$/).fill(email);
  await page.getByLabel(/^(Password|كلمة المرور)$/).fill(PASS);
  await page.getByRole("button", { name: /^(Sign in|تسجيل الدخول)$/ }).last().click();
  await page.locator(".side").waitFor();
  if (ar) await page.getByRole("button", { name: /^(Switch language|تغيير اللغة|العربية|English)/ }).first().click().catch(() => {});
  await page.locator(".side__nav .nav").nth(1).click();
  await page.waitForTimeout(1200);
  for (const [i, tab] of tabs.entries()) {
    if (tab) await page.getByRole("tab", { name: tab }).click().catch(async () => page.getByRole("button", { name: tab }).first().click());
    await page.waitForTimeout(900);
    await page.screenshot({ path: `${out}/f-${name}-${i + 1}.png` });
  }
  console.log(name, errors.length ? "ERRORS " + errors.join(" | ") : "ok");
  bad += errors.length;
  await ctx.close();
}
await go("ana.customer@example.test", "customer", [null, /Address/, /Prefer/, /Compare/]);
await go("ana.customer@example.test", "customer-ar", [null], true);
await go("sales@nexusretail.test", "sales", [null]);
await go("support@nexusretail.test", "support", [null]);
await go("logistics@nexusretail.test", "logistics", [null]);
await go("finance@nexusretail.test", "finance", [null]);
await browser.close();
process.exit(bad ? 1 : 0);
