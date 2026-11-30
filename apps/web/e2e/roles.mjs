// Per-role flows against the real API + dev server. Usage: node e2e/roles.mjs <outdir>
import { chromium } from "playwright-core";
import fs from "node:fs";

const out = process.argv[2] ?? "/tmp/shots";
fs.mkdirSync(out, { recursive: true });
const URL = process.env.WEB_URL ?? "http://localhost:5173";
const PASS = "Nexus#Demo2026";
const results = [];
const check = (name, ok, extra = "") => { results.push({ name, ok: Boolean(ok) }); console.log(ok ? "PASS" : "FAIL", name, extra); };
const browser = await chromium.launch({ executablePath: process.env.CHROME ?? "/usr/bin/google-chrome", args: ["--no-sandbox"] });

async function session(email, viewport = { width: 1280, height: 800 }) {
  const ctx = await browser.newContext({ viewport });
  const page = await ctx.newPage();
  const errors = [];
  page.on("response", (r) => { if (r.status() >= 400) console.log("HTTP", r.status(), r.url()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.goto(URL);
  await page.getByLabel(/^(Email|البريد الإلكتروني)$/).fill(email);
  await page.getByLabel(/^(Password|كلمة المرور)$/).fill(PASS);
  await page.getByRole("button", { name: /^(Sign in|تسجيل الدخول)$/ }).last().click();
  await page.locator(".side").waitFor();
  await page.waitForTimeout(600);
  return { ctx, page, errors };
}
async function startChat(page) {
  if (await page.getByRole("button", { name: "Start a chat" }).count()) await page.getByRole("button", { name: "Start a chat" }).click();
  else await page.locator(".side").getByRole("button", { name: /New chat|محادثة جديدة/ }).click();
  await page.getByLabel("Message").waitFor();
  await page.locator(".welcome").waitFor();
}
async function pickPrompt(page, name) {
  const before = await page.locator(".bubble--assistant").count();
  await page.locator(".prompts").getByRole("button", { name, exact: true }).click();
  await page.locator(".bubble--assistant").nth(before).waitFor({ timeout: 60000 });
  await page.getByRole("button", { name: /^(Send|إرسال)$/ }).waitFor({ timeout: 60000 });
  await page.waitForTimeout(500);
}
async function shot(page, name) {
  await page.locator(".messages").evaluate((el) => { el.scrollTop = 0; });
  await page.waitForTimeout(200);
  await page.screenshot({ path: `${out}/${name}.png` });
}

const ROLES = [
  ["customer", "ana.customer@example.test", "Where is my order?", ".card", "Customer"],
  ["sales", "sales@nexusretail.test", "Tell me about customer Ana Mostafa", ".card", "Sales"],
  ["finance", "finance@nexusretail.test", "Revenue summary", ".card--metrics", "Finance"],
  ["support", "support@nexusretail.test", "Which tickets are open?", ".card", "Support"],
  ["logistics", "logistics@nexusretail.test", "Which shipments are delayed?", ".card--table", "Logistics"],
  ["admin", "admin@nexusretail.test", "Tell me about customer Ana Mostafa", ".card--profile", "Admin"],
];
for (const [role, email, prompt, cardSel, label] of ROLES) {
  const { ctx, page, errors } = await session(email);
  await startChat(page);
  check(`${role}: role welcome`, await page.locator(".welcome__kicker", { hasText: label }).isVisible());
  check(`${role}: suggested prompts`, (await page.locator(".prompt").count()) >= 3);
  await page.screenshot({ path: `${out}/r-${role}-1-welcome.png` });
  await pickPrompt(page, prompt);
  const cards = await page.locator(`.bubble--assistant ${cardSel}`).count();
  check(`${role}: structured card rendered for "${prompt}"`, cards > 0, `cards=${cards}`);
  check(`${role}: no raw JSON in chat`, !(await page.locator(".messages").innerText()).includes('{"'));
  await shot(page, `r-${role}-2-answer`);
  // conversation search + in-chat find
  await page.getByRole("button", { name: "Find in this chat" }).click();
  await page.getByLabel("Find in chat").fill(prompt.split(" ")[0]);
  check(`${role}: in-chat find counts matches`, (await page.getByRole("status").filter({ hasText: /match/ }).count()) > 0);
  await page.keyboard.press("Escape");
  check(`${role}: no console errors`, errors.length === 0, errors.join(" | ").slice(0, 200));
  await ctx.close();
}

// customer: order card details, files panel, sidebar search, arabic/RTL, mobile
{
  const { ctx, page } = await session("ana.customer@example.test");
  await startChat(page);
  await pickPrompt(page, "What is the status of my orders?");
  check("customer: orders table", (await page.locator(".bubble--assistant table.grid").count()) > 0);
  const row = page.locator(".bubble--assistant table.grid tbody td").first();
  const num = (await row.innerText()).trim();
  await page.getByLabel("Message").fill(`Where is my order ${num}?`);
  await page.getByRole("button", { name: "Send" }).click();
  await page.locator(".card--order").waitFor({ timeout: 60000 });
  check("customer: order card with timeline", (await page.locator(".card--order .track li").count()) === 4 || (await page.locator(".track--cancelled").count()) === 1);
  await shot(page, "r-customer-3-order-card");
  await page.getByRole("button", { name: "Show private files" }).click();
  check("customer: file panel opens", await page.locator(".filepanel").isVisible());
  fs.writeFileSync("/tmp/nx-up2.txt", "Receipt: blender BX-9, 59 USD.");
  await page.locator(".filepanel input[type=file]").setInputFiles("/tmp/nx-up2.txt");
  await page.locator(".filepanel li", { hasText: "nx-up2.txt" }).waitFor({ timeout: 15000 });
  check("customer: uploaded file listed in panel", true);
  await shot(page, "r-customer-4-files");
  await page.getByLabel("Remove nx-up2.txt").click();
  await page.waitForTimeout(500);
  check("customer: file removed", (await page.locator(".filepanel li").count()) === 0);
  for (let i = 0; i < 3; i++) { await startChat(page); }
  await page.locator(".side__search").fill("zzz-nothing");
  check("customer: sidebar search no match", await page.getByText("No chats match.").isVisible());
  await page.locator(".side__search").fill("");
  // Arabic / RTL
  await page.getByRole("button", { name: "Switch language to Arabic" }).click();
  check("rtl: html dir", (await page.evaluate(() => document.documentElement.dir)) === "rtl");
  check("rtl: arabic welcome prompts", (await page.locator(".prompt").first().innerText()).match(/[\u0600-\u06FF]/) !== null);
  await page.screenshot({ path: `${out}/r-rtl-1-welcome.png` });
  await page.locator(".prompts").getByRole("button", { name: "أين طلبي؟" }).click();
  await page.locator(".bubble--assistant").first().waitFor({ timeout: 60000 });
  await page.getByRole("button", { name: "إرسال" }).waitFor({ timeout: 60000 });
  await page.waitForTimeout(400);
  await shot(page, "r-rtl-2-answer");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  check("rtl: no horizontal overflow", !overflow);
  await ctx.close();
}
{
  const { ctx, page } = await session("finance@nexusretail.test", { width: 390, height: 780 });
  await page.getByRole("button", { name: /Start a chat|New chat/ }).first().click().catch(() => undefined);
  if (!(await page.getByLabel("Message").count())) { await page.getByLabel("Open menu").click(); await page.locator(".side").getByRole("button", { name: "+ New chat" }).click(); }
  await page.getByLabel("Message").waitFor();
  await page.screenshot({ path: `${out}/r-mobile-1-welcome.png` });
  await pickPrompt(page, "Revenue summary");
  await shot(page, "r-mobile-2-answer");
  check("mobile: no horizontal overflow", !(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)));
  await ctx.close();
}
await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} role checks passed`);
process.exit(failed.length ? 1 : 0);
