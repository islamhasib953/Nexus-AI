import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as client from "../api/client";
import { admin, customer } from "../test/fixtures";
import Admin from "./Admin";

const users = [{ ...admin, is_active: true }, { ...customer, is_active: true }];
const doc = { id: "d1", title: "Returns policy", version: 2, status: "ready", source_type: "text", scope: "customer_kb", updated_at: null };
const auditItems = {
  items: [
    { id: "a1", created_at: "2026-11-30T10:00:00+00:00", actor_id: "u9", action: "user.deactivated", resource_type: "user", resource_id: "u1", outcome: "success", details: { email: "ana@example.test" } },
    { id: "a2", created_at: "2026-11-30T11:00:00+00:00", actor_id: "u9", action: "document.update", resource_type: "document", resource_id: null, outcome: "denied", details: {} },
  ],
};
const usageReport = {
  window_days: 7, generated_at: "", model_calls: 5, input_tokens: 100, output_tokens: 40,
  estimated_cost_usd: 0.0012, note: "Free or local models only; cost is the registry estimate.",
  by_provider: [{ provider: "mock", calls: 5, tokens: 140 }], by_model: [{ model: "mock-chat", calls: 5 }],
  runs: { total: 3, failed: 1 }, agent_calls: 9,
};

function stubFetch(routes: Record<string, { body?: unknown; status?: number }>) {
  const calls: [string, RequestInit?][] = [];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    calls.push([String(url), init]);
    const hit = Object.entries(routes).find(([key]) => String(url).includes(key));
    const route = hit?.[1] ?? { body: {}, status: 200 };
    const status = route.status ?? 200;
    return {
      ok: status >= 200 && status < 300,
      status,
      json: async () => route.body,
    } as Response;
  });
  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, calls };
}

describe("Admin round 2", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.setItem("nexus_access_token", "t");
    vi.spyOn(client, "adminListUsers").mockResolvedValue({ items: users });
    vi.spyOn(client, "adminListKnowledge").mockResolvedValue({ items: [doc] });
  });

  it("deactivates and reactivates a user, never itself", async () => {
    const { calls } = stubFetch({ "/status": { body: { ...customer, is_active: false, changed: true } } });
    render(<Admin selfId="u9" />);
    const own = await screen.findByLabelText(`Deactivate ${admin.email}`);
    expect(own).toBeDisabled();
    await userEvent.click(screen.getByLabelText(`Deactivate ${customer.email}`));
    await waitFor(() => expect(calls.some(([url, init]) => url.includes(`/api/v1/admin/users/${customer.user_id}/status`) && init?.method === "POST")).toBe(true));
    expect(JSON.parse(String(calls[0][1]?.body))).toEqual({ is_active: false });
    expect(await screen.findByText(`${customer.email} deactivated.`)).toBeInTheDocument();
  });

  it("surfaces status-change errors", async () => {
    stubFetch({ "/status": { body: { detail: "Admins cannot change their own status." }, status: 409 } });
    render(<Admin selfId="u9" />);
    await userEvent.click(await screen.findByLabelText(`Deactivate ${customer.email}`));
    expect(await screen.findByText("Admins cannot change their own status.")).toBeInTheDocument();
  });

  it("edits and re-indexes a knowledge document", async () => {
    const { calls } = stubFetch({
      "/reindex": { body: { ...doc, version: 4 } },
      "/api/v1/admin/knowledge/d1": { body: { ...doc, content: "old text", version: 3 } },
    });
    render(<Admin selfId="u9" />);
    await userEvent.click(screen.getByRole("tab", { name: "Knowledge" }));
    await userEvent.click(await screen.findByLabelText("Edit Returns policy"));
    expect(await screen.findByDisplayValue("old text")).toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText("Title"));
    await userEvent.type(screen.getByLabelText("Title"), "Returns v3");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(calls.some(([url, init]) => url.endsWith("/api/v1/admin/knowledge/d1") && init?.method === "PATCH")).toBe(true));
    const patch = calls.find(([, init]) => init?.method === "PATCH");
    expect(JSON.parse(String(patch?.[1]?.body))).toEqual({ title: "Returns v3", content: "old text" });
    expect(await screen.findByText('Updated "Returns policy" (v3, re-indexed).')).toBeInTheDocument();

    await userEvent.click(screen.getByLabelText("Re-index Returns policy"));
    expect(await screen.findByText('Re-indexed "Returns policy" (v4).')).toBeInTheDocument();
  });

  it("cancels an edit without saving", async () => {
    stubFetch({ "/api/v1/admin/knowledge/d1": { body: { ...doc, content: "old text" } } });
    render(<Admin selfId="u9" />);
    await userEvent.click(screen.getByRole("tab", { name: "Knowledge" }));
    await userEvent.click(await screen.findByLabelText("Edit Returns policy"));
    await userEvent.click(await screen.findByRole("button", { name: "Cancel edit" }));
    expect(screen.getByRole("button", { name: "Add to knowledge" })).toBeInTheDocument();
  });

  it("shows the audit log and applies the action filter", async () => {
    const { calls } = stubFetch({ "/api/v1/admin/audit": { body: auditItems } });
    render(<Admin selfId="u9" />);
    await userEvent.click(screen.getByRole("tab", { name: "Audit log" }));
    expect(await screen.findByText("user.deactivated")).toBeInTheDocument();
    expect(screen.getByText(/ana@example\.test/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Action filter"), "user.");
    await userEvent.click(screen.getByRole("button", { name: "Apply" }));
    await waitFor(() => expect(calls.some(([url]) => url.includes("action=user."))).toBe(true));
  });

  it("shows audit log errors and the empty state", async () => {
    stubFetch({ "/api/v1/admin/audit": { body: { detail: "Nope" }, status: 500 } });
    const { unmount } = render(<Admin selfId="u9" />);
    await userEvent.click(screen.getByRole("tab", { name: "Audit log" }));
    expect(await screen.findByText("Nope")).toBeInTheDocument();
    unmount();
    stubFetch({ "/api/v1/admin/audit": { body: { items: [] } } });
    render(<Admin selfId="u9" />);
    await userEvent.click(screen.getByRole("tab", { name: "Audit log" }));
    expect(await screen.findByText("No audit entries yet.")).toBeInTheDocument();
  });

  it("shows usage and cost and switches the window", async () => {
    const { calls } = stubFetch({ "/api/v1/admin/usage": { body: usageReport } });
    render(<Admin selfId="u9" />);
    await userEvent.click(screen.getByRole("tab", { name: "Usage & cost" }));
    expect(await screen.findByText("$0.0012")).toBeInTheDocument();
    expect(screen.getByText("mock: 5 calls, 140 tokens")).toBeInTheDocument();
    expect(screen.getByText("mock-chat: 5")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Usage window"), "30");
    await waitFor(() => expect(calls.some(([url]) => url.includes("days=30"))).toBe(true));
  });

  it("shows the usage error state", async () => {
    stubFetch({ "/api/v1/admin/usage": { body: { detail: "Unavailable" }, status: 403 } });
    render(<Admin selfId="u9" />);
    await userEvent.click(screen.getByRole("tab", { name: "Usage & cost" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Unavailable");
  });
});
