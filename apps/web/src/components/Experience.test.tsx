import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as client from "../api/client";
import { LangProvider } from "../lib/i18n";
import { roleProfile } from "../lib/roles";
import { admin, conv, customer, detail, sales } from "../test/fixtures";
import Chat from "./Chat";
import FilePanel from "./FilePanel";
import Sidebar from "./Sidebar";
import Sources, { citationsFromText } from "./Sources";

const run = { id: "r1", conversation_id: "c1", status: "queued", events_url: "/e" };
const doc = { id: "f1", title: "receipt.pdf", version: 2, status: "active", source_type: "pdf", scope: "private", updated_at: null };
const wrap = (ui: React.ReactElement) => render(<LangProvider>{ui}</LangProvider>);

describe("role welcome and prompts", () => {
  beforeEach(() => { vi.restoreAllMocks(); vi.spyOn(client, "listMyFiles").mockResolvedValue({ items: [] }); });

  it("offers role-specific prompts that send on click", async () => {
    vi.spyOn(client, "createRun").mockResolvedValue(run);
    vi.spyOn(client, "streamRun").mockResolvedValue(undefined);
    wrap(<Chat account={sales} conversation={detail()} onChanged={vi.fn()} onReload={vi.fn()} />);
    expect(screen.getByText(/Look up customers/)).toBeInTheDocument();
    const prompt = roleProfile("sales").prompts.en[0];
    await userEvent.click(screen.getByRole("button", { name: prompt }));
    expect(client.createRun).toHaveBeenCalledWith("c1", prompt);
  });

  it("falls back to the customer profile for unknown roles", () => {
    expect(roleProfile("mystery").label.en).toBe("Customer");
    for (const role of ["customer", "sales", "finance", "support", "logistics", "admin"]) {
      expect(roleProfile(role).prompts.en.length).toBeGreaterThanOrEqual(3);
      expect(roleProfile(role).prompts.ar.length).toBe(roleProfile(role).prompts.en.length);
    }
  });
});

describe("structured answers", () => {
  beforeEach(() => { vi.restoreAllMocks(); vi.spyOn(client, "listMyFiles").mockResolvedValue({ items: [] }); });

  it("renders tool_result cards and citation chips live, and keeps them after reload", async () => {
    vi.spyOn(client, "createRun").mockResolvedValue(run);
    let finish: () => void = () => undefined;
    vi.spyOn(client, "streamRun").mockImplementation((_r, on) => new Promise<void>((res) => {
      on("tool_result", { tool: "my_orders", ok: true, data: { orders: [{ order_number: "NX-10042", status: "shipped", placed_at: "d" }] } });
      on("citations", { citations: [{ title: "Returns Policy", excerpt: "Excerpt body" }] });
      on("message_delta", { delta: "You can return within **14 days** [1]." });
      finish = res;
    }));
    const conversation = detail("kc", "T");
    const onReload = vi.fn();
    const { rerender } = wrap(<Chat account={customer} conversation={conversation} onChanged={vi.fn()} onReload={onReload} />);
    await userEvent.type(screen.getByLabelText("Message"), "orders{Enter}");
    expect(await screen.findByRole("region", { name: "Orders (1)" })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: /Returns Policy/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Source 1" }));
    expect(screen.getByText("Excerpt body")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Source 1" }));
    expect(screen.queryByText("Excerpt body")).not.toBeInTheDocument();
    finish();
    await waitFor(() => expect(onReload).toHaveBeenCalled());
    rerender(<LangProvider><Chat account={customer} conversation={detail("kc", "T", [{ id: "m1", role: "assistant", content: "You can return within **14 days** [1].", created_at: "" }])} onChanged={vi.fn()} onReload={onReload} /></LangProvider>);
    expect(screen.getByRole("region", { name: "Orders (1)" })).toBeInTheDocument();
  });

  it("renders persisted meta, falls back to a Source line, copies, and handles clipboard failure", async () => {
    const writeText = vi.fn().mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error("no"));
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    const messages = [
      { id: "m1", role: "user" as const, content: "q", created_at: "" },
      { id: "m2", role: "assistant" as const, content: "Answer", created_at: "", meta: { tool_results: [{ tool: "calculate", ok: true, data: { expression: "1+1", result: 2 } }], citations: [{ title: "Doc A", document_id: "d", chunk_index: 1 }] } },
      { id: "m3", role: "assistant" as const, content: "Text\n\nSource: Finance Policy; Handbook", created_at: "", meta: null },
    ];
    wrap(<Chat account={customer} conversation={detail("pc", "T", messages)} onChanged={vi.fn()} onReload={vi.fn()} />);
    expect(screen.getByRole("region", { name: "Calculation" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Doc A/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Handbook/ })).toBeInTheDocument();
    const copies = screen.getAllByRole("button", { name: "Copy" });
    await userEvent.click(copies[0]);
    expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: "Copy" })[0]);
    expect(writeText).toHaveBeenCalledTimes(2);
  });

  it("searches inside the conversation", async () => {
    const messages = [
      { id: "m1", role: "user" as const, content: "where is my parcel", created_at: "" },
      { id: "m2", role: "assistant" as const, content: "It is in Cairo", created_at: "" },
      { id: "m3", role: "user" as const, content: "thanks parcel", created_at: "" },
    ];
    wrap(<Chat account={customer} conversation={detail("sc", "T", messages)} onChanged={vi.fn()} onReload={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Find in this chat" }));
    const box = screen.getByLabelText("Find in chat");
    await userEvent.type(box, "parcel{Enter}{Enter}");
    expect(screen.getByRole("status")).toHaveTextContent("2 match(es)");
    expect(document.querySelectorAll(".bubble--hit")).toHaveLength(2);
    expect(document.querySelectorAll(".bubble--dim")).toHaveLength(1);
    await userEvent.type(box, "{Escape}");
    expect(screen.queryByLabelText("Find in chat")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Find in this chat" }));
    await userEvent.click(screen.getByRole("button", { name: "Find in this chat" }));
  });

  it("opens the file panel, uploads from it and removes", async () => {
    vi.spyOn(client, "listMyFiles").mockResolvedValue({ items: [doc] });
    vi.spyOn(client, "uploadMyFile").mockResolvedValue({ ...doc, id: "f2", title: "new.docx" });
    vi.spyOn(client, "deleteMyFile").mockResolvedValue(undefined);
    wrap(<Chat account={customer} conversation={detail()} onChanged={vi.fn()} onReload={vi.fn()} />);
    await userEvent.click(await screen.findByRole("button", { name: "receipt.pdf" }));
    const panel = screen.getByRole("complementary", { name: "Private files" });
    expect(within(panel).getByText(/Ready · v2/)).toBeInTheDocument();
    await userEvent.upload(within(panel).getByLabelText("Attach files", { selector: "input" }), new File(["x"], "new.docx"));
    expect(await within(panel).findByText("new.docx")).toBeInTheDocument();
    await userEvent.click(within(panel).getByLabelText("Remove new.docx"));
    await waitFor(() => expect(within(panel).queryByText("new.docx")).not.toBeInTheDocument());
    await userEvent.click(screen.getAllByRole("button", { name: hide })[0]);
    expect(screen.queryByRole("complementary")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show private files" }));
    await userEvent.click(within(screen.getByRole("complementary")).getByLabelText("Hide private files"));
  });
});
const hide = /Show private files|Hide private files/;

describe("FilePanel and Sources", () => {
  it("shows the empty state", () => {
    wrap(<FilePanel files={[]} uploading onUpload={vi.fn()} onRemove={vi.fn()} onClose={vi.fn()} />);
    expect(screen.getByText(/No files yet/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Uploading…" })).toBeDisabled();
  });

  it("picks files from the button", async () => {
    const onUpload = vi.fn();
    wrap(<FilePanel files={[{ ...doc, title: "noext" }]} uploading={false} onUpload={onUpload} onRemove={vi.fn()} onClose={vi.fn()} />);
    await userEvent.upload(screen.getByLabelText("Attach files", { selector: "input" }), new File(["x"], "a.txt"));
    expect(onUpload).toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Attach files" }));
  });

  it("renders nothing without citations and parses source lines", () => {
    const { container } = wrap(<Sources citations={[]} openIndex={0} onToggle={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
    expect(citationsFromText("no source here")).toEqual([]);
    expect(citationsFromText("المصدر: سياسة")).toEqual([{ title: "سياسة" }]);
  });
});

describe("sidebar search and language", () => {
  const items = ["Alpha", "Beta", "Gamma", "Delta"].map((n, i) => conv(`c${i}`, n));
  const props = { account: admin, items, activeId: "c0", page: "chat" as const, onPage: vi.fn(), onSelect: vi.fn(), onNew: vi.fn(), onRename: vi.fn(), onDelete: vi.fn(), onSignOut: vi.fn() };

  it("filters conversations by title and reports no matches", async () => {
    wrap(<Sidebar {...props} />);
    const search = screen.getByLabelText("Search conversations");
    await userEvent.type(search, "ga");
    expect(screen.getByText("Gamma")).toBeInTheDocument();
    expect(screen.queryByText("Beta")).not.toBeInTheDocument();
    await userEvent.clear(search);
    await userEvent.type(search, "zzz");
    expect(screen.getByText("No chats match.")).toBeInTheDocument();
  });

  it("switches to Arabic with RTL direction and back", async () => {
    wrap(<Sidebar {...props} items={items.slice(0, 2)} />);
    expect(screen.queryByLabelText("Search conversations")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Switch language to Arabic" }));
    expect(document.documentElement.dir).toBe("rtl");
    expect(document.documentElement.lang).toBe("ar");
    expect(screen.getByText("المحادثات")).toBeInTheDocument();
    expect(localStorage.getItem("nexus_lang")).toBe("ar");
    await userEvent.click(screen.getByRole("button", { name: "التبديل إلى الإنجليزية" }));
    expect(document.documentElement.dir).toBe("ltr");
  });
});
