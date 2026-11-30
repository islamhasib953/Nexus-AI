import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { LangProvider } from "../lib/i18n";
import { admin, customer, sales } from "../test/fixtures";
import Desk from "./Desk";

type Handler = unknown | ((body: unknown) => unknown);
type Route = { status?: number; body: Handler };
const calls: { method: string; path: string; body: unknown }[] = [];

function mock(routes: Record<string, Route | Handler>) {
  calls.length = 0;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const path = String(url).replace(/^https?:\/\/[^/]+/, "");
    const method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, path, body });
    const key = Object.keys(routes).find((k) => `${method} ${path}`.startsWith(k));
    if (!key) return new Response(JSON.stringify({ detail: "missing" }), { status: 404 });
    const r = routes[key] as Route;
    const wrapped = r && typeof r === "object" && "body" in r ? r : { body: r };
    const payload = typeof wrapped.body === "function" ? (wrapped.body as (b: unknown) => unknown)(body) : wrapped.body;
    return new Response(JSON.stringify(payload), { status: wrapped.status ?? 200 });
  }));
}
afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); });

const steps = (n: number) => ["placed", "processing", "shipped", "in_transit", "out_for_delivery", "delivered"].map((key, i) => ({ key, state: i < n ? "done" : i === n ? "current" : "todo", at: i === 0 ? "2026-11-20T10:00:00+00:00" : null }));
const order = (over: object = {}) => ({ order_number: "NX-1001", status: "shipped", total: 1200, currency: "EGP", placed_at: "2026-11-20T10:00:00+00:00", steps: steps(3), exception: null, shipment: { carrier: "SwiftShip", tracking_number: "SW1", status: "in_transit", last_event: "Departed hub", eta: "2026-12-02T10:00:00+00:00" }, return: { eligible: false, reason: "Only delivered orders can be returned." }, ...over });
const wrap = (ui: React.ReactElement) => render(<LangProvider>{ui}</LangProvider>);
const products = { products: [{ sku: "NX-PH-001", name: "Orbit S5", category: "Phones", price: 17499, stock: 5 }, { sku: "NX-PH-002", name: "Orbit S5 Max", category: "Phones", price: 26999, stock: 0 }, { sku: "NX-LT-001", name: "AeroBook", category: "Laptops", price: 28999, stock: 9 }] };

describe("customer desk", () => {
  it("shows tracking, events and opens a return that needs a confirm", async () => {
    mock({
      "GET /api/v1/me/orders/NX-1002/tracking": { events: [{ at: "2026-11-21T10:00:00+00:00", kind: "order", text: "Order placed" }] },
      "GET /api/v1/me/orders": { orders: [order(), order({ order_number: "NX-1002", status: "delivered", steps: steps(5).map((s, i) => ({ ...s, state: i <= 5 ? "done" : s.state })), return: { eligible: true, days_left: 20 } }), order({ order_number: "NX-1003", status: "cancelled", exception: "cancelled", shipment: null }), order({ order_number: "NX-1004", exception: "lost" }), order({ order_number: "NX-1005", status: "delivered", return: { eligible: false, reason: "The window ended." } })] },
      "GET /api/v1/me/returns": { cases: [{ issue_id: "i1", short_id: "i1", kind: "return", status: "open", order_number: "NX-1002", description: "Return", opened_at: "" }] },
      "GET /api/v1/products": products,
      "POST /api/v1/me/returns": { status: 202, body: { status: "approval_required", approval_id: "ap1", mode: "confirm", summary: "Open a return for order NX-1002" } },
      "POST /api/v1/approvals/ap1/approve": { status: "approved" },
    });
    const user = userEvent.setup();
    wrap(<Desk account={customer} />);
    expect(await screen.findByText("NX-1001")).toBeInTheDocument();
    expect(screen.getByText(/This order was cancelled/)).toBeInTheDocument();
    expect(screen.getByText(/lost this parcel/)).toBeInTheDocument();
    expect(screen.getByText(/The window ended/)).toBeInTheDocument();
    expect(screen.getByText("Your requests")).toBeInTheDocument();
    const track = screen.getAllByRole("button", { name: "Track" })[1];
    await user.click(track);
    expect(await screen.findByText("Order placed")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Hide" }));
    await user.click(screen.getByRole("button", { name: "Return or exchange" }));
    await user.type(screen.getByLabelText("Why?"), "Too big");
    await user.click(screen.getByRole("button", { name: "Exchange" }));
    await user.selectOptions(screen.getByLabelText("Replacement product"), "NX-PH-001");
    await user.click(screen.getByRole("button", { name: "Return" }));
    await user.click(screen.getByRole("button", { name: "Send request" }));
    expect(await screen.findByText("Needs approval")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST" && c.path.endsWith("/me/returns"))?.body).toMatchObject({ kind: "return", reason: "Too big" });
    await user.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByText("Done.")).toBeInTheDocument();
  });

  it("handles a failed load, a failed write, and a pending decline", async () => {
    mock({ "GET /api/v1/me/orders": { status: 500, body: {} }, "GET /api/v1/me/returns": { cases: [] } });
    const user = userEvent.setup();
    wrap(<Desk account={customer} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load");
    mock({ "GET /api/v1/me/orders": { orders: [order({ status: "delivered", return: { eligible: true, days_left: 3 } })] }, "GET /api/v1/me/returns": { cases: [] }, "GET /api/v1/products": products, "POST /api/v1/me/returns": { status: 422, body: { error: { message: "Only delivered orders can be returned." } } } });
    await user.click(screen.getByRole("button", { name: "Retry" }));
    await user.click(await screen.findByRole("button", { name: "Return or exchange" }));
    await user.type(screen.getByLabelText("Why?"), "x");
    await user.click(screen.getByRole("button", { name: "Send request" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only delivered");
  });

  it("manages addresses", async () => {
    const addr = (id: string, def: boolean) => ({ id, label: def ? "Home" : "Work", recipient: "Ana", line1: "1 Nile", line2: "Flat 2", city: "Cairo", governorate: "Cairo", postal_code: "1", phone: "", is_default: def });
    mock({
      "GET /api/v1/me/addresses": { addresses: [addr("a1", true), addr("a2", false)] },
      "POST /api/v1/me/addresses": { address: addr("a3", false) },
      "PATCH /api/v1/me/addresses/a2": { address: addr("a2", true) },
      "DELETE /api/v1/me/addresses/a2": { deleted: true },
    });
    const user = userEvent.setup();
    wrap(<Desk account={customer} />);
    await user.click(screen.getByRole("tab", { name: "Addresses" }));
    expect(await screen.findByText("Home")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Make default" }));
    await user.click(screen.getByRole("button", { name: "Delete Work" }));
    const form = screen.getByRole("form", { name: "Add address" });
    for (const [label, value] of [["Label", "Parents"], ["Recipient", "Ana"], ["Street and number", "5 Nile"], ["City", "Giza"], ["Governorate", "Giza"], ["Postal code", "2"], ["Phone", "010"], ["Apartment, floor", "3"]] as const) await user.type(within(form).getByLabelText(label), value);
    await user.click(within(form).getByRole("button", { name: "Save address" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && (c.body as { label: string }).label === "Parents")).toBe(true));
    expect(calls.some((c) => c.method === "PATCH" && (c.body as { is_default: boolean }).is_default)).toBe(true);
  });

  it("shows an empty address list", async () => {
    mock({ "GET /api/v1/me/addresses": { addresses: [] } });
    wrap(<Desk account={customer} />);
    await userEvent.click(screen.getByRole("tab", { name: "Addresses" }));
    expect(await screen.findByText("No saved addresses.")).toBeInTheDocument();
  });

  it("saves preferences", async () => {
    mock({ "GET /api/v1/me/preferences": { preferences: { language: "en", currency: "EGP", contact_channel: "email", delivery_window: "any", notify_orders: true, marketing: false } }, "PUT /api/v1/me/preferences": (b: unknown) => ({ preferences: b }) });
    const user = userEvent.setup();
    wrap(<Desk account={customer} />);
    await user.click(screen.getByRole("tab", { name: "Preferences" }));
    await user.selectOptions(await screen.findByLabelText("Contact me by"), "whatsapp");
    await user.selectOptions(screen.getByLabelText("Delivery window"), "evening");
    await user.selectOptions(screen.getByLabelText("Currency"), "USD");
    await user.selectOptions(screen.getByLabelText("Language"), "ar");
    await user.click(screen.getByLabelText("Offers and news"));
    await user.click(screen.getByLabelText("Order updates"));
    await user.click(screen.getByRole("button", { name: "Save preferences" }));
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    expect(calls.at(-2)?.body ?? calls.at(-1)?.body).toMatchObject({ contact_channel: "whatsapp", marketing: true, notify_orders: false });
  });

  it("compares products and reports errors", async () => {
    const result = { products: [{ sku: "NX-PH-001", name: "Orbit S5", category: "Phones", price: 17499, currency: "EGP", availability: "in_stock" }, { sku: "NX-LT-001", name: "AeroBook", category: "Laptops", price: 28999, currency: "EGP", availability: "out_of_stock" }], specs: [{ spec: "Battery", values: ["4,500 mAh", ""] }], same_category: false, lowest_price: "NX-PH-001", price_gap: 11500 };
    mock({ "GET /api/v1/products/compare?skus=NX-PH-001%2CNX-LT-001": result, "GET /api/v1/products/compare": { status: 422, body: { detail: "Pick 2 to 4 products to compare." } }, "GET /api/v1/products": products });
    const user = userEvent.setup();
    wrap(<Desk account={customer} />);
    await user.click(screen.getByRole("tab", { name: "Compare" }));
    const pick = await screen.findByLabelText("Add product");
    await user.selectOptions(pick, "NX-PH-001");
    await user.selectOptions(screen.getByLabelText("Add product"), "NX-PH-002");
    await user.click(screen.getByRole("button", { name: "Remove Orbit S5 Max" }));
    await user.selectOptions(screen.getByLabelText("Add product"), "NX-LT-001");
    await user.click(screen.getByRole("button", { name: "Compare" }));
    expect(await screen.findByText("4,500 mAh")).toBeInTheDocument();
    expect(screen.getByText("These products are in different categories.")).toBeInTheDocument();
    expect(screen.getByText("Out of stock")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Remove Orbit S5" }));
    expect(screen.queryByText("4,500 mAh")).not.toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Add product"), "NX-PH-002");
    await user.click(screen.getByRole("button", { name: "Compare" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Pick 2");
  });

  it("renders in Arabic", async () => {
    localStorage.setItem("nexus_lang", "ar");
    mock({ "GET /api/v1/me/orders": { orders: [] }, "GET /api/v1/me/returns": { cases: [] } });
    wrap(<Desk account={customer} />);
    expect(await screen.findByText("لا توجد طلبات بعد.")).toBeInTheDocument();
  });
});

describe("staff desk", () => {
  const quote = (number: string, status: string) => ({ id: number, number, status, customer: { name: "Mona", email: "m@x", segment: "business" }, lines: [], total: 1000, discount_pct: 5, currency: "EGP", valid_until: status === "sent" ? "2026-12-20T00:00:00+00:00" : null, notes: "" });
  const stages = Object.fromEntries(["draft", "sent", "accepted", "declined", "expired"].map((s) => [s, { count: 1, value: 1000 }]));

  it("runs the sales pipeline", async () => {
    mock({
      "GET /api/v1/staff/quotes": { stages, quotes: ["draft", "sent", "accepted"].map((s, i) => quote(`Q-${i}`, s)), win_rate: 0.5, open_value: 2000 },
      "POST /api/v1/staff/quotes/Q-0/send": { status: 202, body: { status: "approval_required", approval_id: "ap2", mode: "confirm", summary: "Send quote" } },
      "POST /api/v1/staff/quotes/Q-1/outcome": { quote: quote("Q-1", "accepted") },
      "POST /api/v1/staff/quotes": { quote: quote("Q-9", "draft") },
      "POST /api/v1/approvals/ap2/decline": { status: "declined" },
    });
    const user = userEvent.setup();
    wrap(<Desk account={sales} />);
    expect(await screen.findByText("50%")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Send Q-0" }));
    expect(await screen.findByText("Needs approval")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(await screen.findByText("Cancelled.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Won Q-1" }));
    await user.click(screen.getByRole("button", { name: "Lost Q-1" }));
    await user.type(screen.getByLabelText("Customer name or email"), "mona");
    await user.type(screen.getByLabelText("Items (SKU x quantity, comma separated)"), "nx-ac-003 x2, NX-PH-001");
    await user.type(screen.getByLabelText("Notes"), "Bulk");
    await user.click(screen.getByRole("button", { name: "Create draft" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST" && c.path === "/api/v1/staff/quotes")?.body).toMatchObject({ items: [{ sku: "NX-AC-003", quantity: 2 }, { sku: "NX-PH-001", quantity: 1 }] }));
  });

  it("shows an approver-only message for staff approval", async () => {
    mock({ "GET /api/v1/staff/finance/queue": { refunds: [{ issue_id: "i1", short_id: "i1", order_number: "NX-5", customer: "Ana", amount: 6000, currency: "EGP", reason: "Damaged", waiting_hours: 3 }], invoices: [{ invoice_number: "INV-1", order_number: "NX-5", customer: "Ana", outstanding: 100, currency: "EGP", days_overdue: 4, overdue: true }, { invoice_number: "INV-2", order_number: "NX-6", customer: "Omar", outstanding: 50, currency: "EGP", days_overdue: 0, overdue: false }], refund_totals: { EGP: 6000 }, overdue_count: 1 }, "POST /api/v1/staff/finance/refunds/i1/decision": { status: 202, body: { status: "approval_required", approval_id: "ap3", mode: "staff_approval", summary: "Approve refund" } } });
    const user = userEvent.setup();
    wrap(<Desk account={{ ...sales, role: "finance" }} />);
    await user.click(await screen.findByRole("button", { name: "Approve NX-5" }));
    expect(await screen.findByText(/must approve this/)).toBeInTheDocument();
    expect(screen.getByText("4 days overdue")).toBeInTheDocument();
    expect(screen.getByText("Not yet due")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Reject NX-5" }));
    expect(calls.at(-1)?.body).toMatchObject({ decision: "reject" });
  });

  it("works the support queue", async () => {
    const t = (id: string, over: object) => ({ issue_id: id, short_id: id, order_number: `NX-${id}`, customer: { name: "Ana", segment: "premium" }, category: "damaged", status: "open", description: "Cracked", priority: "P2", responded: false, resolve_due: "2026-12-01T10:00:00+00:00", sla: "breached", age_hours: 30, assignee_id: null, ...over });
    mock({ "GET /api/v1/staff/support/queue": { tickets: [t("t1", {}), t("t2", { assignee_id: "u", responded: true, sla: "with_finance", status: "refund_pending" })], counts: { breached: 1, with_finance: 1 }, targets: { P1: { first_response_min: 15, resolution_hours: 4 }, P2: { first_response_min: 60, resolution_hours: 24 }, P3: { first_response_min: 60, resolution_hours: 48 }, P4: { first_response_min: 240, resolution_hours: 72 } } }, "POST /api/v1/staff/support/tickets/t1/triage": { priority: "P1" }, "POST /api/v1/staff/support/tickets/t1/status": { status: 202, body: { status: "approval_required", approval_id: "ap4", mode: "confirm", summary: "Resolve" } } });
    const user = userEvent.setup();
    wrap(<Desk account={{ ...sales, role: "support" }} />);
    expect(await screen.findByText("NX-t1")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /^Resolve/ })).toHaveLength(1);
    await user.selectOptions(screen.getByLabelText("Priority NX-t1"), "P1");
    await user.click(screen.getByRole("button", { name: "Take it" }));
    await user.click(screen.getByRole("button", { name: "Mark responded" }));
    await user.click(screen.getByRole("button", { name: "Resolve NX-t1" }));
    expect(await screen.findByText("Needs approval")).toBeInTheDocument();
    expect(calls.filter((c) => c.path.endsWith("/triage"))).toHaveLength(3);
  });

  it("handles shipment exceptions", async () => {
    const e = (n: string, over: object) => ({ order_number: n, carrier: "SwiftShip", tracking: "T", status: "delayed", last_event: "Held at customs", days_late: 3, severity: "high", customer: { name: "Ana", city: "Cairo" }, handled: null, ...over });
    mock({ "GET /api/v1/staff/logistics/exceptions": { exceptions: [e("NX-7", {}), e("NX-8", { severity: "watch", handled: { resolution: "claim_carrier", note: "Filed" } })], by_carrier: { SwiftShip: 2 }, unhandled: 1 }, "POST /api/v1/staff/logistics/exceptions/NX-7/resolve": { status: 202, body: { status: "approval_required", approval_id: "ap5", mode: "confirm", summary: "Record" } } });
    const user = userEvent.setup();
    wrap(<Desk account={{ ...sales, role: "logistics" }} />);
    expect(await screen.findByText(/Handled: Carrier claim/)).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Action NX-7"), "reship");
    await user.type(screen.getByLabelText("What was done NX-7"), "Replacement sent");
    await user.click(screen.getByRole("button", { name: "Record" }));
    expect(await screen.findByText("Needs approval")).toBeInTheDocument();
  });

  it("gives admin every board and an empty state", async () => {
    mock({ "GET /api/v1/staff/quotes": { stages, quotes: [], win_rate: null, open_value: 0 }, "GET /api/v1/staff/support/queue": { tickets: [], counts: {}, targets: {} }, "GET /api/v1/staff/logistics/exceptions": { exceptions: [], by_carrier: {}, unhandled: 0 }, "GET /api/v1/staff/finance/queue": { refunds: [], invoices: [], refund_totals: {}, overdue_count: 0 }, "GET /api/v1/products": products });
    const user = userEvent.setup();
    wrap(<Desk account={admin} />);
    expect(await screen.findByText("–")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Tickets" }));
    expect(await screen.findByText("No open tickets.")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Shipments" }));
    expect(await screen.findByText("No exceptions.")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Finance" }));
    expect(await screen.findByText("No refunds waiting.")).toBeInTheDocument();
  });

  it("falls back to compare for an unknown role", async () => {
    mock({ "GET /api/v1/products": products });
    wrap(<Desk account={{ ...customer, role: "mystery" }} />);
    expect(await screen.findByLabelText("Add product")).toBeInTheDocument();
  });
});
