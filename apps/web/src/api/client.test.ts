import { afterEach, describe, expect, it, vi } from "vitest";

import * as client from "./client";
import { clearAccessToken, getAccount, login, setAccessToken } from "./client";

describe("API client", () => {
  afterEach(() => { vi.unstubAllGlobals(); clearAccessToken(); });

  it("logs in without a bearer token", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ access_token: "t" }) });
    vi.stubGlobal("fetch", fetchMock);
    await expect(login("a@b.co", "pw")).resolves.toEqual({ access_token: "t" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://localhost:8000/api/v1/auth/login");
    expect(init.method).toBe("POST");
    expect(init.headers.Authorization).toBeUndefined();
  });

  it("sends the bearer token to protected routes", async () => {
    setAccessToken("signed-token");
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ user_id: "u1" }) });
    vi.stubGlobal("fetch", fetchMock);
    await expect(getAccount()).resolves.toMatchObject({ user_id: "u1" });
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe("Bearer signed-token");
  });

  it("surfaces the server error message", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: false, status: 401, json: async () => ({ error: { message: "Incorrect email or password." } }) });
    vi.stubGlobal("fetch", fetchMock);
    await expect(login("a@b.co", "bad")).rejects.toThrow("Incorrect email or password.");
  });
});

import { adminAddKnowledge, adminUploadKnowledge, createConversation, deleteConversation, hasToken, listConversations, streamRun, uploadMyFile } from "./client";

describe("API client extras", () => {
  afterEach(() => { vi.unstubAllGlobals(); clearAccessToken(); });
  const ok = (body: unknown = {}, status = 200) => vi.fn().mockResolvedValue({ ok: true, status, json: async () => body });

  it("handles 204 and detail errors and unparseable error bodies", async () => {
    vi.stubGlobal("fetch", ok(undefined, 204));
    await expect(deleteConversation("c1")).resolves.toBeUndefined();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 422, json: async () => ({ detail: "Bad input" }) }));
    await expect(listConversations()).rejects.toThrow("Bad input");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 500, json: async () => { throw new Error("no json"); } }));
    await expect(listConversations()).rejects.toThrow("Request failed (500)");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 400, json: async () => ({ detail: [1] }) }));
    await expect(listConversations()).rejects.toThrow("Request failed (400)");
  });

  it("tracks the token and posts JSON and forms", async () => {
    setAccessToken("x");
    expect(hasToken()).toBe(true);
    const f = ok({});
    vi.stubGlobal("fetch", f);
    await createConversation();
    expect(JSON.parse(f.mock.calls[0][1].body)).toEqual({ title: "New conversation" });
    await uploadMyFile(new File(["a"], "a.txt"), "c1");
    await uploadMyFile(new File(["a"], "a.txt"));
    await adminUploadKnowledge("company_kb", new File(["a"], "a.txt"));
    await adminAddKnowledge("company_kb", "t", "c");
    const form = f.mock.calls[1][1].body as FormData;
    expect(form.get("conversation_id")).toBe("c1");
    expect((f.mock.calls[2][1].body as FormData).has("conversation_id")).toBe(false);
  });

  it("parses SSE records across chunk boundaries", async () => {
    setAccessToken("x");
    const enc = new TextEncoder();
    const chunks = ["event: agent_step\ndata: {\"a\":1}\n\nevent: message_de", "lta\ndata: {\"delta\":\"hi\"}\n\ndata: {\"b\":2}\n\nevent: ping\n\n"];
    let i = 0;
    const reader = { read: async () => (i < chunks.length ? { done: false, value: enc.encode(chunks[i++]) } : { done: true, value: undefined }) };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, body: { getReader: () => reader } }));
    const seen: [string, unknown][] = [];
    await streamRun({ id: "r", conversation_id: "c", status: "q", events_url: "/e" }, (t, d) => seen.push([t, d]));
    expect(seen).toEqual([["agent_step", { a: 1 }], ["message_delta", { delta: "hi" }], ["message", { b: 2 }]]);
  });

  it("fails when the stream cannot open", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, body: null }));
    await expect(streamRun({ id: "r", conversation_id: "c", status: "q", events_url: "/e" }, () => undefined)).rejects.toThrow("Unable to open");
  });
});

describe("approval and policy calls", () => {
  const ok = (body: unknown) => { const f = vi.spyOn(globalThis, "fetch"); f.mockReset(); return f.mockImplementation(async () => new Response(JSON.stringify(body), { status: 200 })); };
  it("posts approve and decline without a body and lists approvals", async () => {
    const f = ok({ status: "approved" });
    await client.approveApproval("a/1");
    expect(f.mock.calls[0][0]).toContain("/api/v1/approvals/a%2F1/approve");
    expect(f.mock.calls[0][1]).toMatchObject({ method: "POST" });
    expect(f.mock.calls[0][1]?.body).toBeUndefined();
    await client.declineApproval("a1");
    expect(f.mock.calls[1][0]).toContain("/approvals/a1/decline");
    await client.listApprovals();
    expect(f.mock.calls[2][0]).toContain("/api/v1/approvals");
  });
  it("reads the policy document and sends rules and settings with PUT", async () => {
    const rule = { id: "r1", action: "x", roles: ["*"], currency: "EGP", threshold: 1, mode: "confirm" as const, approver_roles: [], allow_self_approval: false, enabled: true, description: "", future_field: 7 };
    ok({ rules: [rule], settings: { egp_per_usd: 50 }, actions: [{ action: "x" }], modes: ["auto"] });
    expect(await client.getPolicy()).toMatchObject({ rules: [rule], settings: { egp_per_usd: 50 }, actions: [{ action: "x" }] });
    ok([rule]);
    expect(await client.getPolicy()).toEqual({ rules: [rule], settings: {} });
    ok({});
    expect(await client.getPolicy()).toEqual({ rules: [], settings: {} });
    const f = ok({ rules: [rule], settings: { egp_per_usd: 55 } });
    await client.putPolicy([rule], { egp_per_usd: 55 });
    expect(f.mock.calls[0][1]).toMatchObject({ method: "PUT", body: JSON.stringify({ rules: [rule], settings: { egp_per_usd: 55 } }) });
  });
  it("returns the 202 approval_required body from a gated PUT", async () => {
    const body = { status: "approval_required", approval_id: "ap1", mode: "confirm_staff", summary: "policy edit" };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify(body), { status: 202 }));
    const res = await client.putPolicy([], {});
    expect(client.isApprovalRequired(res)).toBe(true);
    expect(client.isApprovalRequired({ status: "approval_required" })).toBe(false);
    expect(client.isApprovalRequired(null)).toBe(false);
    expect(client.isApprovalRequired({ status: "ok", approval_id: "x" })).toBe(false);
  });
  it("turns 422, object and string details into readable text", () => {
    expect(client.errorText({ detail: "approver_roles must be staff roles." }, 422)).toBe("approver_roles must be staff roles.");
    expect(client.errorText({ detail: [{ loc: ["body", "rules", 0, "mode"], msg: "Field required" }, "plain"] }, 422)).toBe("rules.0.mode: Field required; plain");
    expect(client.errorText({ detail: [{ msg: "bad" }] }, 422)).toBe("bad");
    expect(client.errorText({ detail: { status: "invalid", reason: "The amount changed." } }, 409)).toBe("The amount changed.");
    expect(client.errorText({ detail: [] }, 500)).toBe("Request failed (500)");
    expect(client.errorText({ detail: { status: "x" } }, 409)).toBe("Request failed (409)");
    expect(client.errorText(null, 502)).toBe("Request failed (502)");
  });
  it("throws ApiError with the status", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ detail: "Approval is expired or not pending." }), { status: 409 }));
    await expect(client.approveApproval("a")).rejects.toMatchObject({ status: 409, message: "Approval is expired or not pending." });
  });
});
