import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as client from "../api/client";
import { LangProvider } from "../lib/i18n";
import ApprovalCard, { approvalFromData, formatLeft, money, parseUtc } from "./ApprovalCard";
import ToolCards from "./ToolCards";

const future = () => new Date(Date.now() + 10 * 60_000).toISOString();
const info = (over = {}) => ({ id: "ap1", summary: "Buy AeroBook 14 Laptop", amount: 28999, currency: "EGP", threshold: 500, mode: "confirm" as const, expiresAt: future(), ...over });
const live = (over: Partial<client.Approval> = {}): client.Approval => ({ id: "ap1", action_type: "tool:place_order", status: "pending", expires_at: future(), mine: true, mode: "confirm", can_act: true, acts_as: "requester", ...over });
let list: ReturnType<typeof vi.spyOn>;

beforeEach(() => { list = vi.spyOn(client, "listApprovals").mockResolvedValue({ items: [] }); });
afterEach(() => { vi.useRealTimers(); localStorage.clear(); });

describe("approvalFromData", () => {
  it("reads the approval_required contract", () => {
    expect(approvalFromData({ status: "approval_required", approval_id: "a", action: "place_order", summary: "S", amount: 5, currency: "EGP", threshold: 500, mode: "confirm_staff", expires_at: "x", message: "m" }))
      .toEqual({ id: "a", summary: "S", amount: 5, currency: "EGP", threshold: 500, expiresAt: "x", mode: "confirm_staff", message: "m" });
    expect(approvalFromData({ approval_id: "b", action: "refund", amount: "12" })).toMatchObject({ id: "b", summary: "refund", amount: "12" });
    expect(approvalFromData({ status: "approval_required" })).toBeNull();
  });
  it("formats time and money", () => {
    expect(formatLeft(65_000)).toBe("1:05");
    expect(formatLeft(3_725_000)).toBe("1:02:05");
    expect(formatLeft(-5)).toBe("0:00");
    expect(money(1234.5, "EGP")).toBe("1,234.50 EGP");
    expect(money(30, "units")).toBe("30 units");
    expect(money(15, "pct")).toBe("15 %");
    expect(money("x")).toBe("x");
    expect(money(undefined)).toBe("");
    expect(money(null)).toBe("");
  });
  it("reads a timestamp without a zone as UTC", () => {
    expect(parseUtc("2026-12-01T10:00:00")).toBe(Date.parse("2026-12-01T10:00:00Z"));
    expect(parseUtc("2026-12-01T10:00:00+02:00")).toBe(Date.parse("2026-12-01T08:00:00Z"));
    expect(parseUtc("2026-12-01T10:00:00Z")).toBe(Date.parse("2026-12-01T10:00:00Z"));
  });
});

describe("ApprovalCard", () => {
  it("shows the details and confirms, disabled while pending", async () => {
    let release: (v: client.ApprovalDecision) => void = () => undefined;
    const approve = vi.spyOn(client, "approveApproval").mockReturnValue(new Promise((r) => { release = r; }));
    const done = vi.fn();
    render(<ApprovalCard info={info()} onDecided={done} />);
    expect(screen.getByText("Buy AeroBook 14 Laptop")).toBeInTheDocument();
    expect(screen.getByText("28,999.00 EGP")).toBeInTheDocument();
    expect(screen.getByText("500.00 EGP")).toBeInTheDocument();
    expect(screen.getByText("You confirm it")).toBeInTheDocument();
    expect(screen.getByRole("timer")).toHaveTextContent("Expires in 10:0");
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(approve).toHaveBeenCalledWith("ap1");
    expect(screen.getByRole("button", { name: "Confirming…" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Decline" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Confirming…" }));
    expect(approve).toHaveBeenCalledTimes(1);
    release({ status: "approved" });
    expect(await screen.findByText(/Confirmed\./)).toBeInTheDocument();
    expect(done).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();
  });

  it("declines", async () => {
    const decline = vi.spyOn(client, "declineApproval").mockResolvedValue({ status: "declined" });
    render(<ApprovalCard info={info({ expiresAt: undefined, amount: undefined, summary: "" })} />);
    expect(screen.getByText("Requested action")).toBeInTheDocument();
    expect(screen.queryByRole("timer")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Decline" }));
    expect(decline).toHaveBeenCalledWith("ap1");
    expect(await screen.findByText("Declined. Nothing was done.")).toBeInTheDocument();
  });

  it("handles already decided, forbidden, a changed price and network errors", async () => {
    const approve = vi.spyOn(client, "approveApproval");
    approve.mockRejectedValueOnce(new client.ApiError("Not pending.", 409));
    const done = vi.fn();
    const a = render(<ApprovalCard info={info()} onDecided={done} />);
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByText(/This request was already decided\. Not pending\./)).toBeInTheDocument();
    expect(done).toHaveBeenCalled();
    a.unmount();

    approve.mockRejectedValueOnce(new client.ApiError("You cannot decide this approval.", 403));
    const b = render(<ApprovalCard info={info()} />);
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByText("You are not allowed to decide this request.")).toBeInTheDocument();
    b.unmount();

    approve.mockRejectedValueOnce(new client.ApiError("The amount changed since the request. Ask again to see the new price.", 409));
    const c = render(<ApprovalCard info={info()} />);
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByText(/no longer valid.*The amount changed/)).toBeInTheDocument();
    c.unmount();

    approve.mockRejectedValueOnce(new Error("offline"));
    render(<ApprovalCard info={info()} />);
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach the server");
    expect(screen.getByRole("button", { name: "Confirm" })).toBeEnabled();
  });

  it("shows a failed run", async () => {
    vi.spyOn(client, "approveApproval").mockResolvedValue({ status: "failed" });
    render(<ApprovalCard info={info()} />);
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByText("It could not be done.")).toBeInTheDocument();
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

  it("waits for staff on staff_approval and never offers Confirm to the requester", async () => {
    list.mockResolvedValue({ items: [live({ mode: "staff_approval", can_act: false, acts_as: "requester" })] });
    render(<ApprovalCard info={info({ mode: "staff_approval" })} />);
    expect(screen.getByText(/Waiting for a staff member/)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.getByText("A staff member approves it")).toBeInTheDocument();
  });

  it("uses can_act from the server, not the mode: a staff approver sees Approve", async () => {
    list.mockResolvedValue({ items: [live({ mode: "staff_approval", can_act: true, acts_as: "approver", mine: false })] });
    render(<ApprovalCard info={info({ mode: "staff_approval" })} />);
    expect(await screen.findByRole("button", { name: "Approve" })).toBeInTheDocument();
    expect(screen.getByText("Approving runs the action right away.")).toBeInTheDocument();
  });

  it("walks confirm_staff: confirm, wait for staff, then the result", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    const approve = vi.spyOn(client, "approveApproval").mockResolvedValue({ status: "confirmed", awaiting: "staff_approval" });
    const done = vi.fn();
    list.mockResolvedValue({ items: [live({ mode: "confirm_staff" })] });
    render(<ApprovalCard info={info({ mode: "confirm_staff" })} onDecided={done} />);
    expect(screen.getByText(/Step 1 of 2/)).toBeInTheDocument();
    const user = userEvent.setup({ advanceTimers: (ms) => vi.advanceTimersByTime(ms) });
    list.mockResolvedValue({ items: [live({ mode: "confirm_staff", status: "confirmed", can_act: false })] });
    await user.click(screen.getByRole("button", { name: "Confirm" }));
    expect(approve).toHaveBeenCalledWith("ap1");
    expect(await screen.findByText(/Confirmed\. Waiting for a staff member/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();
    expect(done).not.toHaveBeenCalled();
    list.mockResolvedValue({ items: [live({ mode: "confirm_staff", status: "approved", can_act: false })] });
    await act(async () => { await vi.advanceTimersByTimeAsync(4500); });
    expect(await screen.findByText(/Confirmed\. The result/)).toBeInTheDocument();
    expect(done).toHaveBeenCalledTimes(1);
  });

  it("shows the real status of a request that was already decided", async () => {
    list.mockResolvedValue({ items: [live({ status: "declined", can_act: false })] });
    const done = vi.fn();
    render(<ApprovalCard info={info()} onDecided={done} />);
    expect(await screen.findByText("Declined. Nothing was done.")).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(done).not.toHaveBeenCalled();
  });

  it("maps server statuses", async () => {
    for (const [status, text] of [["failed", /could not be done/], ["invalid", /no longer valid/], ["cancelled", /was cancelled/], ["expired", /has expired/]] as const) {
      list.mockResolvedValue({ items: [live({ status, can_act: false })] });
      const r = render(<ApprovalCard info={info()} />);
      expect(await screen.findByText(text)).toBeInTheDocument();
      r.unmount();
    }
  });

  it("ignores a failed or empty approvals read", async () => {
    list.mockRejectedValue(new Error("x"));
    render(<ApprovalCard info={info()} />);
    await waitFor(() => expect(list).toHaveBeenCalled());
    expect(screen.getByRole("button", { name: "Confirm" })).toBeInTheDocument();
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
      { tool: "place_order", ok: true, data: { status: "approval_required", approval_id: "ap9", summary: "Order 2 laptops", amount: 900, currency: "EGP", mode: "confirm", expires_at: future() } },
      { tool: "place_order", ok: true, data: { status: "approval_required" } },
    ]} />);
    expect(screen.getByText("Order 2 laptops")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(done).toHaveBeenCalled());
  });
});
