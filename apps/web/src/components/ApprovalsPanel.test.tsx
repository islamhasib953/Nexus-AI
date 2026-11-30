import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import * as client from "../api/client";
import ApprovalsPanel from "./ApprovalsPanel";

const soon = new Date(Date.now() + 20 * 60_000).toISOString();
const items: client.Approval[] = [
  { id: "a1", action_type: "refund", summary: "Refund order 1007", status: "pending", expires_at: soon, mode: "staff_approval", amount: 1200, currency: "EGP", reason: "Over 500 EGP", requested_by_name: "Ana" },
  { id: "a2", action_type: "place_order", status: "pending", expires_at: soon, mode: "self_confirm", requested_by: "u1" },
  { id: "a3", action_type: "refund", status: "approved", expires_at: soon },
  { id: "a4", action_type: "refund", status: "pending", expires_at: "2020-01-01T00:00:00Z", mode: "staff_approval" },
];

describe("ApprovalsPanel", () => {
  it("lists pending items and lets staff decide staff_approval ones", async () => {
    const list = vi.spyOn(client, "listApprovals").mockResolvedValue({ items });
    const approve = vi.spyOn(client, "approveApproval").mockResolvedValue({ status: "approved" });
    const decline = vi.spyOn(client, "declineApproval").mockResolvedValue({ status: "declined" });
    render(<ApprovalsPanel staff />);
    expect(await screen.findByText("Refund order 1007")).toBeInTheDocument();
    expect(screen.queryByText("Over 500 EGP", { selector: "td" })).not.toBeInTheDocument();
    expect(screen.getByText("1,200.00 EGP")).toBeInTheDocument();
    expect(screen.getAllByRole("row")).toHaveLength(4);
    expect(screen.getAllByRole("button", { name: /^Approve/ })).toHaveLength(1);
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
    const btn = async () => userEvent.click(await screen.findByRole("button", { name: "Approve Refund order 1007" }));
    approve.mockRejectedValueOnce(new client.ApiError("x", 403));
    await btn();
    expect(await screen.findByText("You are not allowed to decide this request.")).toBeInTheDocument();
    approve.mockRejectedValueOnce(new client.ApiError("x", 409));
    await btn();
    expect(await screen.findByText("This request was already decided.")).toBeInTheDocument();
    approve.mockRejectedValueOnce(new Error("net"));
    await btn();
    expect(await screen.findByText(/Could not reach/)).toBeInTheDocument();
  });

  it("shows the empty and error states, and customers see their own list without buttons", async () => {
    const list = vi.spyOn(client, "listApprovals").mockResolvedValue({ items: [] });
    const a = render(<ApprovalsPanel staff />);
    expect(await screen.findByText("Nothing is waiting for approval.")).toBeInTheDocument();
    a.unmount();
    list.mockRejectedValue(new Error("x"));
    const b = render(<ApprovalsPanel staff={false} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load approvals.");
    b.unmount();
    list.mockResolvedValue({ items });
    render(<ApprovalsPanel staff={false} />);
    expect(await screen.findByText("My requests")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Approve/ })).not.toBeInTheDocument();
    const expired = screen.getAllByRole("row").at(-1)!;
    expect(within(expired).getByText("expired")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(list).toHaveBeenCalledTimes(4);
  });
});
