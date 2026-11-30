import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import * as client from "../api/client";
import { LangProvider } from "../lib/i18n";
import ApprovalCard, { approvalFromData, formatLeft, money } from "./ApprovalCard";
import ToolCards from "./ToolCards";

const future = () => new Date(Date.now() + 10 * 60_000).toISOString();
const info = (over = {}) => ({ id: "ap1", summary: "Buy AeroBook 14 Laptop", amount: 18500, currency: "EGP", reason: "Over the 500 EGP limit", expiresAt: future(), ...over });

afterEach(() => { vi.useRealTimers(); localStorage.clear(); });

describe("approvalFromData", () => {
  it("reads the contract fields and tolerates alternates", () => {
    expect(approvalFromData({ approval_id: "a", summary: "S", amount: 5, currency: "EGP", reason: "R", expires_at: "x", mode: "staff_approval" }))
      .toEqual({ id: "a", summary: "S", amount: 5, currency: "EGP", reason: "R", expiresAt: "x", mode: "staff_approval" });
    expect(approvalFromData({ id: "b", action: "refund", threshold_reason: "big", amount: "12" })).toMatchObject({ id: "b", summary: "refund", reason: "big", amount: "12" });
    expect(approvalFromData({ id: "c", tool: "place_order" })?.summary).toBe("place_order");
    expect(approvalFromData({ status: "approval_required" })).toBeNull();
  });
  it("formats time and money", () => {
    expect(formatLeft(65_000)).toBe("1:05");
    expect(formatLeft(3_725_000)).toBe("1:02:05");
    expect(formatLeft(-5)).toBe("0:00");
    expect(money(1234.5, "EGP")).toBe("1,234.50 EGP");
    expect(money("x")).toBe("x");
    expect(money(undefined)).toBe("");
  });
});

describe("ApprovalCard", () => {
  it("shows the details and confirms, disabled while pending", async () => {
    let release: (v: client.ApprovalDecision) => void = () => undefined;
    const approve = vi.spyOn(client, "approveApproval").mockReturnValue(new Promise((r) => { release = r; }));
    const done = vi.fn();
    render(<ApprovalCard info={info()} onDecided={done} />);
    expect(screen.getByText("Buy AeroBook 14 Laptop")).toBeInTheDocument();
    expect(screen.getByText("18,500.00 EGP")).toBeInTheDocument();
    expect(screen.getByText("Over the 500 EGP limit")).toBeInTheDocument();
    expect(screen.getByRole("timer")).toHaveTextContent("Expires in 10:0");
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(approve).toHaveBeenCalledWith("ap1");
    expect(screen.getByRole("button", { name: "Confirming…" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Decline" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Confirming…" }));
    expect(approve).toHaveBeenCalledTimes(1);
    release({ status: "approved" });
    expect(await screen.findByText(/Confirmed\./)).toBeInTheDocument();
    expect(done).toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();
  });

  it("declines", async () => {
    const decline = vi.spyOn(client, "declineApproval").mockResolvedValue({ status: "declined" });
    render(<ApprovalCard info={info({ expiresAt: undefined, amount: undefined, reason: undefined, summary: "" })} />);
    expect(screen.getByText("Requested action")).toBeInTheDocument();
    expect(screen.queryByRole("timer")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Decline" }));
    expect(decline).toHaveBeenCalledWith("ap1");
    expect(await screen.findByText("Declined. Nothing was done.")).toBeInTheDocument();
  });

  it("handles already decided, forbidden, expired-by-server and network errors", async () => {
    const approve = vi.spyOn(client, "approveApproval");
    approve.mockRejectedValueOnce(new client.ApiError("no", 409));
    const done = vi.fn();
    const a = render(<ApprovalCard info={info()} onDecided={done} />);
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByText("This request was already decided.")).toBeInTheDocument();
    expect(done).toHaveBeenCalled();
    a.unmount();

    approve.mockRejectedValueOnce(new client.ApiError("no", 403));
    const b = render(<ApprovalCard info={info()} />);
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByText("You are not allowed to decide this request.")).toBeInTheDocument();
    b.unmount();

    approve.mockRejectedValueOnce(new Error("offline"));
    render(<ApprovalCard info={info()} />);
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach the server");
    expect(screen.getByRole("button", { name: "Confirm" })).toBeEnabled();
  });

  it("counts down and locks when the request expires", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"] });
    const start = Date.now();
    render(<ApprovalCard info={info({ expiresAt: new Date(start + 3000).toISOString() })} />);
    expect(screen.getByRole("timer")).toHaveTextContent("0:03");
    act(() => { vi.advanceTimersByTime(1000); });
    expect(screen.getByRole("timer")).toHaveTextContent("0:02");
    act(() => { vi.advanceTimersByTime(2500); });
    expect(screen.getByText(/has expired/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();
    expect(screen.queryByRole("timer")).not.toBeInTheDocument();
  });

  it("reports expired when the server refuses after the deadline", async () => {
    vi.spyOn(client, "approveApproval").mockRejectedValue(new client.ApiError("expired", 409));
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"], now: Date.now() });
    const start = Date.now();
    render(<ApprovalCard info={info({ expiresAt: new Date(start + 1500).toISOString() })} />);
    const user = userEvent.setup({ advanceTimers: (ms) => vi.advanceTimersByTime(ms) });
    await user.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(screen.getByRole("status")).toBeInTheDocument());
  });

  it("shows a waiting note for staff-only approvals when the viewer cannot decide", () => {
    render(<ApprovalCard info={info({ mode: "staff_approval" })} canDecide={false} />);
    expect(screen.getByText(/Waiting for a staff member/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();
  });

  it("renders in Arabic", () => {
    localStorage.setItem("nexus_lang", "ar");
    render(<LangProvider><ApprovalCard info={info()} /></LangProvider>);
    expect(screen.getByRole("button", { name: "تأكيد" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "رفض" })).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("rtl");
  });
});

describe("ToolCards approval hook", () => {
  it("renders the card for approval_required, and the generic card otherwise", async () => {
    vi.spyOn(client, "approveApproval").mockResolvedValue({ status: "approved" });
    const done = vi.fn();
    render(<ToolCards onDecided={done} results={[
      { tool: "place_order", ok: true, data: { status: "approval_required", approval_id: "ap9", summary: "Order 2 laptops", amount: 900, currency: "EGP", expires_at: future() } },
      { tool: "place_order", ok: true, data: { status: "approval_required" } },
    ]} />);
    expect(screen.getByText("Order 2 laptops")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(done).toHaveBeenCalled());
  });
});
