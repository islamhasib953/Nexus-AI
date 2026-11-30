import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import * as client from "../api/client";
import ApprovalsPanel from "./ApprovalsPanel";

const soon = new Date(Date.now() + 20 * 60_000).toISOString();
const items: client.Approval[] = [
  { id: "a1", action_type: "tool:request_refund", summary: "Refund order 1007", status: "pending", expires_at: soon, mode: "staff_approval", amount: 6000, currency: "EGP", threshold: 5000, can_act: true, acts_as: "approver", mine: false },
  { id: "a2", action_type: "tool:place_order", summary: "Order a laptop", status: "pending", expires_at: soon, mode: "staff_approval", mine: true, can_act: false, acts_as: "requester" },
  { id: "a3", action_type: "rest:policy_edit", summary: "policy edit", status: "pending", expires_at: soon, mode: "confirm_staff", mine: true, can_act: true, acts_as: "requester" },
  { id: "a4", action_type: "tool:x", summary: "Waiting on me", status: "pending", expires_at: soon, mode: "confirm_staff", mine: false, can_act: false, acts_as: "approver" },
  { id: "a5", action_type: "rest:user_role_change", summary: "Role change", status: "confirmed", expires_at: soon, mode: "confirm_staff", mine: true, can_act: false, acts_as: "requester" },
  { id: "a6", action_type: "refund", status: "approved", expires_at: soon },
  { id: "a7", action_type: "legacy", status: "pending", expires_at: "2020-01-01T00:00:00" },
];

describe("ApprovalsPanel", () => {
  it("lists open items and uses can_act, not the mode, to show buttons", async () => {
    const list = vi.spyOn(client, "listApprovals").mockResolvedValue({ items });
    const approve = vi.spyOn(client, "approveApproval").mockResolvedValue({ status: "approved" });
    const decline = vi.spyOn(client, "declineApproval").mockResolvedValue({ status: "declined" });
    render(<ApprovalsPanel staff />);
    expect(await screen.findByText("Refund order 1007")).toBeInTheDocument();
    expect(screen.getByText("6,000.00 EGP")).toBeInTheDocument();
    expect(screen.queryByText("legacy")).not.toBeInTheDocument();
    expect(screen.queryByText("refund")).not.toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /^Approve/ })).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Confirm policy edit" })).toBeInTheDocument();
    expect(screen.getAllByText(/^Waiting for a staff member/)).toHaveLength(1);
    expect(screen.getByText(/Waiting for the requester to confirm first/)).toBeInTheDocument();
    expect(screen.getByText(/Confirmed\. Waiting for a staff member/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Approve Refund order 1007" }));
    expect(approve).toHaveBeenCalledWith("a1");
    expect(list).toHaveBeenCalledTimes(2);
    await userEvent.click(screen.getByRole("button", { name: "Decline Refund order 1007" }));
    expect(decline).toHaveBeenCalledWith("a1");
  });

  it("shows row errors for forbidden, decided and failed", async () => {
    vi.spyOn(client, "listApprovals").mockResolvedValue({ items: [items[0]] });
    const approve = vi.spyOn(client, "approveApproval");
    render(<ApprovalsPanel staff />);
    const button = await screen.findByRole("button", { name: /^Approve/ });
    approve.mockRejectedValueOnce(new client.ApiError("no", 403));
    await userEvent.click(button);
    expect(await screen.findByRole("alert")).toHaveTextContent("not allowed");
    approve.mockRejectedValueOnce(new client.ApiError("The amount changed since the request.", 409));
    await userEvent.click(screen.getByRole("button", { name: /^Approve/ }));
    expect(await screen.findByText("The amount changed since the request.")).toBeInTheDocument();
    approve.mockRejectedValueOnce(new client.ApiError("Request failed (404)", 404));
    await userEvent.click(screen.getByRole("button", { name: /^Approve/ }));
    expect(await screen.findByText(/already decided/)).toBeInTheDocument();
    approve.mockRejectedValueOnce(new Error("offline"));
    await userEvent.click(screen.getByRole("button", { name: /^Approve/ }));
    expect(await screen.findByText(/Could not reach/)).toBeInTheDocument();
  });

  it("shows empty, loading and error states, and every row for non-staff", async () => {
    const list = vi.spyOn(client, "listApprovals").mockResolvedValue({ items: [] });
    const a = render(<ApprovalsPanel staff />);
    expect(screen.getByText("Loading approvals…")).toBeInTheDocument();
    expect(await screen.findByText("Nothing is waiting for approval.")).toBeInTheDocument();
    a.unmount();
    list.mockResolvedValue({ items: [items[5]] });
    const b = render(<ApprovalsPanel staff={false} />);
    expect(await screen.findByRole("heading", { name: "My requests" })).toBeInTheDocument();
    expect(screen.getByText("approved")).toBeInTheDocument();
    b.unmount();
    list.mockRejectedValue(new Error("x"));
    render(<ApprovalsPanel staff />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load approvals.");
  });
});
