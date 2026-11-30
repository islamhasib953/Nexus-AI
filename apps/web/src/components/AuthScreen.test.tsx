import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as client from "../api/client";
import { customer } from "../test/fixtures";
import AuthScreen from "./AuthScreen";

describe("AuthScreen", () => {
  beforeEach(() => { vi.restoreAllMocks(); localStorage.clear(); });

  it("signs in and stores the token", async () => {
    const login = vi.spyOn(client, "login").mockResolvedValue({ access_token: "tok", user: customer });
    const done = vi.fn();
    render(<AuthScreen onSignedIn={done} />);
    await userEvent.type(screen.getByLabelText("Email"), "ana@example.test");
    await userEvent.type(screen.getByLabelText("Password"), "Secret123");
    await userEvent.click(screen.getByRole("button", { name: "Sign in", hidden: false }));
    expect(login).toHaveBeenCalledWith("ana@example.test", "Secret123");
    expect(done).toHaveBeenCalledWith(customer);
    expect(localStorage.getItem("nexus_access_token")).toBe("tok");
  });

  it("shows server errors", async () => {
    vi.spyOn(client, "login").mockRejectedValue(new Error("Incorrect email or password."));
    render(<AuthScreen onSignedIn={vi.fn()} />);
    await userEvent.type(screen.getByLabelText("Email"), "a@b.co");
    await userEvent.type(screen.getByLabelText("Password"), "x");
    await userEvent.click(screen.getAllByRole("button", { name: "Sign in" }).at(-1)!);
    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
  });

  it("falls back to a generic message for non-Error rejections", async () => {
    vi.spyOn(client, "login").mockRejectedValue("boom");
    render(<AuthScreen onSignedIn={vi.fn()} />);
    await userEvent.type(screen.getByLabelText("Email"), "a@b.co");
    await userEvent.type(screen.getByLabelText("Password"), "x");
    await userEvent.click(screen.getAllByRole("button", { name: "Sign in" }).at(-1)!);
    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong.");
  });

  it("registers with a name", async () => {
    const register = vi.spyOn(client, "register").mockResolvedValue({ access_token: "t2", user: customer });
    render(<AuthScreen onSignedIn={vi.fn()} />);
    await userEvent.click(screen.getByRole("tab", { name: "Create account" }));
    await userEvent.type(screen.getByLabelText("Full name"), "مريم أحمد");
    await userEvent.type(screen.getByLabelText("Email"), "m@example.test");
    await userEvent.type(screen.getByLabelText("Password"), "Abcdefg1");
    expect(screen.getByText(/At least 8 characters/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(register).toHaveBeenCalledWith("m@example.test", "Abcdefg1", "مريم أحمد");
  });

  it("fills demo credentials and switches back to sign in", async () => {
    render(<AuthScreen onSignedIn={vi.fn()} />);
    await userEvent.click(screen.getByRole("tab", { name: "Create account" }));
    await userEvent.click(screen.getByText("Demo accounts"));
    await userEvent.click(screen.getByRole("button", { name: "Finance" }));
    expect(screen.getByLabelText("Email")).toHaveValue("finance@nexusretail.test");
    expect(screen.getByRole("tab", { name: "Sign in" })).toHaveAttribute("aria-selected", "true");
  });
});
