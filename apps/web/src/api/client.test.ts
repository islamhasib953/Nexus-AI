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
