import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import * as client from "../api/client";
import MemoryPanel from "./MemoryPanel";

const item = (id: string, text: string, source_type = "message"): client.MemoryItem => ({ id, text, kind: "fact", source_type, source_ref: null, updated_at: null });

describe("MemoryPanel", () => {
  it("lists own items, deletes one, and clears all after confirmation", async () => {
    let rows = [item("1", "Your name is Islam"), item("2", "You uploaded notes.pdf", "file")];
    vi.spyOn(client, "listMemoryItems").mockImplementation(async () => ({ items: rows }));
    const del = vi.spyOn(client, "deleteMemoryItem").mockImplementation(async (id) => { rows = rows.filter((r) => r.id !== id); });
    const clear = vi.spyOn(client, "clearMemoryItems").mockImplementation(async () => { rows = []; });
    render(<MemoryPanel />);
    expect(await screen.findByText("Your name is Islam")).toBeInTheDocument();
    expect(screen.getByText("From your file")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Delete memory: Your name is Islam" }));
    expect(del).toHaveBeenCalledWith("1");
    expect(screen.queryByText("Your name is Islam")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Delete all memory" }));
    expect(clear).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Yes, delete" }));
    expect(clear).toHaveBeenCalled();
    expect(await screen.findByText(/Nothing saved yet/)).toBeInTheDocument();
  });

  it("shows an error when loading fails", async () => {
    vi.spyOn(client, "listMemoryItems").mockRejectedValue(new Error("x"));
    render(<MemoryPanel />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load your memory.");
  });
});
