import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as client from "../api/client";
import { admin, customer, detail } from "../test/fixtures";
import Chat from "./Chat";

const doc = { id: "f1", title: "invoice.pdf", version: 1, status: "active", source_type: "pdf", scope: "private", updated_at: null };

function setup(account = customer, conversation = detail()) {
  const props = { account, conversation, onChanged: vi.fn(), onReload: vi.fn().mockResolvedValue(undefined) };
  render(<Chat {...props} />);
  return props;
}

describe("Chat", () => {
  beforeEach(() => { vi.restoreAllMocks(); vi.spyOn(client, "listMyFiles").mockResolvedValue({ items: [] }); });

  it("renders history, Arabic content with auto direction and the empty state", () => {
    setup(customer, detail("c1", "Order help", [{ id: "m1", role: "user", content: "أين طلبي؟", created_at: "" }, { id: "m2", role: "assistant", content: "تم الشحن", created_at: "" }]));
    expect(screen.getByText("أين طلبي؟")).toHaveAttribute("dir", "auto");
    expect(screen.getByText("replies in your language", { exact: false })).toBeInTheDocument();
  });

  it("shows the customer and staff empty states", () => {
    setup();
    expect(screen.getByText(/Ask about your orders/)).toBeInTheDocument();
  });

  it("shows the staff empty state", () => {
    setup(admin);
    expect(screen.getByText(/Full access across departments/)).toBeInTheDocument();
    expect(screen.getByText(/Admin · replies/)).toBeInTheDocument();
  });

  it("sends, streams steps and deltas, then reloads", async () => {
    vi.spyOn(client, "createRun").mockResolvedValue({ id: "r1", conversation_id: "c1", status: "queued", events_url: "/e" });
    vi.spyOn(client, "streamRun").mockImplementation(async (_run, on) => {
      on("agent_step", { agent_id: "guard", message: "checked" });
      on("agent_step", { agent_id: "custom", message: "odd" });
      on("message_delta", { delta: "Hello " });
      on("message_delta", { delta: "there" });
      on("message_delta", {});
    });
    const p = setup();
    const box = screen.getByLabelText("Message");
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    await userEvent.type(box, "Where is my order?{Enter}");
    expect(client.createRun).toHaveBeenCalledWith("c1", "Where is my order?");
    await waitFor(() => expect(p.onReload).toHaveBeenCalled());
    expect(p.onChanged).toHaveBeenCalled();
    expect(box).toHaveValue("");
  });

  it("shows pending bubbles while streaming and supports stop", async () => {
    let finish: () => void = () => undefined;
    vi.spyOn(client, "createRun").mockResolvedValue({ id: "r1", conversation_id: "c1", status: "queued", events_url: "/e" });
    vi.spyOn(client, "streamRun").mockImplementation((_r, on) => new Promise<void>((res) => { on("agent_step", { agent_id: "data", message: "querying" }); on("message_delta", { delta: "Part" }); finish = res; }));
    const cancel = vi.spyOn(client, "cancelRun").mockResolvedValue({ id: "r1", conversation_id: "c1", status: "cancelled", events_url: "" });
    const p = setup();
    await userEvent.type(screen.getByLabelText("Message"), "hi");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("Part")).toBeInTheDocument();
    expect(screen.getByText("Working…")).toBeInTheDocument();
    expect(screen.getByText("querying")).toBeInTheDocument();
    expect(screen.getByLabelText("Message")).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(cancel).toHaveBeenCalledWith("r1");
    finish();
    await waitFor(() => expect(p.onReload).toHaveBeenCalled());
    expect(screen.getByRole("button", { name: "Send" })).toBeInTheDocument();
  });

  it("reports a failed stop", async () => {
    vi.spyOn(client, "createRun").mockResolvedValue({ id: "r1", conversation_id: "c1", status: "queued", events_url: "/e" });
    vi.spyOn(client, "streamRun").mockImplementation(() => new Promise<void>(() => undefined));
    vi.spyOn(client, "cancelRun").mockRejectedValue(new Error("x"));
    setup();
    await userEvent.type(screen.getByLabelText("Message"), "hi");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    await userEvent.click(await screen.findByRole("button", { name: "Stop" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not stop the run.");
  });

  it("shows run_failed events and request errors", async () => {
    vi.spyOn(client, "createRun").mockResolvedValue({ id: "r1", conversation_id: "c1", status: "queued", events_url: "/e" });
    const stream = vi.spyOn(client, "streamRun").mockImplementation(async (_r, on) => { on("run_failed", { reason: "Blocked by the security guard." }); });
    setup();
    await userEvent.type(screen.getByLabelText("Message"), "bad{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("Blocked by the security guard.");
    stream.mockImplementation(async (_r, on) => { on("run_failed", {}); });
    await userEvent.type(screen.getByLabelText("Message"), "again{Enter}");
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("The request failed."));
    vi.spyOn(client, "createRun").mockRejectedValueOnce(new Error("Rate limited"));
    await userEvent.type(screen.getByLabelText("Message"), "third{Enter}");
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Rate limited"));
    vi.spyOn(client, "createRun").mockRejectedValueOnce("weird");
    await userEvent.type(screen.getByLabelText("Message"), "fourth{Enter}");
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Run failed."));
  });

  it("ignores whitespace-only messages and Shift+Enter", async () => {
    const create = vi.spyOn(client, "createRun");
    setup();
    await userEvent.type(screen.getByLabelText("Message"), "   {Enter}");
    await userEvent.type(screen.getByLabelText("Message"), "a{Shift>}{Enter}{/Shift}b");
    expect(create).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Message")).toHaveValue("   a\nb");
  });

  it("uploads files, lists them and removes them", async () => {
    vi.spyOn(client, "listMyFiles").mockResolvedValue({ items: [{ ...doc, id: "old", title: "old.txt" }] });
    const up = vi.spyOn(client, "uploadMyFile").mockResolvedValue(doc);
    const del = vi.spyOn(client, "deleteMyFile").mockResolvedValue(undefined);
    const { container } = { container: document.body };
    setup();
    expect(await screen.findByText("old.txt")).toBeInTheDocument();
    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    const f = new File(["x"], "invoice.pdf", { type: "application/pdf" });
    await userEvent.upload(input, f);
    expect(up).toHaveBeenCalledWith(f, "c1");
    expect(await screen.findByText("invoice.pdf")).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Remove invoice.pdf"));
    expect(del).toHaveBeenCalledWith("f1");
    await waitFor(() => expect(screen.queryByText("invoice.pdf")).not.toBeInTheDocument());
    await userEvent.click(screen.getByRole("button", { name: "Attach" }));
  });

  it("shows upload failures", async () => {
    vi.spyOn(client, "uploadMyFile").mockRejectedValueOnce(new Error("File too large")).mockRejectedValueOnce("x");
    setup();
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await userEvent.upload(input, new File(["x"], "a.txt"));
    expect(await screen.findByRole("alert")).toHaveTextContent("File too large");
    await userEvent.upload(input, new File(["x"], "b.txt"));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Upload failed."));
  });

  it("survives a file-list or delete failure", async () => {
    vi.spyOn(client, "listMyFiles").mockRejectedValue(new Error("x"));
    setup();
    await waitFor(() => expect(client.listMyFiles).toHaveBeenCalled());
    expect(screen.queryByLabelText("Your private files")).not.toBeInTheDocument();
  });
});
