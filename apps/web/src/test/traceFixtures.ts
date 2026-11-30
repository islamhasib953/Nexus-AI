import type { Handoff, RunTrace } from "../api/client";

const base = "2026-12-01T10:00:00Z";
const at = (s: number) => new Date(Date.parse(base) + s * 1000).toISOString();
const h = (sequence: number, round: number, from_role: string, to_role: string, kind: string, summary: string, s: number, extra: Partial<Handoff> = {}): Handoff =>
  ({ sequence, round, from_role, to_role, kind, summary, payload: {}, model: null, created_at: at(s), ...extra });

// analyst -> tool_user -> responder -> reviewer -> responder (sent back) -> reviewer -> guard -> user
export const HANDOFFS: Handoff[] = [
  h(1, 1, "analyst", "tool_user", "tool_request", "Look up order ORD-1", 0, { payload: { tool: "my_orders" }, model: "llama-3.3-70b:free" }),
  h(2, 1, "tool_user", "responder", "tool_result", "Order found", 0.4, { payload: { tool: "my_orders" } }),
  h(3, 1, "responder", "reviewer", "draft", "Draft answer", 2.5),
  h(4, 1, "reviewer", "responder", "revision_request", "Missing delivery date", 14),
  h(5, 2, "responder", "reviewer", "draft", "Revised draft", 15),
  h(6, 2, "reviewer", "guard", "approval", "Approved", 16),
  h(7, 2, "guard", "user", "final", "Final answer", 16.1),
];
export const GATED: Handoff = h(8, 1, "tool_user", "responder", "tool_result", "Refund needs approval", 3, { payload: { policy: "approval_required", approval_id: "ap1", tool: "refund" } });

export const TRACE: RunTrace = {
  run_id: "r1", status: "completed", engine: "collab",
  roles: [
    { role: "analyst", model: "llama-3.3-70b:free" }, { role: "retriever", model: null }, { role: "tool_user", model: "qwen3:free" },
    { role: "responder", model: "llama-3.3-70b:free" }, { role: "reviewer", model: "gemma-3:free" },
  ],
  handoffs: HANDOFFS,
  summary: { handoff_count: 7, rounds: 2, approved: true, sent_back: 1, approval_required: false },
};
