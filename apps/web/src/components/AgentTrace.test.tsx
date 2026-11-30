import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as client from "../api/client";
import { LangProvider } from "../lib/i18n";
import { GATED, HANDOFFS, TRACE } from "../test/traceFixtures";
import { clearTraceCache, SavedTrace, statusWord, summaryLine, TraceView } from "./AgentTrace";

const t = (k: string, v?: Record<string, string | number>) => `${k}${v ? JSON.stringify(v) : ""}`;
const wrap = (node: React.ReactNode, lang = "en") => { localStorage.setItem("nexus_lang", lang); return render(<LangProvider>{node}</LangProvider>); };

describe("summary line", () => {
  const d = { count: 7, rounds: 2, approved: true, sentBack: 1, approvalRequired: false };
  it("reads like the spec", () => {
    expect(summaryLine(d, "completed", (k, v) => ({ sep: ", ", hN: `${v?.n} handoffs`, rN: `${v?.n} rounds`, sApproved: "approved" } as Record<string, string>)[k] ?? k)).toBe("7 handoffs, 2 rounds, approved");
  });
  it("covers singular, empty rounds and every status", () => {
    expect(summaryLine({ ...d, count: 1, rounds: 1 }, "completed", t)).toBe("h1sepr1sepsApproved");
    expect(summaryLine({ ...d, rounds: 0 }, "completed", t)).toBe('hN{"n":7}sepsApproved');
    expect(statusWord(d, "running", t)).toBe("sRunning");
    expect(statusWord({ ...d, approvalRequired: true }, "queued", t)).toBe("sGate");
    expect(statusWord(d, "failed", t)).toBe("sFailed");
    expect(statusWord(d, "cancelled", t)).toBe("sCancelled");
    expect(statusWord({ ...d, approved: false, approvalRequired: true }, "completed", t)).toBe("sGate");
    expect(statusWord({ ...d, approved: false }, "completed", t)).toBe("sOpen");
  });
});

describe("TraceView", () => {
  beforeEach(() => localStorage.clear());

  it("is collapsed with a compact summary, then lists roles, models, rounds, timing and send-backs", async () => {
    const { container } = wrap(<TraceView handoffs={HANDOFFS} roles={TRACE.roles} summary={TRACE.summary} status="completed" />);
    expect(screen.getByText("7 handoffs, 2 rounds, approved")).toBeInTheDocument();
    expect(container.querySelector("details")).not.toHaveAttribute("open");
    await userEvent.click(screen.getByText("Agent trace"));
    expect(container.querySelector("details")).toHaveAttribute("open");
    expect(screen.getByText("qwen3:free")).toBeInTheDocument();
    expect(screen.getByText("no model")).toBeInTheDocument();
    expect(screen.getByText("Round 1")).toBeInTheDocument();
    expect(screen.getByText("Round 2")).toBeInTheDocument();
    expect(screen.getByText("+12s")).toBeInTheDocument();
    expect(screen.getByText("1 sent back")).toBeInTheDocument();
    const back = container.querySelector('[data-kind="revision_request"]') as HTMLElement;
    expect(back).toHaveClass("trace__row--back");
    expect(within(back).getByText("Sent back for changes")).toBeInTheDocument();
    expect(within(back).getByText("Missing delivery date")).toBeInTheDocument();
    expect(container.querySelectorAll(".trace__row")).toHaveLength(7);
    // guard and user are part of this run, so they appear in the cast
    expect(container.querySelectorAll(".cast")).toHaveLength(7);
  });

  it("shows only the five roles when guard and user are not involved, and marks live runs", () => {
    const { container } = wrap(<TraceView handoffs={[HANDOFFS[0]]} live status="running" defaultOpen />);
    expect(container.querySelectorAll(".cast")).toHaveLength(5);
    expect(container.querySelector(".trace--live")).toBeInTheDocument();
    expect(container.querySelector(".trace__now")).toHaveTextContent("Analyst → Tool user");
    expect(screen.getByText("1 handoff, 1 round, in progress")).toBeInTheDocument();
  });

  it("renders Arabic with RTL arrows and localized summaries", () => {
    const { container } = wrap(<TraceView handoffs={HANDOFFS} roles={TRACE.roles} summary={TRACE.summary} status="completed" defaultOpen live />, "ar");
    expect(screen.getByText("7 تسليمات، 2 جولات، تم الاعتماد")).toBeInTheDocument();
    expect(screen.getByText("الجولة 2")).toBeInTheDocument();
    expect(container.querySelector(".trace__route i")).toHaveTextContent("←");
    expect(container.querySelector(".trace__now")).toHaveTextContent("الحارس ← أنت");
    expect(screen.getByText("المراجع أعاد المسودة إلى المجيب للتعديل")).toBeInTheDocument();
  });

  it("links an approval_required result to the approval card in the same message", async () => {
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    const { container } = wrap(
      <article><TraceView handoffs={[GATED]} status="completed" defaultOpen /><section className="card card--approval">card</section></article>,
    );
    expect(screen.getAllByText("Approval needed").length).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("button", { name: "Go to approval" }));
    expect(scroll).toHaveBeenCalled();
    expect(container.querySelector(".card--approval")).toHaveClass("trace-pulse");
    Element.prototype.scrollIntoView = () => undefined;
  });

  it("does nothing when no approval card is on screen, and hides the link without an approval id", async () => {
    wrap(<TraceView handoffs={[GATED, { ...GATED, sequence: 9, payload: { policy: "approval_required" } }]} defaultOpen />);
    const buttons = screen.getAllByRole("button", { name: "Go to approval" });
    expect(buttons).toHaveLength(1);
    await userEvent.click(buttons[0]);
  });
});

describe("SavedTrace", () => {
  beforeEach(() => { clearTraceCache(); vi.restoreAllMocks(); localStorage.clear(); });

  it("loads the saved trace once and caches it", async () => {
    const spy = vi.spyOn(client, "getRunTrace").mockResolvedValue(TRACE);
    const first = wrap(<SavedTrace runId="r1" />);
    expect(screen.getByText("Loading trace…")).toBeInTheDocument();
    expect(await screen.findByText("7 handoffs, 2 rounds, approved")).toBeInTheDocument();
    first.unmount();
    wrap(<SavedTrace runId="r1" />);
    expect(screen.getByText("7 handoffs, 2 rounds, approved")).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(1);
  });

  it("renders nothing for old runs (no handoffs) and for 404", async () => {
    const spy = vi.spyOn(client, "getRunTrace").mockResolvedValueOnce({ ...TRACE, handoffs: [] });
    const a = wrap(<SavedTrace runId="old" />);
    await waitFor(() => expect(a.container.textContent).toBe(""));
    spy.mockRejectedValueOnce(new client.ApiError("nope", 404));
    const b = wrap(<SavedTrace runId="gone" />);
    await waitFor(() => expect(b.container.textContent).toBe(""));
  });

  it("offers a retry after an error", async () => {
    const spy = vi.spyOn(client, "getRunTrace").mockRejectedValueOnce(new Error("boom")).mockResolvedValueOnce(TRACE);
    wrap(<SavedTrace runId="r9" />);
    await userEvent.click(await screen.findByRole("button", { name: "Retry" }));
    expect(await screen.findByText("7 handoffs, 2 rounds, approved")).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(2);
  });
});
