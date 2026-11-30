import { describe, expect, it } from "vitest";

import { GATED, HANDOFFS, TRACE } from "../test/traceFixtures";
import { approvalIdOf, digest, gap, isApprovalRequired, isHandoff, kindName, localSummary, mergeHandoff, modelsFrom, roleName } from "./trace";
import { traceText } from "./traceText";

describe("trace helpers", () => {
  it("names roles and kinds in both languages, with a fallback", () => {
    expect(roleName("tool_user", "en")).toBe("Tool user");
    expect(roleName("reviewer", "ar")).toBe("المراجع");
    expect(roleName("new_role", "en")).toBe("new role");
    expect(kindName("revision_request", "ar")).toBe("إعادة للتعديل");
    expect(kindName("odd_kind", "en")).toBe("odd kind");
  });

  it("keeps the API summary in English and builds Arabic by kind and role", () => {
    expect(localSummary(HANDOFFS[0], "en")).toBe("Look up order ORD-1");
    expect(localSummary({ ...HANDOFFS[0], summary: "" }, "en")).toBe("Tool request");
    const ar = (i: number) => localSummary(HANDOFFS[i], "ar");
    expect(ar(0)).toContain("my_orders");
    expect(ar(1)).toContain("نتيجة");
    expect(ar(2)).toContain("مسودة");
    expect(ar(3)).toContain("للتعديل");
    expect(ar(5)).toContain("اعتمد");
    expect(ar(6)).toContain("النهائية");
    expect(localSummary(GATED, "ar")).toContain("موافقة");
    expect(localSummary({ ...GATED, payload: { policy: "approval_required" } }, "ar")).toContain("موافقة");
    const kinds = ["plan", "tool_request", "tool_result", "evidence_request", "evidence", "draft", "unknown"];
    for (const kind of kinds) expect(localSummary({ ...HANDOFFS[0], kind, payload: null }, "ar").length).toBeGreaterThan(3);
  });

  it("detects approval gates", () => {
    expect(isApprovalRequired(GATED)).toBe(true);
    expect(isApprovalRequired(HANDOFFS[1])).toBe(false);
    expect(approvalIdOf(GATED)).toBe("ap1");
    expect(approvalIdOf(HANDOFFS[0])).toBe("");
  });

  it("merges live handoffs by sequence, ignoring duplicates and order", () => {
    let list = mergeHandoff([], HANDOFFS[1]);
    list = mergeHandoff(list, HANDOFFS[0]);
    list = mergeHandoff(list, { ...HANDOFFS[0], summary: "changed" });
    expect(list.map((x) => x.sequence)).toEqual([1, 2]);
    expect(list[0].summary).toBe("changed");
  });

  it("validates handoff payloads", () => {
    expect(isHandoff({ ...HANDOFFS[0] } as never)).toBe(true);
    expect(isHandoff({ kind: "plan" })).toBe(false);
  });

  it("digests the API summary or derives one", () => {
    expect(digest([], TRACE.summary)).toEqual({ count: 7, rounds: 2, approved: true, sentBack: 1, approvalRequired: false });
    expect(digest(HANDOFFS)).toEqual({ count: 7, rounds: 2, approved: true, sentBack: 1, approvalRequired: false });
    expect(digest([GATED]).approvalRequired).toBe(true);
    expect(digest([{ ...HANDOFFS[0], round: 0 }])).toMatchObject({ rounds: 0, approved: false });
  });

  it("collects models per role, the trace roles winning", () => {
    expect(modelsFrom(undefined, HANDOFFS).analyst).toBe("llama-3.3-70b:free");
    expect(modelsFrom(TRACE.roles, HANDOFFS).reviewer).toBe("gemma-3:free");
    expect(modelsFrom(TRACE.roles, []).retriever).toBeUndefined();
  });

  it("formats the time between handoffs", () => {
    expect(gap(undefined, HANDOFFS[0])).toBe("");
    expect(gap(HANDOFFS[0], HANDOFFS[1])).toBe("+400ms");
    expect(gap(HANDOFFS[1], HANDOFFS[2])).toBe("+2.1s");
    expect(gap(HANDOFFS[2], HANDOFFS[3])).toBe("+12s");
    expect(gap({ ...HANDOFFS[0], created_at: "2026-12-01T10:00:00" }, { ...HANDOFFS[1], created_at: "2026-12-01T10:00:01+00:00" })).toBe("+1.0s");
    expect(gap({ ...HANDOFFS[0], created_at: "nope" }, HANDOFFS[1])).toBe("");
  });

  it("formats trace text", () => {
    expect(traceText("en", "hN", { n: 3 })).toBe("3 handoffs");
    expect(traceText("ar", "round", { n: 2 })).toContain("2");
    expect(traceText("en", "round")).toBe("Round ");
  });
});
