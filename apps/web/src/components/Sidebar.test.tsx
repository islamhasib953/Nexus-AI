import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { admin, conv, customer, sales } from "../test/fixtures";
import Sidebar from "./Sidebar";

const setup = (over: Partial<Parameters<typeof Sidebar>[0]> = {}) => {
  const props = { account: customer, items: [conv("c1", "Order help"), conv("c2", "مرحبا بالعالم")], activeId: "c1", page: "chat" as const, onPage: vi.fn(), onSelect: vi.fn(), onNew: vi.fn(), onRename: vi.fn(), onDelete: vi.fn(), onSignOut: vi.fn(), ...over };
  render(<Sidebar {...props} />);
  return props;
};

describe("Sidebar", () => {
  it("selects, creates and signs out", async () => {
    const p = setup();
    await userEvent.click(screen.getByText("Order help"));
    expect(p.onSelect).toHaveBeenCalledWith("c1");
    await userEvent.click(screen.getByRole("button", { name: "+ New chat" }));
    expect(p.onNew).toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(p.onSignOut).toHaveBeenCalled();
    expect(screen.queryByRole("navigation", { name: "Sections" })).not.toBeInTheDocument();
  });

  it("renames on Enter, trims, ignores blank and Escape", async () => {
    const p = setup();
    await userEvent.click(screen.getByLabelText("Rename Order help"));
    const input = screen.getByLabelText("Conversation name");
    await userEvent.clear(input);
    await userEvent.type(input, "  Refund  {Enter}");
    expect(p.onRename).toHaveBeenCalledWith("c1", "Refund");

    await userEvent.click(screen.getByLabelText("Rename Order help"));
    await userEvent.clear(screen.getByLabelText("Conversation name"));
    await userEvent.type(screen.getByLabelText("Conversation name"), "{Enter}");
    expect(p.onRename).toHaveBeenCalledTimes(1);

    await userEvent.click(screen.getByLabelText("Rename Order help"));
    await userEvent.type(screen.getByLabelText("Conversation name"), "zzz{Escape}");
    expect(p.onRename).toHaveBeenCalledTimes(1);
    expect(screen.queryByLabelText("Conversation name")).not.toBeInTheDocument();
  });

  it("renames on blur", async () => {
    const p = setup();
    await userEvent.click(screen.getByLabelText("Rename Order help"));
    await userEvent.type(screen.getByLabelText("Conversation name"), " 2");
    await userEvent.tab();
    expect(p.onRename).toHaveBeenCalledWith("c1", "Order help 2");
  });

  it("confirms before deleting and can cancel", async () => {
    const p = setup();
    await userEvent.click(screen.getByLabelText("Delete Order help"));
    await userEvent.click(screen.getByRole("button", { name: "No" }));
    expect(p.onDelete).not.toHaveBeenCalled();
    await userEvent.click(screen.getByLabelText("Delete Order help"));
    await userEvent.click(screen.getByRole("button", { name: "Yes" }));
    expect(p.onDelete).toHaveBeenCalledWith("c1");
  });

  it("shows loading and empty states and uses auto direction for Arabic titles", () => {
    setup({ items: [], loading: true });
    expect(screen.getByRole("status")).toHaveAccessibleName("Loading conversations…");
  });

  it("shows empty state", () => {
    setup({ items: [] });
    expect(screen.getByText("No conversations yet.")).toBeInTheDocument();
  });

  it("renders Arabic titles with dir=auto", () => {
    setup();
    expect(screen.getByText("مرحبا بالعالم")).toHaveAttribute("dir", "auto");
  });

  it("falls back to email when the name is empty", () => {
    setup({ account: { ...sales, full_name: "" } });
    expect(screen.getByText("sales@nexusretail.test")).toBeInTheDocument();
  });

  it("admin sees section navigation", async () => {
    const p = setup({ account: admin, page: "admin" });
    expect(screen.getByRole("button", { name: "Admin" })).toHaveAttribute("aria-current", "page");
    await userEvent.click(screen.getByRole("button", { name: "Chat" }));
    expect(p.onPage).toHaveBeenCalledWith("chat");
  });

  it("staff see Approvals but not Admin; customers see neither", async () => {
    const p = setup({ account: sales });
    expect(screen.queryByRole("button", { name: "Admin" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Approvals" }));
    expect(p.onPage).toHaveBeenCalledWith("approvals");
  });
});

describe("Sidebar pin", () => {
  it("pins and unpins a conversation and marks pinned ones", async () => {
    const onPin = vi.fn();
    setup({ onPin, items: [{ ...conv("c1", "Order help"), is_pinned: true }, conv("c2", "Other")] });
    expect(screen.getByText(/📌 Order help/)).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Unpin Order help"));
    expect(onPin).toHaveBeenCalledWith("c1", false);
    await userEvent.click(screen.getByLabelText("Pin Other"));
    expect(onPin).toHaveBeenCalledWith("c2", true);
  });
});
