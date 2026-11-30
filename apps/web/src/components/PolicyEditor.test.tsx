import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import * as client from "../api/client";
import Admin from "./Admin";
import PolicyEditor, { validatePolicy } from "./PolicyEditor";

const rules: client.PolicyRule[] = [{ action: "place_order", role: "customer", currency: "EGP", threshold: 500, mode: "self_confirm" }];

describe("PolicyEditor", () => {
  it("loads, edits, validates and saves", async () => {
    vi.spyOn(client, "getPolicy").mockResolvedValue(rules);
    const put = vi.spyOn(client, "putPolicy").mockResolvedValue({});
    render(<PolicyEditor />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading");
    const threshold = await screen.findByLabelText("Threshold 1");
    expect(threshold).toHaveValue("500");
    await userEvent.clear(threshold);
    await userEvent.type(threshold, "abc");
    await userEvent.click(screen.getByRole("button", { name: "Save policy" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Row 1: threshold must be a number");
    expect(put).not.toHaveBeenCalled();
    await userEvent.clear(threshold);
    await userEvent.type(threshold, "750.5");
    await userEvent.selectOptions(screen.getByLabelText("Mode 1"), "staff_approval");
    await userEvent.selectOptions(screen.getByLabelText("Role 1"), "sales");
    await userEvent.clear(screen.getByLabelText("Currency 1"));
    await userEvent.type(screen.getByLabelText("Currency 1"), "usd");
    await userEvent.click(screen.getByRole("button", { name: "Save policy" }));
    expect(put).toHaveBeenCalledWith([{ action: "place_order", role: "sales", currency: "USD", threshold: 750.5, mode: "staff_approval" }]);
    expect(await screen.findByRole("status")).toHaveTextContent("recorded in the audit log");
  });

  it("adds and removes rows, flags duplicates, and reports a failed save", async () => {
    vi.spyOn(client, "getPolicy").mockResolvedValue(rules);
    const put = vi.spyOn(client, "putPolicy").mockRejectedValue(new Error("x"));
    render(<PolicyEditor />);
    await screen.findByLabelText("Action 1");
    await userEvent.click(screen.getByRole("button", { name: "Add rule" }));
    await userEvent.click(screen.getByRole("button", { name: "Save policy" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Row 2: action is required.");
    await userEvent.type(screen.getByLabelText("Action 2"), "place_order");
    await userEvent.click(screen.getByRole("button", { name: "Save policy" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Row 2: duplicate");
    await userEvent.selectOptions(screen.getByLabelText("Role 2"), "*");
    await userEvent.click(screen.getByRole("button", { name: "Save policy" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not save the policy.");
    expect(put).toHaveBeenCalledTimes(1);
    await userEvent.click(screen.getByRole("button", { name: "Remove rule 2" }));
    expect(screen.queryByLabelText("Action 2")).not.toBeInTheDocument();
  });

  it("validates currency and negative thresholds", () => {
    const d = { action: "a", role: "customer", currency: "EG", threshold: "-1", mode: "none" as const };
    expect(validatePolicy([d]).map((e) => e.key)).toEqual(["pol.err.currency", "pol.err.threshold"]);
    expect(validatePolicy([{ ...d, currency: "EGP", threshold: "" }]).map((e) => e.key)).toEqual(["pol.err.threshold"]);
  });

  it("shows empty and load-error states", async () => {
    const get = vi.spyOn(client, "getPolicy").mockResolvedValue([]);
    const a = render(<PolicyEditor />);
    expect(await screen.findByText("No rules yet.")).toBeInTheDocument();
    a.unmount();
    get.mockRejectedValue(new Error("x"));
    render(<PolicyEditor />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load the policy.");
    expect(screen.getByRole("button", { name: "Save policy" })).toBeDisabled();
  });

  it("is reachable from the Admin Policy tab", async () => {
    vi.spyOn(client, "getPolicy").mockResolvedValue(rules);
    render(<Admin selfId="u9" />);
    await userEvent.click(screen.getByRole("tab", { name: "Policy" }));
    expect(await screen.findByLabelText("Action 1")).toBeInTheDocument();
  });
});
