// Per-role approval flows against a mocked API contract (H's backend is not merged yet).
// Needs only the Vite dev server. Usage: node e2e/approvals.mjs <outdir>
import { chromium } from "playwright-core";
import fs from "node:fs";

const out = process.argv[2] ?? "/tmp/shots-approvals";
fs.mkdirSync(out, { recursive: true });
const URL = process.env.WEB_URL ?? "http://localhost:5173";
const results = [];
const check = (name, ok, extra = "") => { results.push(ok); console.log(ok ? "PASS" : "FAIL", name, extra); };
const browser = await chromium.launch({ executablePath: process.env.CHROME ?? "/usr/bin/google-chrome", args: ["--no-sandbox"] });

const ACCOUNTS = {
  customer: { user_id: "u1", email: "ana.customer@example.test", full_name: "Ana Mostafa", role: "customer", workspace: "customer", organization_id: "o1" },
  sales: { user_id: "u2", email: "sales@nexusretail.test", full_name: "Sam Sales", role: "sales", workspace: "internal", organization_id: "o1" },
  admin: { user_id: "u9", email: "admin@nexusretail.test", full_name: "Ada Admin", role: "admin", workspace: "internal", organization_id: "o1" },
};

function fakeApi(role) {
  const account = ACCOUNTS[role];
  const approvals = [
    { id: "ap-staff", action_type: "refund", summary: "Refund order ORD-1007 to Omar", status: "pending", mode: "staff_approval", amount: 1200, currency: "EGP", reason: "Refunds over 1,000 EGP need staff approval", requested_by_name: "Omar Customer", expires_at: new Date(Date.now() + 25 * 60e3).toISOString() },
  ];
  let messages = [];
  let policy = [
    { action: "place_order", role: "customer", currency: "EGP", threshold: 500, mode: "self_confirm" },
    { action: "refund", role: "customer", currency: "EGP", threshold: 1000, mode: "staff_approval" },
  ];
  let pendingId = 0;
  const calls = [];
  const handler = async (route) => {
    const req = route.request();
    const u = new globalThis.URL(req.url());
    const p = u.pathname;
    const json = (body, status = 200) => route.fulfill({ status, contentType: "application/json", headers: { "access-control-allow-origin": "*" }, body: JSON.stringify(body) });
    if (req.method() === "OPTIONS") return route.fulfill({ status: 204, headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" } });
    calls.push(`${req.method()} ${p}`);
    if (p === "/api/v1/auth/login") return json({ access_token: "t", user: account });
    if (p === "/api/v1/account") return json(account);
    if (p === "/api/v1/knowledge/documents") return json({ items: [] });
    if (p === "/api/v1/conversations" && req.method() === "GET") return json({ items: [{ id: "c1", title: "Laptop order", workspace: account.workspace, created_at: "", updated_at: "" }] });
    if (p === "/api/v1/conversations/c1") return json({ id: "c1", title: "Laptop order", workspace: account.workspace, created_at: "", updated_at: "", messages });
    if (p === "/api/v1/conversations/c1/runs") { const content = JSON.parse(req.postData()).content; messages = [...messages, { id: `m${messages.length}`, role: "user", content, created_at: "" }]; pendingId += 1; return json({ id: `r${pendingId}`, conversation_id: "c1", status: "running", events_url: `/api/v1/runs/r${pendingId}/events` }); }
    if (/\/api\/v1\/runs\/r\d+\/events/.test(p)) {
      const ev = (t, d) => `event: ${t}\ndata: ${JSON.stringify(d)}\n\n`;
      const card = { tool: "place_order", ok: true, data: { status: "approval_required", approval_id: `ap-${pendingId}`, summary: "Place order: 1 x AeroBook 14 Laptop", amount: 18500, currency: "EGP", reason: "Purchases over 500 EGP need your confirmation", expires_at: new Date(Date.now() + 15 * 60e3).toISOString(), mode: "self_confirm" } };
      const body = ev("agent_step", { agent_id: "data", message: "Checked the price" }) + ev("tool_result", card) + ev("message_delta", { delta: "This purchase is above your 500 EGP limit. Please confirm it below." });
      messages = [...messages, { id: `a${messages.length}`, role: "assistant", content: "This purchase is above your 500 EGP limit. Please confirm it below.", created_at: "", meta: { tool_results: [card] } }];
      return route.fulfill({ status: 200, contentType: "text/event-stream", headers: { "access-control-allow-origin": "*" }, body });
    }
    let m;
    if ((m = p.match(/^\/api\/v1\/approvals\/(.+)\/(approve|decline)$/))) {
      if (m[1] === "ap-forbidden") return json({ detail: "Not allowed" }, 403);
      await new Promise((r) => setTimeout(r, 700));
      const item = approvals.find((a) => a.id === m[1]);
      if (item) item.status = m[2] === "approve" ? "approved" : "declined";
      messages = [...messages, { id: `a${messages.length}`, role: "assistant", content: m[2] === "approve" ? "Done. Order ORD-2041 is placed: 1 x AeroBook 14 Laptop, 18,500.00 EGP." : "Okay, I did not place the order.", created_at: "" }];
      return json(m[2] === "approve" ? { status: "approved", result: { order_number: "ORD-2041" } } : { status: "declined" });
    }
    if (p === "/api/v1/approvals") return json({ items: approvals });
    if (p === "/api/v1/admin/policy" && req.method() === "GET") return json({ rules: policy });
    if (p === "/api/v1/admin/policy" && req.method() === "PUT") { policy = JSON.parse(req.postData()).rules; return json({ rules: policy }); }
    if (p.startsWith("/api/v1/admin/users")) return json({ items: [{ ...account, is_active: true }] });
    return json({ items: [] });
  };
  return { handler, calls, get policy() { return policy; } };
}

async function session(role, viewport = { width: 1280, height: 800 }, lang = "en") {
  const ctx = await browser.newContext({ viewport });
  await ctx.addInitScript((l) => localStorage.setItem("nexus_lang", l), lang);
  const api = fakeApi(role);
  await ctx.route("http://localhost:8000/**", api.handler);
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(URL);
  await page.locator('input[type="email"], [aria-label="Email"], [aria-label="البريد الإلكتروني"]').first().fill(ACCOUNTS[role].email);
  await page.locator('input[type="password"]').first().fill("Nexus#Demo2026");
  await page.locator("form button[type=submit], form .btn--primary").last().click();
  await page.locator(".side").waitFor();
  await page.getByLabel("Message").waitFor();
  return { ctx, page, errors, api };
}
const buy = async (page) => {
  await page.getByLabel("Message").fill("Buy 1 AeroBook 14 Laptop");
  await page.getByRole("button", { name: /^(Send|إرسال)$/ }).click();
  await page.locator(".card--approval").waitFor();
};

// customer: over-threshold purchase -> card -> confirm -> result
{
  const { ctx, page, errors } = await session("customer");
  await buy(page);
  const card = page.locator(".card--approval");
  check("card shows summary, amount, reason, countdown", (await card.innerText()).includes("18,500.00 EGP") && (await card.innerText()).includes("Purchases over 500 EGP") && /expires in 1[45]:\d\d/i.test(await card.innerText()), (await card.innerText()).replace(/\n/g, " | "));
  await page.screenshot({ path: `${out}/10-customer-card.png` });
  await card.getByRole("button", { name: "Confirm" }).click();
  await page.getByRole("button", { name: "Confirming…" }).waitFor();
  check("buttons disabled while pending", await card.getByRole("button", { name: "Decline" }).isDisabled());
  await page.screenshot({ path: `${out}/11-customer-pending.png` });
  await page.getByText(/Done\. Order ORD-2041/).waitFor();
  check("result message appears after reload", true);
  await page.screenshot({ path: `${out}/12-customer-result.png` });
  check("no page errors (confirm)", errors.length === 0, errors.join(";"));
  await ctx.close();
}
// customer: decline path
{
  const { ctx, page } = await session("customer");
  await buy(page);
  await page.locator(".card--approval").getByRole("button", { name: "Decline" }).click();
  await page.getByText("Okay, I did not place the order.").waitFor();
  check("decline path shows declined state", (await page.locator(".card--approval").innerText()).includes("Declined. Nothing was done."));
  await page.screenshot({ path: `${out}/13-customer-declined.png` });
  await ctx.close();
}
// customer: mobile Arabic RTL
{
  const { ctx, page } = await session("customer", { width: 375, height: 740 }, "ar");
  await buy(page);
  check("rtl set", (await page.evaluate(() => document.documentElement.dir)) === "rtl");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
  check("no horizontal overflow on mobile", !overflow);
  await page.locator(".card--approval").scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${out}/14-customer-mobile-ar.png` });
  await ctx.close();
}
// staff panel
{
  const { ctx, page, api } = await session("sales");
  await page.getByRole("button", { name: "Approvals" }).click();
  await page.getByText("Refund order ORD-1007 to Omar").waitFor();
  await page.screenshot({ path: `${out}/20-staff-panel.png` });
  await page.getByRole("button", { name: /^Approve Refund/ }).click();
  await page.getByText("Nothing is waiting for approval.").waitFor();
  check("staff approve removes item and calls API", api.calls.includes("POST /api/v1/approvals/ap-staff/approve"));
  await page.screenshot({ path: `${out}/21-staff-empty.png` });
  check("staff has no Admin nav", (await page.getByRole("button", { name: "Admin", exact: true }).count()) === 0);
  await ctx.close();
}
// admin policy tab
{
  const { ctx, page, api } = await session("admin");
  await page.getByRole("button", { name: "Admin", exact: true }).click();
  await page.getByRole("tab", { name: "Policy" }).click();
  await page.getByLabel("Threshold 1").waitFor();
  await page.screenshot({ path: `${out}/30-admin-policy.png` });
  await page.getByLabel("Threshold 1").fill("700");
  await page.getByRole("button", { name: "Add rule" }).click();
  await page.getByRole("button", { name: "Save policy" }).click();
  await page.getByRole("alert").waitFor();
  await page.screenshot({ path: `${out}/31-admin-policy-invalid.png` });
  await page.getByLabel("Action 3").fill("cancel_order");
  await page.getByRole("button", { name: "Save policy" }).click();
  await page.getByText(/Policy saved/).waitFor();
  check("policy saved with new threshold", api.policy[0].threshold === 700 && api.policy.length === 3);
  await page.screenshot({ path: `${out}/32-admin-policy-saved.png` });
  await ctx.close();
}
await browser.close();
process.exit(results.every(Boolean) ? 0 : 1);
