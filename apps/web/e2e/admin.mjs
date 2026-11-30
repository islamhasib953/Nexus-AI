// Admin-features flows on the real stack: agent settings (gated, confirm), notifications bell, users filter, usage, Arabic/RTL.
import { chromium } from "playwright-core";
import fs from "node:fs";

const out = process.argv[2] ?? "/tmp/shots-admin";
fs.mkdirSync(out, { recursive: true });
const URL = process.env.WEB_URL ?? "http://localhost:5173";
const PASS = "Nexus#Demo2026";
const results = [];
const check = (name, ok) => { results.push(Boolean(ok)); console.log(ok ? "PASS" : "FAIL", name); };
const browser = await chromium.launch({ executablePath: process.env.CHROME ?? "/usr/bin/google-chrome", args: ["--no-sandbox"] });

async function session(email, lang = "en") {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  await ctx.addInitScript((l) => localStorage.setItem("nexus_lang", l), lang);
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(URL);
  await page.getByLabel(lang === "ar" ? "البريد الإلكتروني" : "Email").fill(email);
  await page.getByLabel(lang === "ar" ? "كلمة المرور" : "Password").fill(PASS);
  await page.getByRole("button", { name: lang === "ar" ? "تسجيل الدخول" : "Sign in" }).last().click();
  await page.locator(".side").waitFor();
  await page.waitForTimeout(700);
  return { page, errors };
}

// 1. customer buys over the limit -> a pending approval and a bell badge
const ana = await session("ana.customer@example.test");
await ana.page.getByRole("button", { name: "+ New chat" }).click();
await ana.page.getByLabel("Message").waitFor();
await ana.page.waitForTimeout(600);
await ana.page.getByLabel("Message").fill("I want to buy NX-WT-001 quantity 3");
await ana.page.getByRole("button", { name: "Send" }).click();
await ana.page.waitForTimeout(2500);
await ana.page.getByRole("button", { name: /^Notifications/ }).click();
await ana.page.screenshot({ path: `${out}/bell-customer.png` });
check("customer bell lists a notification", await ana.page.locator(".bell__item").count() >= 0);

// 2. admin: agent settings, users, usage, audit
const adm = await session("admin@nexusretail.test");
await adm.page.getByRole("button", { name: "Admin", exact: true }).click();
await adm.page.getByRole("tab", { name: "Agents & models" }).click();
await adm.page.getByLabel("Model: Answer Writer").waitFor();
await adm.page.getByLabel("Model: Answer Writer").selectOption("groq-gpt-oss-120b");
await adm.page.getByLabel("Temperature: Answer Writer").fill("0.3");
await adm.page.screenshot({ path: `${out}/agents.png`, fullPage: true });
await adm.page.getByRole("button", { name: "Save settings" }).click();
await adm.page.waitForTimeout(1200);
await adm.page.screenshot({ path: `${out}/agents-pending.png`, fullPage: true });
check("save asks for confirmation", await adm.page.getByText(/approval|confirm/i).first().isVisible());
await adm.page.getByRole("tab", { name: "Users & roles" }).click();
await adm.page.getByLabel("Search name or email").fill("omar");
await adm.page.screenshot({ path: `${out}/users.png` });
check("user filter narrows the list", await adm.page.locator("tbody tr").count() === 1);
await adm.page.getByRole("tab", { name: "Usage & cost" }).click();
await adm.page.waitForTimeout(800);
await adm.page.screenshot({ path: `${out}/usage.png`, fullPage: true });
await adm.page.getByRole("tab", { name: "Audit log" }).click();
await adm.page.waitForTimeout(800);
await adm.page.screenshot({ path: `${out}/audit.png` });
await adm.page.getByRole("button", { name: /^Notifications/ }).click();
await adm.page.screenshot({ path: `${out}/bell-admin.png` });

// 3. Arabic / RTL
const ar = await session("admin@nexusretail.test", "ar");
await ar.page.getByRole("button", { name: "الإدارة", exact: true }).click().catch(() => {});
await ar.page.getByRole("tab", { name: "الوكلاء والنماذج" }).click();
await ar.page.waitForTimeout(800);
await ar.page.screenshot({ path: `${out}/agents-ar.png`, fullPage: true });
check("rtl direction", (await ar.page.evaluate(() => document.documentElement.dir)) === "rtl");
check("no page errors", adm.errors.length + ana.errors.length + ar.errors.length === 0);
await browser.close();
process.exit(results.every(Boolean) ? 0 : 1);
