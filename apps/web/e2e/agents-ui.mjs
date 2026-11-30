// Agent trace panel against a tiny mock API (the collab backend may not be merged yet). Real Vite dev server + real streaming fetch.
// Usage: API port 8000 must be free, Vite on 5173: node e2e/agents-ui.mjs <outdir>
import { chromium } from "playwright-core";
import http from "node:http";
import fs from "node:fs";

const out = process.argv[2] ?? "/tmp/shots-agents";
fs.mkdirSync(out, { recursive: true });
const URL = process.env.WEB_URL ?? "http://localhost:5173";
const results = [];
const check = (name, ok, extra = "") => { results.push(Boolean(ok)); console.log(ok ? "PASS" : "FAIL", name, extra); };

const t0 = Date.parse("2026-12-01T10:00:00Z");
const h = (sequence, round, from_role, to_role, kind, summary, s, extra = {}) => ({ sequence, round, from_role, to_role, kind, summary, payload: {}, model: null, created_at: new Date(t0 + s * 1000).toISOString(), ...extra });
const HANDOFFS = [
  h(1, 1, "analyst", "tool_user", "tool_request", "Look up order ORD-1001", 0, { payload: { tool: "my_orders" } }),
  h(2, 1, "tool_user", "responder", "tool_result", "Order found, shipped", 0.6, { payload: { tool: "my_orders" } }),
  h(3, 1, "responder", "reviewer", "draft", "Draft answer", 3.1),
  h(4, 1, "reviewer", "responder", "revision_request", "Add the delivery date", 4.9),
  h(5, 2, "responder", "reviewer", "draft", "Revised draft", 7.2),
  h(6, 2, "reviewer", "guard", "approval", "Approved", 8.0),
  h(7, 2, "guard", "user", "final", "Final answer", 8.1),
];
const GATE = [
  h(1, 1, "analyst", "tool_user", "tool_request", "Refund order ORD-1001", 0, { payload: { tool: "refund_order" } }),
  h(2, 1, "tool_user", "responder", "tool_result", "Refund needs approval", 0.5, { payload: { policy: "approval_required", approval_id: "ap-1", tool: "refund_order" } }),
  h(3, 1, "responder", "reviewer", "draft", "Draft answer", 2.0),
  h(4, 1, "reviewer", "guard", "approval", "Approved", 2.4),
  h(5, 1, "guard", "user", "final", "Final answer", 2.5),
];
const roles = [["analyst", "llama-3.3-70b:free"], ["retriever", null], ["tool_user", "qwen3-32b:free"], ["responder", "llama-3.3-70b:free"], ["reviewer", "gemma-3-27b:free"]].map(([role, model]) => ({ role, model }));
const traces = {
  "run-a": { run_id: "run-a", status: "completed", engine: "collab", roles, handoffs: HANDOFFS, summary: { handoff_count: 7, rounds: 2, approved: true, sent_back: 1, approval_required: false } },
  "run-g": { run_id: "run-g", status: "completed", engine: "collab", roles, handoffs: GATE, summary: { handoff_count: 5, rounds: 1, approved: true, sent_back: 0, approval_required: true } },
};
const account = { user_id: "u1", email: "ana@example.test", full_name: "Ana Customer", role: "customer", workspace: "customer", organization_id: "o1" };
const conv = { id: "c1", title: "Order help", workspace: "customer", created_at: "", updated_at: "" };
const approvalResult = { tool: "refund_order", ok: true, data: { status: "approval_required", approval_id: "ap-1", summary: "Refund 120.00 EGP", amount: 120, currency: "EGP", mode: "confirm", expires_at: new Date(Date.now() + 600000).toISOString() } };
const messages = [
  { id: "m1", role: "user", content: "Where is my order?", created_at: "" },
  { id: "m2", role: "assistant", content: "Order ORD-1001 shipped and arrives on 3 December.", created_at: "", run_id: "run-a", meta: {} },
  { id: "m3", role: "user", content: "Refund it please", created_at: "" },
  { id: "m4", role: "assistant", content: "I asked for your approval first.", created_at: "", run_id: "run-g", meta: { tool_results: [approvalResult] } },
];
const sse = (res, type, data) => res.write(`event: ${type}\ndata: ${JSON.stringify(data)}\n\n`);
const server = http.createServer((req, res) => {
  res.setHeader("Access-Control-Allow-Origin", "*"); res.setHeader("Access-Control-Allow-Headers", "*"); res.setHeader("Access-Control-Allow-Methods", "*");
  if (req.method === "OPTIONS") { res.writeHead(204); return res.end(); }
  const send = (body, code = 200) => { res.writeHead(code, { "Content-Type": "application/json" }); res.end(JSON.stringify(body)); };
  const p = req.url.split("?")[0];
  if (p === "/api/v1/account") return send(account);
  if (p === "/api/v1/conversations") return send({ items: [conv] });
  if (p === "/api/v1/conversations/c1") return send({ ...conv, messages });
  if (p === "/api/v1/knowledge/documents") return send({ items: [] });
  if (p === "/api/v1/approvals") return send({ items: [] });
  if (p.endsWith("/trace")) { const t = traces[p.split("/")[4]]; return t ? send(t) : send({ detail: "Not found" }, 404); }
  if (p === "/api/v1/conversations/c1/runs") return send({ id: "run-live", conversation_id: "c1", status: "queued", events_url: "/api/v1/runs/run-live/events" }, 201);
  if (p === "/api/v1/runs/run-live/events") {
    res.writeHead(200, { "Content-Type": "text/event-stream" });
    let i = 0;
    const tick = setInterval(() => {
      if (i < 4) sse(res, "handoff", HANDOFFS[i++]);
      else { sse(res, "message_delta", { delta: "Working on it." }); clearInterval(tick); setTimeout(() => res.end(), 3500); }
    }, 700);
    return;
  }
  send({ detail: "Not found" }, 404);
});
await new Promise((r) => server.listen(8000, r));

const browser = await chromium.launch({ executablePath: process.env.CHROME ?? "/usr/bin/google-chrome", args: ["--no-sandbox"] });
async function open(viewport, lang) {
  const ctx = await browser.newContext({ viewport });
  await ctx.addInitScript(([l]) => { localStorage.setItem("nexus_lang", l); localStorage.setItem("nexus_access_token", "t"); }, [lang]);
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.goto(URL);
  await page.locator(".messages").waitFor();
  await page.locator(".trace").first().waitFor();
  return { ctx, page, errors };
}

for (const [name, viewport, lang] of [["desktop-en", { width: 1280, height: 860 }, "en"], ["mobile-en", { width: 390, height: 800 }, "en"], ["desktop-ar", { width: 1280, height: 860 }, "ar"], ["mobile-ar", { width: 390, height: 800 }, "ar"]]) {
  const { ctx, page, errors } = await open(viewport, lang);
  const traces = page.locator(".trace");
  check(`${name}: two collapsed traces with summaries`, (await traces.count()) === 2 && (await traces.first().getAttribute("open")) === null);
  await page.screenshot({ path: `${out}/${name}-collapsed.png` });
  await traces.first().locator("summary").click();
  await page.waitForTimeout(400);
  check(`${name}: rows rendered`, (await traces.first().locator(".trace__row").count()) === 7);
  check(`${name}: send-back highlighted`, (await traces.first().locator(".trace__row--back").count()) === 1);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
  check(`${name}: no horizontal page overflow`, !overflow);
  await traces.first().scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${out}/${name}-open.png` });
  await traces.nth(1).locator("summary").click();
  await traces.nth(1).getByRole("button").first().click();
  await page.waitForTimeout(500);
  check(`${name}: approval link pulses the card`, await page.locator(".card--approval.trace-pulse").count() === 1);
  await page.screenshot({ path: `${out}/${name}-approval.png` });
  check(`${name}: no console errors`, errors.length === 0, errors.join(" | "));
  await ctx.close();
}

// live: handoffs animate in while the run streams
{
  const { ctx, page, errors } = await open({ width: 1280, height: 860 }, "en");
  await page.getByLabel("Message").fill("track my order");
  await page.getByRole("button", { name: "Send" }).click();
  await page.locator(".trace--live").waitFor();
  await page.waitForTimeout(1200);
  const early = await page.locator(".trace--live .trace__line").textContent();
  await page.locator(".trace--live summary").click();
  await page.waitForTimeout(2200);
  const later = await page.locator(".trace--live .trace__line").textContent();
  check("live: summary grows as handoffs stream", early !== later && /4 handoffs/.test(later), `${early} -> ${later}`);
  check("live: current handoff ticker", (await page.locator(".trace__now").textContent()).includes("→"));
  await page.screenshot({ path: `${out}/desktop-en-live.png` });
  check("live: no console errors", errors.length === 0, errors.join(" | "));
  await ctx.close();
}
await browser.close();
server.close();
const failed = results.filter((r) => !r).length;
console.log(failed ? `${failed} FAILED` : "ALL PASS");
process.exit(failed ? 1 : 0);
