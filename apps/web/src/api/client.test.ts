import { afterEach, describe, expect, it, vi } from "vitest";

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
