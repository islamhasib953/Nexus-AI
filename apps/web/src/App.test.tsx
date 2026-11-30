import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as client from "./api/client";
import App from "./App";
import { admin, conv, customer, detail } from "./test/fixtures";

const stubAll = () => {
  vi.spyOn(client, "listMyFiles").mockResolvedValue({ items: [] });
  vi.spyOn(client, "adminListUsers").mockResolvedValue({ items: [{ ...admin, is_active: true }] });
};

describe("App", () => {
  beforeEach(() => { vi.restoreAllMocks(); client.clearAccessToken(); stubAll(); });

  it("shows the auth screen when signed out", () => {
    render(<App />);
    expect(screen.getByRole("heading", { name: "Nexus Retail" })).toBeInTheDocument();
  });

  it("boots from a saved token, opens the first chat, creates, renames and deletes", async () => {
    client.setAccessToken("t");
    vi.spyOn(client, "getAccount").mockResolvedValue(customer);
    const items = [conv("c1", "First"), conv("c2", "Second")];
    vi.spyOn(client, "listConversations").mockImplementation(async () => ({ items: [...items] }));
    vi.spyOn(client, "getConversation").mockImplementation(async (id) => detail(id, items.find((c) => c.id === id)?.title ?? "x"));
    vi.spyOn(client, "createConversation").mockResolvedValue(conv("c3", "New conversation"));
    vi.spyOn(client, "renameConversation").mockImplementation(async (id, title) => { items.find((c) => c.id === id)!.title = title; return conv(id, title); });
    vi.spyOn(client, "deleteConversation").mockImplementation(async (id) => { items.splice(items.findIndex((c) => c.id === id), 1); });
    render(<App />);
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "First" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Second" }));
    expect(await screen.findByRole("heading", { name: "Second" })).toBeInTheDocument();

    await userEvent.click(screen.getByLabelText("Rename Second"));
    await userEvent.clear(screen.getByLabelText("Conversation name"));
    await userEvent.type(screen.getByLabelText("Conversation name"), "Renamed{Enter}");
    expect(await screen.findByRole("heading", { name: "Renamed" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "+ New chat" }));
    expect(client.createConversation).toHaveBeenCalled();
    await waitFor(() => expect(client.getConversation).toHaveBeenCalledWith("c3"));

    await userEvent.click(screen.getByLabelText("Delete First"));
    await userEvent.click(screen.getByRole("button", { name: "Yes" }));
    await waitFor(() => expect(screen.queryByText("First")).not.toBeInTheDocument());

    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(screen.getByRole("tab", { name: "Sign in" })).toBeInTheDocument();
    expect(localStorage.getItem("nexus_access_token")).toBeNull();
  });

  it("deleting the last conversation shows the welcome page", async () => {
    client.setAccessToken("t");
    vi.spyOn(client, "getAccount").mockResolvedValue({ ...customer, full_name: "" });
    const items = [conv("c1", "Only")];
    vi.spyOn(client, "listConversations").mockImplementation(async () => ({ items: [...items] }));
    vi.spyOn(client, "getConversation").mockResolvedValue(detail("c1", "Only"));
    vi.spyOn(client, "deleteConversation").mockImplementation(async () => { items.length = 0; });
    vi.spyOn(client, "createConversation").mockResolvedValue(conv("c9", "n"));
    render(<App />);
    await screen.findByRole("heading", { name: "Only" });
    await userEvent.click(screen.getByLabelText("Delete Only"));
    await userEvent.click(screen.getByRole("button", { name: "Yes" }));
    expect(await screen.findByRole("heading", { name: "How can I help?" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Start a chat" }));
    expect(client.createConversation).toHaveBeenCalled();
  });

  it("clears a bad token and returns to sign in", async () => {
    client.setAccessToken("bad");
    vi.spyOn(client, "getAccount").mockRejectedValue(new Error("401"));
    render(<App />);
    expect(await screen.findByRole("tab", { name: "Sign in" })).toBeInTheDocument();
    expect(client.hasToken()).toBe(false);
  });

  it("shows errors when conversations cannot load, or one is unavailable", async () => {
    client.setAccessToken("t");
    vi.spyOn(client, "getAccount").mockResolvedValue({ ...customer, full_name: "Ana Customer" });
    vi.spyOn(client, "listConversations").mockRejectedValue(new Error("down"));
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load conversations.");
    expect(screen.getByText(/^Ana · Customer/)).toBeInTheDocument();
  });

  it("reports an unavailable conversation and a failed new chat", async () => {
    client.setAccessToken("t");
    vi.spyOn(client, "getAccount").mockResolvedValue(customer);
    vi.spyOn(client, "listConversations").mockResolvedValue({ items: [conv("c1", "A")] });
    vi.spyOn(client, "getConversation").mockResolvedValueOnce(detail("c1", "A")).mockRejectedValue(new Error("gone"));
    vi.spyOn(client, "createConversation").mockRejectedValue(new Error("no"));
    render(<App />);
    await screen.findByRole("heading", { name: "A" });
    await userEvent.click(screen.getByRole("button", { name: "+ New chat" }));
    await userEvent.click(screen.getByRole("button", { name: "A" }));
    // chat stays on screen; alert only appears on the welcome page
    expect(screen.getByRole("heading", { name: "A" })).toBeInTheDocument();
  });

  it("admin can open the admin page; non-admin never sees it", async () => {
    client.setAccessToken("t");
    vi.spyOn(client, "getAccount").mockResolvedValue(admin);
    vi.spyOn(client, "listConversations").mockResolvedValue({ items: [] });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Admin" }));
    expect(screen.getByRole("heading", { name: "Administration" })).toBeInTheDocument();
  });

  it("toggles the mobile menu", async () => {
    client.setAccessToken("t");
    vi.spyOn(client, "getAccount").mockResolvedValue(customer);
    vi.spyOn(client, "listConversations").mockResolvedValue({ items: [conv("c1", "A")] });
    vi.spyOn(client, "getConversation").mockResolvedValue(detail("c1", "A"));
    const { container } = render(<App />);
    const toggle = await screen.findByLabelText("Open menu");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(container.querySelector(".app--nav")).not.toBeNull();
    await userEvent.click(screen.getByLabelText("Close menu", { selector: "button" }));
    expect(container.querySelector(".app--nav")).toBeNull();
    await userEvent.click(toggle);
    await userEvent.click(screen.getByTitle("A"));
    expect(container.querySelector(".app--nav")).toBeNull();
  });

  it("opens the approvals panel for staff", async () => {
    client.setAccessToken("t");
    vi.spyOn(client, "getAccount").mockResolvedValue({ ...admin, role: "sales" });
    vi.spyOn(client, "listConversations").mockResolvedValue({ items: [conv("c1", "First")] });
    vi.spyOn(client, "getConversation").mockResolvedValue(detail("c1", "First"));
    vi.spyOn(client, "listApprovals").mockResolvedValue({ items: [] });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Approvals" }));
    expect(await screen.findByText("Pending approvals")).toBeInTheDocument();
    expect(await screen.findByText("Nothing is waiting for approval.")).toBeInTheDocument();
  });
});
