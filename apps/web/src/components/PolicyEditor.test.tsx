import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import * as client from "../api/client";
import Admin from "./Admin";
import PolicyEditor, { validatePolicy } from "./PolicyEditor";

const rule = (over: Partial<client.PolicyRule> = {}): client.PolicyRule => ({
  id: "r1", action: "place_order", roles: ["customer"], currency: "EGP", threshold: 500, mode: "confirm", approver_roles: [], allow_self_approval: false,
  enabled: true, description: "Confirm big orders", updated_by: "u9", updated_at: "2026-11-30T10:00:00", future_field: { keep: true }, ...over,
});
const doc = (rules = [rule()]): client.PolicyDoc => ({ rules, settings: { egp_per_usd: 50, other: 1 }, actions: [{ action: "place_order" }, { action: "refund" }], modes: client.MODES });
const draft = (over = {}) => ({ raw: null, action: "a", roles: "customer", currency: "EGP", threshold: "5", mode: "confirm" as const, approvers: "", self: false, enabled: true, description: "", ...over });

describe("PolicyEditor", () => {
  it("loads, edits, validates and saves every field, preserving settings and unknown fields", async () => {
    vi.spyOn(client, "getPolicy").mockResolvedValue(doc());
    const put = vi.spyOn(client, "putPolicy").mockResolvedValue({ rules: [rule({ threshold: 750.5, mode: "staff_approval" })], settings: { egp_per_usd: 52, other: 1 } });
    render(<PolicyEditor />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading");
    const threshold = await screen.findByLabelText("Threshold 1");
    expect(threshold).toHaveValue("500");
    expect(screen.getByLabelText("Mode 1")).toHaveValue("confirm");
    expect(screen.getByLabelText("Roles 1")).toHaveValue("customer");
    await userEvent.clear(threshold);
    await userEvent.type(threshold, "abc");
    await userEvent.click(screen.getByRole("button", { name: "Save policy" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Row 1: threshold must be a number");
    expect(put).not.toHaveBeenCalled();
    await userEvent.clear(threshold);
    await userEvent.type(threshold, "750.5");
    await userEvent.selectOptions(screen.getByLabelText("Mode 1"), "staff_approval");
    await userEvent.click(screen.getByRole("button", { name: "Save policy" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("needs at least one approver");
    await userEvent.type(screen.getByLabelText("Approvers 1"), "finance, admin");
    await userEvent.click(screen.getByLabelText("Self-approval 1"));
    await userEvent.click(screen.getByLabelText("On 1"));
    await userEvent.selectOptions(screen.getByLabelText("Currency 1"), "USD");
    await userEvent.clear(screen.getByLabelText("Roles 1"));
    await userEvent.type(screen.getByLabelText("Roles 1"), "customer, sales");
    await userEvent.type(screen.getByLabelText("Note 1"), "!");
    await userEvent.clear(screen.getByLabelText("EGP per USD"));
    await userEvent.type(screen.getByLabelText("EGP per USD"), "52");
    await userEvent.click(screen.getByRole("button", { name: "Save policy" }));
    expect(put).toHaveBeenCalledWith(
      [{ ...rule(), threshold: 750.5, mode: "staff_approval", approver_roles: ["finance", "admin"], allow_self_approval: true, enabled: false, currency: "USD", roles: ["customer", "sales"], description: "Confirm big orders!" }],
      { egp_per_usd: 52, other: 1 },
    );
    expect(await screen.findByRole("status")).toHaveTextContent("recorded in the audit log");
    expect(screen.getByLabelText("EGP per USD")).toHaveValue("52");
  });

  it("shows a pending-approval notice when the PUT answers 202, not success", async () => {
    vi.spyOn(client, "getPolicy").mockResolvedValue(doc());
    vi.spyOn(client, "putPolicy").mockResolvedValue({ status: "approval_required", approval_id: "ap1", summary: "policy edit", mode: "confirm_staff" });
    render(<PolicyEditor />);
    await screen.findByLabelText("Action 1");
    await userEvent.click(screen.getByRole("button", { name: "Save policy" }));
    expect(await screen.findByText(/Waiting for approval\./)).toBeInTheDocument();
    expect(screen.getByText(/Confirm it in Approvals, then a staff approver approves it/)).toBeInTheDocument();
    expect(screen.queryByText(/Policy saved/)).not.toBeInTheDocument();
  });

  it("shows server validation errors (422)", async () => {
    vi.spyOn(client, "getPolicy").mockResolvedValue(doc());
    vi.spyOn(client, "putPolicy").mockRejectedValue(new client.ApiError("Unknown action: nope", 422));
    render(<PolicyEditor />);
    await screen.findByLabelText("Action 1");
    await userEvent.click(screen.getByRole("button", { name: "Save policy" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Unknown action: nope");
  });

  it("falls back to a generic message for a non-API failure, adds and removes rows, flags duplicates", async () => {
    vi.spyOn(client, "getPolicy").mockResolvedValue({ rules: [rule()], settings: {} });
    const put = vi.spyOn(client, "putPolicy").mockRejectedValue(new Error("x"));
    render(<PolicyEditor />);
    await screen.findByLabelText("Action 1");
    expect(screen.getByLabelText("EGP per USD")).toHaveValue("50");
    await userEvent.click(screen.getByRole("button", { name: "Add rule" }));
    await userEvent.click(screen.getByRole("button", { name: "Save policy" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Row 2: action is required.");
    await userEvent.type(screen.getByLabelText("Action 2"), "place_order");
    await userEvent.clear(screen.getByLabelText("Roles 2"));
    await userEvent.type(screen.getByLabelText("Roles 2"), "customer");
    await userEvent.clear(screen.getByLabelText("Threshold 2"));
    await userEvent.type(screen.getByLabelText("Threshold 2"), "500");
    await userEvent.click(screen.getByRole("button", { name: "Save policy" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Row 2: duplicate");
    await userEvent.clear(screen.getByLabelText("Threshold 2"));
    await userEvent.type(screen.getByLabelText("Threshold 2"), "600");
    await userEvent.click(screen.getByRole("button", { name: "Save policy" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not save the policy.");
    expect(put).toHaveBeenCalledTimes(1);
    expect(put.mock.calls[0][0][1]).toMatchObject({ action: "place_order", mode: "confirm", threshold: 600, enabled: true });
    await userEvent.click(screen.getByRole("button", { name: "Remove rule 2" }));
    expect(screen.queryByLabelText("Action 2")).not.toBeInTheDocument();
  });

  it("validates thresholds, roles, approvers and the rate", () => {
    expect(validatePolicy([draft({ threshold: "-1", roles: "ghost", approvers: "customer" })]).map((e) => e.key)).toEqual(["pol.err.threshold", "pol.err.roles", "pol.err.approvers"]);
    expect(validatePolicy([draft({ threshold: "" })]).map((e) => e.key)).toEqual(["pol.err.threshold"]);
    expect(validatePolicy([draft({ roles: " " })]).map((e) => e.key)).toEqual(["pol.err.roles"]);
    expect(validatePolicy([draft({ mode: "confirm_staff" })]).map((e) => e.key)).toEqual(["pol.err.needApprovers"]);
    expect(validatePolicy([draft({ mode: "confirm_staff", approvers: "admin" })])).toEqual([]);
    expect(validatePolicy([draft()], "0").map((e) => e.key)).toEqual(["pol.err.rate"]);
    expect(validatePolicy([draft()], "")).toHaveLength(1);
    expect(validatePolicy([draft()], "abc")).toHaveLength(1);
  });

  it("shows empty and load-error states, and falls back to the built-in modes", async () => {
    const get = vi.spyOn(client, "getPolicy").mockResolvedValue({ rules: [], settings: {}, modes: ["weird"] });
    const a = render(<PolicyEditor />);
    expect(await screen.findByText("No rules yet.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Add rule" }));
    expect(screen.getByLabelText("Mode 1").querySelectorAll("option")).toHaveLength(5);
    a.unmount();
    get.mockRejectedValue(new Error("x"));
    render(<PolicyEditor />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load the policy.");
    expect(screen.getByRole("button", { name: "Save policy" })).toBeDisabled();
  });

  it("is reachable from the Admin Policy tab", async () => {
    vi.spyOn(client, "getPolicy").mockResolvedValue(doc());
    render(<Admin selfId="u9" />);
    await userEvent.click(screen.getByRole("tab", { name: "Policy" }));
    expect(await screen.findByLabelText("Action 1")).toBeInTheDocument();
  });

  it("shows a pending-approval notice instead of success for gated admin actions (202)", async () => {
    const req = { status: "approval_required" as const, approval_id: "ap7", summary: "user role change", mode: "confirm_staff" as const };
    vi.spyOn(client, "adminListUsers").mockResolvedValue({ items: [{ user_id: "u2", email: "s@x.test", full_name: "S", role: "sales", workspace: "internal", organization_id: "o", is_active: true }] });
    vi.spyOn(client, "adminSetRole").mockResolvedValue(req);
    render(<Admin selfId="u9" />);
    await userEvent.selectOptions(await screen.findByLabelText("Role for s@x.test"), "support");
    expect(await screen.findByText(/Waiting for approval\./)).toBeInTheDocument();
    expect(screen.queryByText(/is now support/)).not.toBeInTheDocument();
  });
});
