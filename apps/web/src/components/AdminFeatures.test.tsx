import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as client from "../api/client";
import { LangProvider } from "../lib/i18n";
import { admin, customer } from "../test/fixtures";
import Admin from "./Admin";
import AgentSettings from "./AgentSettings";
import NotificationsBell from "./NotificationsBell";

const settings = {
  agents: [
    { agent_role: "guard", label: "Security Guard", model_id: "", enabled: true, temperature: null, max_tokens: null },
    { agent_role: "writer", label: "Answer Writer", model_id: "", enabled: true, temperature: null, max_tokens: null },
  ],
  models: [{ id: "mock-chat", provider: "mock", test_only: true }, { id: "groq-gpt-oss-120b", provider: "groq", test_only: false }],
  notifications: { email_enabled: false, stub: true },
};
const wrap = (ui: React.ReactElement) => render(<LangProvider>{ui}</LangProvider>);

describe("AgentSettings", () => {
  beforeEach(() => { vi.restoreAllMocks(); localStorage.clear(); });

  it("loads, edits and saves, then shows the saved notice", async () => {
    vi.spyOn(client, "getAgentSettings").mockResolvedValue(settings);
    const put = vi.spyOn(client, "putAgentSettings").mockResolvedValue({ ...settings });
    wrap(<AgentSettings />);
    await userEvent.selectOptions(await screen.findByLabelText("Model: Answer Writer"), "groq-gpt-oss-120b");
    await userEvent.type(screen.getByLabelText("Temperature: Answer Writer"), "0.4");
    await userEvent.type(screen.getByLabelText("Max tokens: Answer Writer"), "300");
    expect(screen.getByLabelText("On: Security Guard")).toBeDisabled();
    await userEvent.click(screen.getByLabelText(/Record an email notice/));
    await userEvent.click(screen.getByRole("button", { name: "Save settings" }));
    await screen.findByText("Settings saved.");
    const body = put.mock.calls[0][0];
    expect(body.agents[1]).toEqual({ agent_role: "writer", model_id: "groq-gpt-oss-120b", enabled: true, temperature: 0.4, max_tokens: 300 });
    expect(body.notifications.email_enabled).toBe(true);
  });

  it("validates numbers before sending", async () => {
    vi.spyOn(client, "getAgentSettings").mockResolvedValue(settings);
    const put = vi.spyOn(client, "putAgentSettings");
    wrap(<AgentSettings />);
    await userEvent.type(await screen.findByLabelText("Temperature: Answer Writer"), "5");
    await userEvent.click(screen.getByRole("button", { name: "Save settings" }));
    expect(await screen.findByText("Temperature must be between 0 and 2.")).toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText("Temperature: Answer Writer"));
    await userEvent.type(screen.getByLabelText("Max tokens: Answer Writer"), "3");
    await userEvent.click(screen.getByRole("button", { name: "Save settings" }));
    expect(await screen.findByText(/Max tokens must be a whole number/)).toBeInTheDocument();
    expect(put).not.toHaveBeenCalled();
  });

  it("shows the approval notice when confirmation is needed, and failures", async () => {
    vi.spyOn(client, "getAgentSettings").mockResolvedValue(settings);
    const put = vi.spyOn(client, "putAgentSettings").mockResolvedValueOnce({ status: "approval_required", approval_id: "a1", action: "admin_settings_edit", summary: "x", mode: "confirm", expires_at: "2099-01-01T00:00:00Z" } as never);
    wrap(<AgentSettings />);
    await userEvent.click(await screen.findByRole("button", { name: "Save settings" }));
    await waitFor(() => expect(put).toHaveBeenCalled());
    put.mockRejectedValueOnce(new Error("x"));
    await userEvent.click(screen.getByRole("button", { name: "Save settings" }));
    expect(await screen.findByText("Could not save the settings.")).toBeInTheDocument();
  });

  it("reports a load failure", async () => {
    vi.spyOn(client, "getAgentSettings").mockRejectedValue(new Error("x"));
    wrap(<AgentSettings />);
    expect(await screen.findByText("Could not load the agent settings.")).toBeInTheDocument();
  });

  it("renders in Arabic", async () => {
    localStorage.setItem("nexus_lang", "ar");
    vi.spyOn(client, "getAgentSettings").mockResolvedValue(settings);
    wrap(<AgentSettings />);
    expect(await screen.findByText("نماذج الوكلاء")).toBeInTheDocument();
  });
});

const doc = (over = {}) => ({
  unread: 2, action_needed: 1,
  items: [
    { key: "a1:pending", kind: "approval_needed", approval_id: "a1", status: "pending", action: "discount", summary: "Discount 25 pct", amount: 25, currency: "pct", expires_at: "2099-01-01T00:00:00Z", read: false },
    { key: "a2:approved", kind: "approval_update", approval_id: "a2", status: "approved", action: "place_order", summary: "Order placed", amount: null, currency: null, expires_at: "2099-01-01T00:00:00Z", read: false },
    { key: "a3:pending", kind: "approval_waiting", approval_id: "a3", status: "pending", action: "refund", summary: "Refund", amount: null, currency: null, expires_at: "2099-01-01T00:00:00Z", read: true },
  ],
  ...over,
});

describe("NotificationsBell", () => {
  beforeEach(() => { vi.restoreAllMocks(); localStorage.clear(); });

  it("shows the unread badge, lists items, marks read and opens approvals", async () => {
    vi.spyOn(client, "getNotifications").mockResolvedValue(doc() as never);
    const mark = vi.spyOn(client, "markNotificationsRead").mockResolvedValue({ marked: 1 });
    const open = vi.fn();
    wrap(<NotificationsBell onOpenApprovals={open} />);
    expect(await screen.findByTestId("bell-badge")).toHaveTextContent("2");
    await userEvent.click(screen.getByRole("button", { name: "Notifications, 2 unread" }));
    expect(screen.getByText("Order placed")).toBeInTheDocument();
    await userEvent.click(screen.getByText("Order placed"));
    expect(mark).toHaveBeenCalledWith({ keys: ["a2:approved"] });
    expect(open).not.toHaveBeenCalled();
    await userEvent.click(screen.getByText("Discount 25 pct"));
    expect(open).toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: /Notifications/ }));
    await userEvent.click(screen.getByRole("button", { name: "Mark all read" }));
    expect(mark).toHaveBeenCalledWith({ all: true });
  });

  it("shows the empty state, a failure, and tolerates a failed mark", async () => {
    const get = vi.spyOn(client, "getNotifications").mockResolvedValue({ unread: 0, action_needed: 0, items: [] });
    wrap(<NotificationsBell pollMs={20} />);
    await userEvent.click(await screen.findByRole("button", { name: "Notifications" }));
    expect(screen.getByText("Nothing needs your attention.")).toBeInTheDocument();
    get.mockRejectedValue(new Error("x"));
    expect(await screen.findByText("Could not load notifications.")).toBeInTheDocument();
  });

  it("survives a failed mark-read call", async () => {
    vi.spyOn(client, "getNotifications").mockResolvedValue(doc() as never);
    vi.spyOn(client, "markNotificationsRead").mockRejectedValue(new Error("x"));
    wrap(<NotificationsBell />);
    await userEvent.click(await screen.findByRole("button", { name: /unread/ }));
    await userEvent.click(screen.getByRole("button", { name: "Mark all read" }));
    expect(screen.getByText("Order placed")).toBeInTheDocument();
  });
});

describe("Admin polish", () => {
  beforeEach(() => {
    vi.restoreAllMocks(); localStorage.clear(); localStorage.setItem("nexus_access_token", "t");
    vi.spyOn(client, "adminListUsers").mockResolvedValue({ items: [{ ...admin, is_active: true }, { ...customer, is_active: false }] });
    vi.spyOn(client, "adminListKnowledge").mockResolvedValue({ items: [] });
  });

  it("filters users by search, role and status", async () => {
    wrap(<Admin selfId={admin.user_id} />);
    const search = await screen.findByLabelText("Search name or email");
    await userEvent.type(search, customer.email.slice(0, 5));
    expect(screen.getByText(customer.email)).toBeInTheDocument();
    expect(screen.queryByText(admin.email)).not.toBeInTheDocument();
    await userEvent.clear(search);
    await userEvent.selectOptions(screen.getByLabelText("All roles"), "admin");
    expect(screen.queryByText(customer.email)).not.toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("All roles"), "");
    await userEvent.selectOptions(screen.getByLabelText("Any status"), "inactive");
    expect(screen.queryByText(admin.email)).not.toBeInTheDocument();
    await userEvent.type(search, "zzzz");
    expect(screen.getByText("No users match.")).toBeInTheDocument();
  });

  it("audit: search, outcome and show more", async () => {
    const items = [{ id: "a1", created_at: "2026-11-30T10:00:00+00:00", actor_id: "u9", action: "user.deactivated", resource_type: "user", resource_id: "u1", outcome: "success", details: {} }];
    const fetchMock = vi.fn<(url: string) => Promise<Response>>(async () => ({ ok: true, status: 200, json: async () => ({ items, total: 120 }) }) as Response);
    vi.stubGlobal("fetch", fetchMock);
    wrap(<Admin selfId={admin.user_id} />);
    await userEvent.click(screen.getByRole("tab", { name: "Audit log" }));
    await screen.findByText("1 of 120 entries");
    await userEvent.type(screen.getByLabelText("Search details"), "refund");
    await userEvent.selectOptions(screen.getByLabelText("Outcome"), "denied");
    await userEvent.click(screen.getByRole("button", { name: "Apply" }));
    await waitFor(() => expect(String(fetchMock.mock.calls.at(-1)?.[0])).toContain("q=refund"));
    expect(String(fetchMock.mock.calls.at(-1)?.[0])).toContain("outcome=denied");
    await userEvent.click(screen.getByRole("button", { name: "Show more" }));
    await waitFor(() => expect(String(fetchMock.mock.calls.at(-1)?.[0])).toContain("limit=100"));
  });

  it("usage: per-agent table and daily bars; agent settings tab opens", async () => {
    const report = { window_days: 7, generated_at: "", model_calls: 1, input_tokens: 1, output_tokens: 1, estimated_cost_usd: 0, note: "n", by_provider: [], by_model: [], runs: { total: 1, failed: 0 }, agent_calls: 2,
      by_agent: [{ agent: "writer", calls: 2, tokens: 10, avg_ms: 12, not_completed: 0 }], daily: [{ day: "2026-11-29", calls: 1, tokens: 3 }, { day: "2026-11-30", calls: 4, tokens: 9 }] };
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, status: 200, json: async () => report }) as Response));
    vi.spyOn(client, "getAgentSettings").mockResolvedValue(settings);
    wrap(<Admin selfId={admin.user_id} />);
    await userEvent.click(screen.getByRole("tab", { name: "Usage & cost" }));
    expect(await screen.findByText("writer")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Calls per day" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Agents & models" }));
    expect(await screen.findByText("Agent models")).toBeInTheDocument();
  });

  it("usage without agent data shows the empty line", async () => {
    const report = { window_days: 7, generated_at: "", model_calls: 0, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0, note: "n", by_provider: [], by_model: [], runs: { total: 0, failed: 0 }, agent_calls: 0 };
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, status: 200, json: async () => report }) as Response));
    wrap(<Admin selfId={admin.user_id} />);
    await userEvent.click(screen.getByRole("tab", { name: "Usage & cost" }));
    expect(await screen.findByText("No agent calls in this window.")).toBeInTheDocument();
  });
});
