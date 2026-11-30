// Drives the real API + web dev server with system Chrome. Usage: node e2e/run.mjs <outdir>
import { chromium } from "playwright-core";
import fs from "node:fs";

const out = process.argv[2] ?? "/tmp/shots";
fs.mkdirSync(out, { recursive: true });
const URL = process.env.WEB_URL ?? "http://localhost:5173";
const PASS = "Nexus#Demo2026";
const results = [];
const check = (name, ok, extra = "") => { results.push({ name, ok: Boolean(ok), extra }); console.log(ok ? "PASS" : "FAIL", name, extra); };

const browser = await chromium.launch({ executablePath: process.env.CHROME ?? "/usr/bin/google-chrome", args: ["--no-sandbox"] });

async function session(email, viewport = { width: 1280, height: 800 }) {
  const ctx = await browser.newContext({ viewport });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.goto(URL);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASS);
  await page.getByRole("button", { name: "Sign in" }).last().click();
  await page.getByRole("button", { name: "+ New chat" }).waitFor();
  await page.waitForTimeout(800);
  return { ctx, page, errors };
}

async function ask(page, text) {
  if (!(await page.getByLabel("Message").count())) await page.getByRole("button", { name: "Start a chat" }).click();
  await page.getByLabel("Message").waitFor();
  const before = await page.locator(".bubble--assistant").count();
  await page.getByLabel("Message").fill(text);
  await page.getByRole("button", { name: "Send" }).click();
  await page.locator(".bubble--assistant").nth(before).waitFor({ timeout: 60000 });
  await page.getByRole("button", { name: "Send" }).waitFor({ timeout: 60000 });
  await page.waitForTimeout(400);
  return page.locator(".bubble--assistant").last().innerText();
}

// auth screen, desktop + mobile, bad login
{
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const page = await ctx.newPage();
  await page.goto(URL);
  await page.screenshot({ path: `${out}/01-auth-desktop.png` });
  await page.getByLabel("Email").fill("nobody@example.test");
  await page.getByLabel("Password").fill("Wrong#Pass1");
  await page.getByRole("button", { name: "Sign in" }).last().click();
  await page.getByRole("alert").waitFor();
  check("bad login shows alert", true, await page.getByRole("alert").innerText());
  await page.screenshot({ path: `${out}/02-auth-error.png` });
  await page.setViewportSize({ width: 375, height: 740 });
  await page.screenshot({ path: `${out}/03-auth-mobile.png` });
  await ctx.close();
}

// customer
{
  const { ctx, page, errors } = await session("ana.customer@example.test");
  await page.screenshot({ path: `${out}/10-customer-home.png` });
  const reply = await ask(page, "Where is my order?");
  check("customer got a reply", reply.length > 0, reply.slice(0, 80));
  await page.screenshot({ path: `${out}/11-customer-chat.png` });
  const ar = await ask(page, "أين طلبي؟ أريد معرفة حالة الشحن");
  check("arabic reply received", ar.length > 0, ar.slice(0, 60));
  const dir = await page.locator(".bubble--user p").last().evaluate((el) => getComputedStyle(el).direction);
  check("arabic user bubble renders rtl", dir === "rtl", dir);
  await page.screenshot({ path: `${out}/12-customer-arabic.png` });
  fs.writeFileSync("/tmp/nx-upload.txt", "Warranty note: my blender model BX-9 was bought in March.");
  await page.locator('input[type=file]').first().setInputFiles("/tmp/nx-upload.txt");
  await page.getByText("nx-upload.txt").first().waitFor({ timeout: 15000 });
  check("upload chip appears", true);
  await page.screenshot({ path: `${out}/13-customer-upload.png` });
  await page.getByLabel("Remove nx-upload.txt").click();
  await page.waitForTimeout(500);
  check("upload chip removed", (await page.getByText("nx-upload.txt").count()) === 0);
  // rename + delete
  await page.getByLabel(/^Rename /).first().click({ force: true });
  const input = page.getByLabel("Conversation name");
  await input.fill("Renamed chat");
  await input.press("Enter");
  await page.getByText("Renamed chat").first().waitFor();
  check("rename works", true);
  await page.getByLabel("Delete Renamed chat").click({ force: true });
  await page.getByRole("button", { name: "Yes" }).click();
  await page.waitForTimeout(700);
  check("delete works", (await page.getByText("Renamed chat").count()) === 0);
  check("customer: no admin nav", (await page.getByRole("button", { name: "Admin" }).count()) === 0);
  check("customer: no console errors", errors.length === 0, errors.join(" | ").slice(0, 200));
  await ctx.close();
}

// customer mobile
{
  const { ctx, page } = await session("ana.customer@example.test", { width: 375, height: 740 });
  await page.screenshot({ path: `${out}/20-mobile-chat.png` });
  const toggle = page.getByLabel("Open menu");
  check("mobile toggle visible", await toggle.isVisible());
  check("mobile sidebar offscreen when closed", (await page.locator("#sidebar").boundingBox()).x < 0);
  await toggle.click();
  await page.waitForTimeout(350);
  check("mobile sidebar visible when open", (await page.locator("#sidebar").boundingBox()).x >= 0);
  await page.screenshot({ path: `${out}/21-mobile-menu-open.png` });
  await page.getByLabel("Close menu", { exact: true }).click({ position: { x: 360, y: 400 } });
  await page.waitForTimeout(350);
  check("mobile sidebar closes on scrim", (await page.locator("#sidebar").boundingBox()).x < 0);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  check("no horizontal overflow on mobile", !overflow);
  await ctx.close();
}

// staff roles
for (const [name, email, q] of [["sales", "sales@nexusretail.test", "Show me the top selling products and open orders"], ["finance", "finance@nexusretail.test", "Summarize unpaid invoices and refunds"], ["support", "support@nexusretail.test", "Which tickets are open?"], ["logistics", "logistics@nexusretail.test", "Which shipments are delayed?"]]) {
  const { ctx, page, errors } = await session(email);
  const reply = await ask(page, q);
  check(`${name} got a reply`, reply.length > 0, reply.slice(0, 80));
  await page.screenshot({ path: `${out}/30-${name}-chat.png` });
  check(`${name}: no admin nav`, (await page.getByRole("button", { name: "Admin" }).count()) === 0);
  check(`${name}: no console errors`, errors.length === 0, errors.join(" | ").slice(0, 200));
  await ctx.close();
}

// admin
{
  const { ctx, page, errors } = await session("admin@nexusretail.test");
  await page.getByRole("button", { name: "Admin" }).click();
  await page.getByRole("heading", { name: "Administration" }).waitFor();
  await page.getByLabel("Role for ana.customer@example.test").waitFor();
  await page.screenshot({ path: `${out}/40-admin-users.png` });
  const sel = page.getByLabel("Role for ana.customer@example.test");
  await sel.selectOption("support");
  await page.locator(".notice--pending").waitFor();
  await page.screenshot({ path: `${out}/40b-admin-role-pending.png` });
  check("admin role change is gated: pending-approval notice, role unchanged", (await sel.inputValue()) === "customer" && !(await page.getByText(/is now support/).count()));
  check("admin cannot edit own role", await page.getByLabel("Role for admin@nexusretail.test").isDisabled());
  await page.getByRole("tab", { name: "Knowledge" }).click();
  await page.getByLabel("Title").fill("سياسة الإرجاع التجريبية");
  await page.getByLabel("Content").fill("يمكن إرجاع المنتجات خلال 14 يوما من الشراء.");
  await page.getByRole("button", { name: "Add to knowledge" }).click();
  await page.getByText(/^Saved/).waitFor();
  await page.screenshot({ path: `${out}/41-admin-knowledge.png` });
  check("admin knowledge add", true);
  await page.getByLabel("Delete سياسة الإرجاع التجريبية").click();
  await page.locator(".notice--pending").waitFor();
  check("admin knowledge delete is gated: pending notice, document still listed", (await page.locator("td", { hasText: "سياسة الإرجاع التجريبية" }).count()) === 1);
  await page.getByRole("tab", { name: "Service health" }).click();
  await page.getByText("Model providers").waitFor();
  await page.screenshot({ path: `${out}/42-admin-health.png` });
  await page.setViewportSize({ width: 375, height: 740 });
  await page.getByRole("tab", { name: "Users & roles" }).click();
  await page.screenshot({ path: `${out}/43-admin-mobile.png` });
  check("admin: no console errors", errors.length === 0, errors.join(" | ").slice(0, 200));
  await ctx.close();
}

await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
