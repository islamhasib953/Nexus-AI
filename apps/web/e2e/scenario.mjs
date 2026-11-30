// Real-stack approval flows: real API (local identity, seeded DB, mock model) + Vite. Usage: node e2e/approvals.mjs <outdir>
// customer buys over/under the limit, confirm and decline, a staff_approval request the requester cannot approve,
// and an admin who edits the policy (itself an approval) so a changed threshold takes effect.
import { chromium } from "playwright-core";
import fs from "node:fs";

const out = process.argv[2] ?? "/tmp/shots-approvals";
fs.mkdirSync(out, { recursive: true });
const URL = process.env.WEB_URL ?? "http://localhost:5173";
const API = process.env.API_URL ?? "http://localhost:8000";
const PASS = "Nexus#Demo2026";
const results = [];
const check = (name, ok, extra = "") => { results.push(Boolean(ok)); console.log(ok ? "PASS" : "FAIL", name, extra); };
const browser = await chromium.launch({ executablePath: process.env.CHROME ?? "/usr/bin/google-chrome", args: ["--no-sandbox"] });

async function session(email, viewport = { width: 1280, height: 800 }, lang = "en") {
  const ctx = await browser.newContext({ viewport });
  await ctx.addInitScript((l) => localStorage.setItem("nexus_lang", l), lang);
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.goto(URL);
  await page.getByLabel(lang === "ar" ? "البريد الإلكتروني" : "Email").fill(email);
  await page.getByLabel(lang === "ar" ? "كلمة المرور" : "Password").fill(PASS);
  await page.getByRole("button", { name: lang === "ar" ? "تسجيل الدخول" : "Sign in" }).last().click();
  await page.locator(".side").waitFor();
  await page.waitForTimeout(600);
  return { ctx, page, errors };
}
const send = async (page, text, lang = "en") => {
  const menu = page.getByLabel(lang === "ar" ? "فتح القائمة" : "Open menu");
  if (await menu.isVisible().catch(() => false)) await menu.click();
  await page.getByRole("button", { name: lang === "ar" ? "+ محادثة جديدة" : "+ New chat" }).click();
  await page.getByLabel("Message").waitFor();
  await page.waitForTimeout(700);
  await page.getByLabel("Message").fill(text);
  await page.getByRole("button", { name: lang === "ar" ? "إرسال" : "Send" }).click();
};
const nav = (page, name) => page.getByRole("button", { name, exact: true }).click();
const rowOf = (page, action, currency) => page.evaluate(([a, c]) => {
  const rows = [...document.querySelectorAll(".policy__table tbody tr")];
  return rows.findIndex((r) => r.querySelector('input[aria-label^="Action"]').value === a && r.querySelector('select[aria-label^="Currency"]').value === c) + 1;
}, [action, currency]);

// Cross-feature scenario on the real stack (real API, seeded DB, mock model, Vite). Usage: node e2e/scenario.mjs <outdir>
// One story across old and new features: policy Q&A with the agent trace, a gated purchase, a quantity purchase,
// the customer desk, a staff-approval request approved by sales, an admin audit check and a cross-customer isolation check.
const login = async (email) => (await (await fetch(`${API}/api/v1/auth/login`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password: PASS }) })).json()).access_token;
const api = async (tok, path, init = {}) => { const r = await fetch(`${API}/api/v1${path}`, { ...init, headers: { Authorization: `Bearer ${tok}`, "Content-Type": "application/json" } }); return { status: r.status, body: await r.json().catch(() => null) }; };

// 1. customer asks a policy question: answer + trace panel with handoffs between roles
{
  const { ctx, page, errors } = await session("ana.customer@example.test");
  await send(page, "What is the return window for an opened laptop?");
  await page.locator(".bubble--assistant").last().waitFor({ timeout: 60000 });
  await page.locator(".trace").first().waitFor({ timeout: 60000 });
  await page.waitForTimeout(1500);
  const trace = page.locator(".trace").first();
  await trace.locator("summary").click();
  const rows = await trace.locator(".trace__row").count();
  const txt = await trace.innerText();
  check("answer is shown", (await page.locator(".bubble--assistant").last().innerText()).length > 20);
  check("trace shows several handoffs", rows >= 3, `rows=${rows}`);
  check("trace names the roles", /analyst/i.test(txt) && /responder/i.test(txt) && /reviewer/i.test(txt), txt.replace(/\n/g, " ").slice(0, 160));
  await page.screenshot({ path: `${out}/s1-policy-trace.png` });

  // 2. quantity purchase is parsed and gated at 3 x 1,299 EGP, then declined
  await send(page, "I want to buy NX-WT-001 quantity 3");
  const card = page.locator(".card--approval").last();
  await card.waitFor({ timeout: 60000 });
  const ct = await card.innerText();
  check("quantity 3 parsed: 3,897 EGP gated", /3,?897\.00 EGP/.test(ct), ct.replace(/\n/g, " | ").slice(0, 200));
  await page.screenshot({ path: `${out}/s2-quantity-card.png` });
  await card.getByRole("button", { name: "Decline" }).click();
  await page.waitForTimeout(1500);
  check("decline recorded", (await page.locator(".card--approval").last().getAttribute("data-phase")) === "declined");

  // 3. plain purchase over 500: confirm, order is placed, trace panel is attached to the run
  await send(page, "Buy 1 USB-C Fast Charger 65W");
  const c2 = page.locator(".card--approval").last();
  await c2.waitFor({ timeout: 60000 });
  await c2.getByRole("button", { name: "Confirm" }).click();
  await page.getByText(/^Approved\./).first().waitFor({ timeout: 30000 });
  check("order placed after confirm", /placed/i.test(await page.locator(".bubble--assistant").last().innerText()));
  await page.screenshot({ path: `${out}/s3-confirmed.png` });

  // 4. customer desk shows the order with a timeline
  await page.locator(".side__nav .nav").nth(1).click();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${out}/s4-customer-desk.png` });
  check("customer desk lists orders", (await page.locator("body").innerText()).includes("NX-"));
  check("no page errors (customer)", errors.length === 0, errors.join(" | ").slice(0, 200));
  await ctx.close();
}
// 5. higher-value purchase (1,499 EGP) under the default policy: requester confirms; staff-approval flows are in approvals.mjs
{
  const cust = await session("ana.customer@example.test");
  await send(cust.page, "Buy 1 SoundPod Wireless Earbuds");
  const card = cust.page.locator(".card--approval").last();
  await card.waitFor({ timeout: 60000 });
  await cust.page.waitForTimeout(1200);
  check("1,499 EGP asks the customer to confirm", /1,499\.00 EGP/.test(await card.innerText()) && (await card.getByRole("button", { name: "Confirm" }).count()) === 1);
  await card.getByRole("button", { name: "Confirm" }).click();
  await cust.page.getByText(/^Approved\./).first().waitFor({ timeout: 30000 });
  check("SoundPod order placed", /placed/i.test(await cust.page.locator(".bubble--assistant").last().innerText()));
  await cust.page.reload();
  await cust.page.waitForTimeout(1500);
  await cust.page.locator(".trace").first().waitFor({ timeout: 15000 }).then(() => check("trace survives a reload (run_id in history)", true), () => check("trace survives a reload (run_id in history)", false));
  check("no page errors (second purchase)", cust.errors.length === 0, cust.errors.join(" | ").slice(0, 200));
  await cust.ctx.close();
}
// 6. API checks across roles: audit trail, isolation, notifications
{
  const admin = await login("admin@nexusretail.test");
  const omar = await login("omar.customer@example.test");
  const audit = await api(admin, "/admin/audit?limit=200");
  const s = JSON.stringify(audit.body);
  check("audit lists order.placed and approval events", audit.status === 200 && /order\.placed/.test(s) && /approval\./.test(s));
  const conv = await api(omar, "/conversations");
  check("another customer does not see Ana's conversations", conv.status === 200 && !JSON.stringify(conv.body).includes("NX-WT-001 quantity 3"));
  const forbidden = await api(omar, "/admin/audit?limit=5");
  check("customer cannot read the audit log", forbidden.status === 403, String(forbidden.status));
  const notes = await api(admin, "/notifications");
  check("notifications endpoint works for admin", notes.status === 200 && typeof notes.body.unread === "number");
}
await browser.close();
const bad = results.filter((r) => !r).length;
console.log(`${results.length - bad}/${results.length} scenario checks passed`);
process.exit(bad ? 1 : 0);
