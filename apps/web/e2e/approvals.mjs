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

// 1. customer: over the limit -> card -> confirm -> result message
{
  const { ctx, page, errors } = await session("ana.customer@example.test");
  await send(page, "Buy 1 USB-C Fast Charger 65W");
  const card = page.locator(".card--approval");
  await card.waitFor({ timeout: 60000 });
  const text = await card.innerText();
  check("card shows summary, amount and limit", /699\.00 EGP/.test(text) && /500\.00 EGP/.test(text) && /USB-C/.test(text), text.replace(/\n/g, " | "));
  check("card shows a countdown", /expires in (29|30):\d\d|expires in 2\d:\d\d/i.test(text));
  check("customer sees Confirm and Decline", (await card.getByRole("button", { name: "Confirm" }).count()) === 1 && (await card.getByRole("button", { name: "Decline" }).count()) === 1);
  await page.screenshot({ path: `${out}/10-customer-card.png` });
  await card.getByRole("button", { name: "Confirm" }).click();
  await page.getByText(/^Approved\./).first().waitFor({ timeout: 30000 });
  check("result message appears in the chat", true, (await page.locator(".bubble--assistant").last().innerText()).slice(0, 160).replace(/\n/g, " "));
  check("card moved to approved", (await page.locator(".card--approval").first().getAttribute("data-phase")) === "approved");
  await page.screenshot({ path: `${out}/11-customer-result.png` });
  check("no page errors (confirm)", errors.length === 0, errors.join(";").slice(0, 200));
  await ctx.close();
}
// 2. decline
{
  const { ctx, page } = await session("ana.customer@example.test");
  await send(page, "Buy 1 Mechanical Keyboard");
  const card = page.locator(".card--approval");
  await card.waitFor({ timeout: 60000 });
  await card.getByRole("button", { name: "Decline" }).click();
  await page.getByText(/^Declined\. Nothing was done/).first().waitFor({ timeout: 30000 });
  check("decline path shows declined state and message", (await page.locator(".card--approval").first().innerText()).includes("Declined. Nothing was done."));
  await page.screenshot({ path: `${out}/12-customer-declined.png` });
  await ctx.close();
}
// 3. under the limit runs by itself
{
  const { ctx, page } = await session("ana.customer@example.test");
  await send(page, "Buy 1 Wireless Mouse");
  await page.locator(".bubble--assistant").last().waitFor({ timeout: 60000 });
  await page.getByRole("button", { name: "Send" }).waitFor({ timeout: 60000 });
  await page.waitForTimeout(500);
  check("under 500 EGP: no approval card", (await page.locator(".card--approval").count()) === 0);
  check("under 500 EGP: order placed", /order|placed|NX-/i.test(await page.locator(".bubble--assistant").last().innerText()), (await page.locator(".bubble--assistant").last().innerText()).slice(0, 140).replace(/\n/g, " "));
  await page.screenshot({ path: `${out}/13-customer-auto.png` });
  await ctx.close();
}
// 4. mobile Arabic RTL card
{
  const { ctx, page } = await session("ana.customer@example.test", { width: 375, height: 740 }, "ar");
  await send(page, "Buy 1 Mechanical Keyboard", "ar");
  await page.locator(".card--approval").waitFor({ timeout: 60000 });
  check("rtl set", (await page.evaluate(() => document.documentElement.dir)) === "rtl");
  check("no horizontal overflow on mobile", !(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1)));
  await page.waitForTimeout(2000);
  await page.locator(".card--approval").last().scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${out}/14-customer-mobile-ar.png` });
  await ctx.close();
}
// 5. admin edits the policy: raise the limit to 1000 EGP. The edit is gated, so it waits for approval first.
{
  const { ctx, page, errors } = await session("admin@nexusretail.test");
  await nav(page, "Admin");
  await page.getByRole("tab", { name: "Policy" }).click();
  await page.getByLabel("Threshold 1", { exact: true }).waitFor();
  const i = await rowOf(page, "place_order", "EGP");
  check("policy editor lists place_order EGP rule with real fields", i > 0 && (await page.getByLabel(`Threshold ${i}`, { exact: true }).inputValue()) === "500" && (await page.getByLabel(`Mode ${i}`, { exact: true }).inputValue()) === "confirm");
  await page.screenshot({ path: `${out}/30-admin-policy.png` });
  await page.getByLabel(`Threshold ${i}`, { exact: true }).fill("1000");
  await page.getByRole("button", { name: "Save policy" }).click();
  await page.locator(".notice--pending").waitFor();
  check("policy PUT shows a pending-approval notice, not success", !(await page.getByText(/Policy saved/).count()));
  await page.screenshot({ path: `${out}/31-admin-policy-pending.png` });
  await nav(page, "Approvals");
  await page.waitForTimeout(1500);
  await page.getByRole("button", { name: /^Confirm .*olicy/ }).click();
  await page.getByRole("button", { name: /^Confirm .*olicy/ }).waitFor({ state: "detached", timeout: 15000 }); // other pending items (from roles.mjs) may remain
  await page.screenshot({ path: `${out}/32-admin-policy-approved.png` });
  await nav(page, "Admin");
  await page.getByRole("tab", { name: "Policy" }).click();
  await page.getByLabel("Threshold 1", { exact: true }).waitFor();
  const j = await rowOf(page, "place_order", "EGP");
  check("changed threshold persisted", (await page.getByLabel(`Threshold ${j}`, { exact: true }).inputValue()) === "1000");
  check("no page errors (admin)", errors.length === 0, errors.join(";").slice(0, 200));
  await ctx.close();
}
// 6. the new threshold takes effect: 699 EGP now runs by itself, 1899 EGP still asks
{
  const { ctx, page } = await session("ana.customer@example.test");
  await send(page, "Buy 1 USB-C Fast Charger 65W");
  await page.getByRole("button", { name: "Send" }).waitFor({ timeout: 60000 });
  await page.waitForTimeout(800);
  check("699 EGP no longer needs approval at a 1000 EGP limit", (await page.locator(".card--approval").count()) === 0);
  await page.screenshot({ path: `${out}/33-threshold-effect-auto.png` });
  await send(page, "Buy 1 Mechanical Keyboard");
  await page.locator(".card--approval").waitFor({ timeout: 60000 });
  check("1899 EGP still asks", /1,899\.00 EGP/.test(await page.locator(".card--approval").innerText()));
  await ctx.close();
}
// 7. admin switches place_order to staff approval (approvers: sales)
{
  const { ctx, page } = await session("admin@nexusretail.test");
  await nav(page, "Admin");
  await page.getByRole("tab", { name: "Policy" }).click();
  await page.getByLabel("Threshold 1", { exact: true }).waitFor();
  const i = await rowOf(page, "place_order", "EGP");
  await page.getByLabel(`Threshold ${i}`, { exact: true }).fill("500");
  await page.getByLabel(`Mode ${i}`, { exact: true }).selectOption("staff_approval");
  await page.getByRole("button", { name: "Save policy" }).click();
  await page.getByRole("alert").waitFor();
  check("client validation: staff mode needs approver roles", /needs at least one approver/.test(await page.getByRole("alert").innerText()));
  await page.screenshot({ path: `${out}/34-admin-policy-invalid.png` });
  await page.getByLabel(`Approvers ${i}`, { exact: true }).fill("sales");
  await page.getByRole("button", { name: "Save policy" }).click();
  await page.locator(".notice--pending").waitFor();
  await nav(page, "Approvals");
  await page.getByRole("button", { name: /^Confirm .*olicy/ }).click();
  await page.getByRole("button", { name: /^Confirm .*olicy/ }).waitFor({ state: "detached", timeout: 15000 });
  await ctx.close();
}
// 8. staff_approval: the customer waits, cannot approve; sales approves; the result reaches the chat
{
  const cust = await session("ana.customer@example.test");
  await send(cust.page, "Buy 1 SoundPod Wireless Earbuds");
  const card = cust.page.locator(".card--approval");
  await card.waitFor({ timeout: 60000 });
  await cust.page.waitForTimeout(1200);
  check("requester sees a waiting-for-staff state", /Waiting for a staff member/.test(await card.innerText()), (await card.innerText()).replace(/\n/g, " | "));
  check("requester has no Confirm/Approve buttons", (await card.getByRole("button").count()) === 0);
  await cust.page.screenshot({ path: `${out}/40-customer-waiting-staff.png` });
  const approvalId = await cust.page.evaluate(async (api) => {
    const token = localStorage.getItem("nexus_access_token");
    const list = await (await fetch(`${api}/api/v1/approvals`, { headers: { Authorization: `Bearer ${token}` } })).json();
    const item = list.items.find((a) => a.status === "pending");
    const res = await fetch(`${api}/api/v1/approvals/${item.id}/approve`, { method: "POST", headers: { Authorization: `Bearer ${token}` } });
    return `${item.id}|${res.status}|${item.can_act}`;
  }, API);
  check("API refuses the requester approving their own staff_approval request", approvalId.split("|")[1] === "403" && approvalId.split("|")[2] === "false", approvalId);

  const staff = await session("sales@nexusretail.test");
  await nav(staff.page, "Approvals");
  await staff.page.getByText(/SoundPod/).first().waitFor({ timeout: 15000 });
  await staff.page.screenshot({ path: `${out}/41-staff-panel.png` });
  check("staff panel shows the request with Approve", (await staff.page.getByRole("button", { name: /^Approve .*SoundPod/ }).count()) === 1);
  await staff.page.getByRole("button", { name: /^Approve .*SoundPod/ }).click();
  await staff.page.getByRole("button", { name: /^Approve .*SoundPod/ }).waitFor({ state: "detached", timeout: 15000 });
  await staff.page.screenshot({ path: `${out}/42-staff-approved.png` });
  await staff.ctx.close();

  await cust.page.getByText(/^Approved\./).first().waitFor({ timeout: 30000 });
  check("customer chat updates with the result after staff approves", true, (await cust.page.locator(".bubble--assistant").last().innerText()).slice(0, 140).replace(/\n/g, " "));
  await cust.page.screenshot({ path: `${out}/43-customer-after-staff.png` });
  await cust.ctx.close();
}
await browser.close();
process.exit(results.every(Boolean) ? 0 : 1);
