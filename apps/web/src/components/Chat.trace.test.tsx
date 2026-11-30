import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as client from "../api/client";
import { customer, detail } from "../test/fixtures";
import { GATED, HANDOFFS, TRACE } from "../test/traceFixtures";
import { clearTraceCache } from "./AgentTrace";
import Chat from "./Chat";

const history = [
  { id: "m1", role: "user" as const, content: "Where is my order?", created_at: "" },
  { id: "m2", role: "assistant" as const, content: "It shipped.", created_at: "", run_id: "r1" },
  { id: "m3", role: "assistant" as const, content: "Older answer.", created_at: "", meta: { run_id: "r-old" } },
  { id: "m4", role: "assistant" as const, content: "No run id.", created_at: "" },
];
const setup = (conversation = detail("c1", "Order help", history)) => {
  const props = { account: customer, conversation, onChanged: vi.fn(), onReload: vi.fn().mockResolvedValue(undefined) };
  render(<Chat {...props} />);
  return props;
};

describe("Chat agent trace", () => {
  beforeEach(() => { vi.restoreAllMocks(); clearTraceCache(); localStorage.clear(); vi.spyOn(client, "listMyFiles").mockResolvedValue({ items: [] }); });

  it("loads history traces by run id (message field or meta), skipping messages without one", async () => {
    const spy = vi.spyOn(client, "getRunTrace").mockImplementation(async (id) => (id === "r1" ? TRACE : { ...TRACE, run_id: id, handoffs: [] }));
    setup();
    expect(await screen.findByText("7 handoffs, 2 rounds, approved")).toBeInTheDocument();
    await waitFor(() => expect(spy).toHaveBeenCalledTimes(2));
    expect(spy).toHaveBeenCalledWith("r1");
    expect(spy).toHaveBeenCalledWith("r-old");
  });

  it("animates handoffs from the stream, then falls back to the saved trace", async () => {
    let finish: () => void = () => undefined;
    vi.spyOn(client, "createRun").mockResolvedValue({ id: "r2", conversation_id: "c1", status: "queued", events_url: "/e" });
    vi.spyOn(client, "streamRun").mockImplementation((_r, on) => new Promise<void>((res) => {
      on("handoff", { ...HANDOFFS[1] });
      on("handoff", { ...HANDOFFS[0] });
      on("handoff", { ...GATED });
      on("handoff", { bogus: true });
      on("message_delta", { delta: "Done." });
      finish = res;
    }));
    const spy = vi.spyOn(client, "getRunTrace").mockResolvedValue({ ...TRACE, run_id: "r2" });
    setup(detail());
    await userEvent.type(screen.getByLabelText("Message"), "refund{Enter}");
    expect(await screen.findByText(/3 handoffs, 1 round, approval needed/)).toBeInTheDocument();
    expect(spy).not.toHaveBeenCalled();
    finish();
    await waitFor(() => expect(screen.getByRole("button", { name: "Send" })).toBeInTheDocument());
  });

  it("shows no trace panel for a run without handoffs", async () => {
    vi.spyOn(client, "createRun").mockResolvedValue({ id: "r3", conversation_id: "c1", status: "queued", events_url: "/e" });
    vi.spyOn(client, "streamRun").mockImplementation(async (_r, on) => { on("message_delta", { delta: "Hi" }); });
    setup(detail());
    await userEvent.type(screen.getByLabelText("Message"), "hi{Enter}");
    await waitFor(() => expect(client.streamRun).toHaveBeenCalled());
    expect(screen.queryByText("Agent trace")).not.toBeInTheDocument();
  });
});
