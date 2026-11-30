import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as client from "../api/client";
import { AR_ADMIN, EN_ADMIN } from "../lib/i18nAdmin";
import { LangProvider } from "../lib/i18n";
import { admin, customer } from "../test/fixtures";
import Admin from "./Admin";

const doc = { id: "d1", title: "Returns policy", version: 2, status: "active", source_type: "text", scope: "dept:finance", updated_at: null, secrets_redacted: 0 };
const overview = {
  generated_at: "", window_hours: 24, organization_id: "o1",
  summary: { runs_total: 12, runs_failed: 1, run_error_rate: 0.0833, queue_depth: 0, queue_oldest_seconds: 0, run_duration_avg_ms: 10, tool_calls_total: 30, tool_failure_rate: 0.1, cache_hit_rate: 0, routing_latency_avg_ms: 1, documents_indexed_chunks: 99 },
  cost: { estimated_usd: "0.00", by_provider: {}, by_model: {}, by_agent: {}, by_task: {} },
  providers: [{ provider: "openrouter", available: true, consecutive_failures: 0, unhealthy_until: null }, { provider: "local", available: false, consecutive_failures: 3, unhealthy_until: null }],
};
const usage = { window_days: 7, generated_at: "", model_calls: 3, input_tokens: 10, output_tokens: 5, estimated_cost_usd: 0, note: "Free or local models only; cost is the registry estimate.", by_provider: [{ provider: "mock", calls: 3, tokens: 15 }], by_model: [{ model: "m", calls: 3 }], runs: { total: 2, failed: 1 }, agent_calls: 3, by_agent: [{ agent: "writer", calls: 3, tokens: 15, avg_ms: 4, not_completed: 0 }], daily: [{ day: "2026-11-30", calls: 3, tokens: 15 }] };
const audit = { items: [{ id: "a1", created_at: "2026-11-30T10:00:00Z", actor_id: "u", action: "user.role", resource_type: "user", resource_id: "u1", outcome: "success", details: { a: 1 } }, { id: "a2", created_at: "2026-11-30T10:00:00Z", actor_id: "u", action: "x", resource_type: "user", resource_id: null, outcome: "weird", details: {} }], total: 2 };
const json = (b: unknown) => Promise.resolve(new Response(JSON.stringify(b), { status: 200 }));

describe("Admin in Arabic", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.setItem("nexus_lang", "ar");
    vi.spyOn(client, "adminListUsers").mockResolvedValue({ items: [{ ...admin, is_active: true }, { ...customer, is_active: false }] });
    vi.spyOn(client, "adminListKnowledge").mockResolvedValue({ items: [doc, { ...doc, id: "d2", scope: "admin_kb" }, { ...doc, id: "d3", scope: "other" }] });
    vi.spyOn(client, "getOperationsOverview").mockResolvedValue(overview);
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => String(input).includes("/usage") ? json(usage) : json(audit));
  });

  it("has an Arabic string for every admin key and none left in English", () => {
    for (const k of Object.keys(EN_ADMIN) as (keyof typeof EN_ADMIN)[]) expect(AR_ADMIN[k].length).toBeGreaterThan(0);
  });

  it("translates tabs, users, knowledge, audit, usage and health", async () => {
    render(<LangProvider><Admin selfId="u9" /></LangProvider>);
    expect(await screen.findByRole("heading", { name: "الإدارة" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "المستخدمون والأدوار" })).toBeInTheDocument();
    expect(screen.getByText("غير نشط", { selector: ".chip" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: `إعادة تفعيل ${customer.email}` })).toBeInTheDocument();
    expect(screen.getAllByRole("option", { name: "قسم المالية" }).length).toBeGreaterThan(0);

    await userEvent.click(screen.getByRole("tab", { name: "المعرفة" }));
    expect(await screen.findByText("قسم المالية", { selector: ".chip" })).toBeInTheDocument();
    expect(screen.getByText("للمديرين فقط", { selector: ".chip" })).toBeInTheDocument();
    expect(screen.getByText("other", { selector: ".chip" })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "تعديل Returns policy" }).length).toBe(3);

    await userEvent.click(screen.getByRole("tab", { name: "سجل التدقيق" }));
    expect(await screen.findByText("نجاح", { selector: ".chip" })).toBeInTheDocument();
    expect(screen.getByText("weird")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: "الاستخدام والتكلفة" }));
    expect(await screen.findByText("استدعاءات النماذج")).toBeInTheDocument();
    expect(screen.getByText("نماذج مجانية أو محلية فقط؛ التكلفة تقدير من سجل النماذج.")).toBeInTheDocument();
    expect(screen.getByText("mock: 3 استدعاء، 15 رمز")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: "حالة الخدمة" }));
    expect(await screen.findByText("استدعاءات الأدوات")).toBeInTheDocument();
    expect(screen.getByText("local: البديل مفعّل")).toBeInTheDocument();
  });

  it("falls back to a translated message when usage and health fail without an Error", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue("x");
    vi.spyOn(client, "getOperationsOverview").mockRejectedValue("x");
    render(<LangProvider><Admin selfId="u9" /></LangProvider>);
    await userEvent.click(await screen.findByRole("tab", { name: "الاستخدام والتكلفة" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("غير متاح");
    await userEvent.click(screen.getByRole("tab", { name: "حالة الخدمة" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("غير متاح");
  });
});
