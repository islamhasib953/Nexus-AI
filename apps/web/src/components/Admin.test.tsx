import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as client from "../api/client";
import { admin, customer } from "../test/fixtures";
import Admin from "./Admin";

const users = [{ ...admin, is_active: true }, { ...customer, is_active: true }];
const doc = { id: "d1", title: "Returns policy", version: 2, status: "active", source_type: "text", scope: "customer_kb", updated_at: null };
const overview = {
  generated_at: "", window_hours: 24, organization_id: "o1",
  summary: { runs_total: 12, runs_failed: 1, run_error_rate: 0.0833, queue_depth: 0, queue_oldest_seconds: 0, run_duration_avg_ms: 10, tool_calls_total: 30, tool_failure_rate: 0.1, cache_hit_rate: 0, routing_latency_avg_ms: 1, documents_indexed_chunks: 99 },
  cost: { estimated_usd: "0.00", by_provider: {}, by_model: {}, by_agent: {}, by_task: {} },
  providers: [{ provider: "openrouter", available: true, consecutive_failures: 0, unhealthy_until: null }, { provider: "local", available: false, consecutive_failures: 3, unhealthy_until: null }],
};

describe("Admin", () => {
  beforeEach(() => { vi.restoreAllMocks(); vi.spyOn(client, "adminListUsers").mockResolvedValue({ items: users }); });

  it("lists users, disables own role and changes another role", async () => {
    const setRole = vi.spyOn(client, "adminSetRole").mockResolvedValue({ ...customer, role: "finance" });
    render(<Admin selfId="u9" />);
    const own = await screen.findByLabelText(`Role for ${admin.email}`);
    expect(own).toBeDisabled();
    await userEvent.selectOptions(screen.getByLabelText(`Role for ${customer.email}`), "finance");
    expect(setRole).toHaveBeenCalledWith("u1", "finance");
    expect(await screen.findByText("ana@example.test is now finance.")).toBeInTheDocument();
  });

  it("shows an error when the role change fails", async () => {
    vi.spyOn(client, "adminSetRole").mockRejectedValue(new Error("Forbidden"));
    render(<Admin selfId="u9" />);
    await userEvent.selectOptions(await screen.findByLabelText(`Role for ${customer.email}`), "sales");
    expect(await screen.findByRole("status")).toHaveTextContent("Forbidden");
  });

  it("shows a generic error for non-Error failures and list errors", async () => {
    vi.spyOn(client, "adminSetRole").mockRejectedValue("x");
    render(<Admin selfId="u9" />);
    await userEvent.selectOptions(await screen.findByLabelText(`Role for ${customer.email}`), "sales");
    expect(await screen.findByText("Failed.")).toBeInTheDocument();
  });

  it("reports a list failure", async () => {
    vi.spyOn(client, "adminListUsers").mockRejectedValue(new Error("Nope"));
    render(<Admin selfId="u9" />);
    expect(await screen.findByText("Nope")).toBeInTheDocument();
  });

  it("manages knowledge: add, upload, delete, errors", async () => {
    vi.spyOn(client, "adminListKnowledge").mockResolvedValue({ items: [doc, { ...doc, id: "d2", title: "Other", scope: "x" }] });
    const add = vi.spyOn(client, "adminAddKnowledge").mockResolvedValue({ ...doc, secrets_redacted: 2 });
    const up = vi.spyOn(client, "adminUploadKnowledge").mockResolvedValue(doc);
    const del = vi.spyOn(client, "adminDeleteKnowledge").mockResolvedValue(undefined);
    render(<Admin selfId="u9" />);
    await userEvent.click(screen.getByRole("tab", { name: "Knowledge" }));
    expect(await screen.findByText("Returns policy")).toBeInTheDocument();
    expect(screen.getAllByText("Customers").length).toBeGreaterThan(0);
    await userEvent.type(screen.getByLabelText("Title"), "سياسة");
    await userEvent.type(screen.getByLabelText("Content"), "نص السياسة");
    await userEvent.selectOptions(screen.getByLabelText("Who can use it"), "dept:sales");
    await userEvent.click(screen.getByRole("button", { name: "Add to knowledge" }));
    expect(add).toHaveBeenCalledWith("dept:sales", "سياسة", "نص السياسة");
    expect(await screen.findByText(/2 secret\(s\) removed/)).toBeInTheDocument();

    const file = new File(["hi"], "a.txt", { type: "text/plain" });
    await userEvent.upload(screen.getByLabelText(/Upload a file/), file);
    expect(up).toHaveBeenCalledWith("dept:sales", file);
    expect(await screen.findByText('Uploaded "Returns policy".')).toBeInTheDocument();

    await userEvent.click(screen.getByLabelText("Delete Returns policy"));
    await waitFor(() => expect(del).toHaveBeenCalledWith("d1"));

    del.mockRejectedValueOnce(new Error("Cannot delete"));
    await userEvent.click(screen.getByLabelText("Delete Returns policy"));
    expect(await screen.findByText("Cannot delete")).toBeInTheDocument();

    add.mockRejectedValueOnce(new Error("Too big"));
    await userEvent.type(screen.getByLabelText("Title"), "t");
    await userEvent.type(screen.getByLabelText("Content"), "c");
    await userEvent.click(screen.getByRole("button", { name: "Add to knowledge" }));
    expect(await screen.findByText("Too big")).toBeInTheDocument();

    up.mockRejectedValueOnce(new Error("Bad type"));
    await userEvent.upload(screen.getByLabelText(/Upload a file/), file);
    expect(await screen.findByText("Bad type")).toBeInTheDocument();
  });

  it("shows the empty knowledge state", async () => {
    vi.spyOn(client, "adminListKnowledge").mockResolvedValue({ items: [] });
    render(<Admin selfId="u9" />);
    await userEvent.click(screen.getByRole("tab", { name: "Knowledge" }));
    expect(await screen.findByText("No documents yet.")).toBeInTheDocument();
  });

  it("shows service health, and its error state", async () => {
    const spy = vi.spyOn(client, "getOperationsOverview").mockImplementation(() => new Promise((r) => setTimeout(() => r(overview), 50)));
    const { unmount } = render(<Admin selfId="u9" />);
    await userEvent.click(screen.getByRole("tab", { name: "Service health" }));
    expect(screen.getByRole("status")).toHaveTextContent("Loading");
    expect(await screen.findByText("openrouter: available")).toBeInTheDocument();
    expect(screen.getByText("local: fallback active")).toBeInTheDocument();
    expect(screen.getByText("8.3% errors")).toBeInTheDocument();
    unmount();
    spy.mockRejectedValue(new Error("Unavailable now"));
    render(<Admin selfId="u9" />);
    await userEvent.click(screen.getByRole("tab", { name: "Service health" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Unavailable now");
  });
});
