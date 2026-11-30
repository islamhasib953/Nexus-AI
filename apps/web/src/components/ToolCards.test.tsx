import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { ToolResult } from "../api/client";
import { LangProvider } from "../lib/i18n";
import ToolCards, { Stamp } from "./ToolCards";

const show = (...results: ToolResult[]) => render(<LangProvider><ToolCards results={results} /></LangProvider>);
const ok = (tool: string, data: Record<string, unknown>): ToolResult => ({ tool, ok: true, data });

const order = { order_number: "NX-10042", status: "shipped", placed_at: "2026-11-02", total: 1250.5, currency: "USD", items: [{ sku: "NX-LT-001", name: "AeroBook 14 Laptop", quantity: 1, unit_price: 899 }], customer: { name: "Ana", email: "a@b.c" }, shipment: { carrier: "Swift", tracking_number: "SW1", status: "in_transit", last_event: "Left hub", eta: "2026-12-03" } };

describe("ToolCards", () => {
  it("renders nothing for an empty list", () => {
    const { container } = show();
    expect(container).toBeEmptyDOMElement();
  });

  it("renders an order card with timeline, items, total and shipment", () => {
    const { container } = show(ok("order_status", { order }));
    expect(screen.getByRole("region", { name: "Order NX-10042" })).toBeInTheDocument();
    expect(container.querySelectorAll(".track li.on")).toHaveLength(3);
    expect(container).toHaveTextContent("1,250.50 USD");
    expect(container).toHaveTextContent("Swift");
    expect(container).toHaveTextContent("Left hub");
  });

  it("handles delivered, cancelled and pending orders without price or shipment", () => {
    const { container } = show(
      ok("order_status", { order: { ...order, status: "delivered", shipment: undefined, items: [{ name: "X", sku: "s", quantity: 2 }], total: undefined, customer: undefined } }),
      ok("order_status", { order: { ...order, status: "cancelled", shipment: undefined } }),
      ok("order_status", { order: { order_number: "NX-1", status: "pending", items: [] } }),
      ok("order_status", { order: { order_number: "NX-2", status: "processing", items: [], shipment: { status: "in_transit" } } }),
      ok("order_status", { order: "bad" }),
    );
    expect(container.querySelector(".track--cancelled")).not.toBeNull();
    expect(container.querySelectorAll(".card--order")).toHaveLength(4);
  });

  it("renders order lists with optional customer and total columns", () => {
    const { container } = show(ok("my_orders", { orders: [order] }), ok("search_orders", { orders: [{ order_number: "NX-9", status: "delivered", placed_at: "d" }] }), ok("my_orders", { orders: [] }));
    expect(container.querySelectorAll("table")).toHaveLength(2);
    expect(container).toHaveTextContent("Ana");
  });

  it("limits long tables", () => {
    const orders = Array.from({ length: 15 }, (_, i) => ({ order_number: `NX-${i}`, status: "open", placed_at: "d" }));
    show(ok("my_orders", { orders }));
    expect(screen.getByText("3 more not shown")).toBeInTheDocument();
  });

  it("renders finance cards", () => {
    const { container } = show(
      ok("list_invoices", { count: 2, total_invoiced: 100, total_outstanding: 40, invoices: [{ invoice: "INV-1", customer: "A", amount: 60, outstanding: 0, status: "paid" }] }),
      ok("customer_balance", { customer: "Ana", outstanding_balance: 10, invoices: [{ invoice: "INV-2", amount: 10, outstanding: 10, status: "open", due: "2026-12-01" }] }),
      ok("revenue_summary", { orders_value: 1, invoiced: 2, collected: 1, outstanding: 1, orders_by_status: { shipped: 3 } }),
      ok("revenue_summary", { orders_value: 1, invoiced: 2, collected: 1, outstanding: 1, orders_by_status: {} }),
    );
    expect(container).toHaveTextContent("INV-2");
    expect(container).toHaveTextContent("shipped");
    expect(screen.getAllByText("Revenue summary", { selector: "h4" })).toHaveLength(2);
  });

  it("renders sales, support, logistics and customer cards", () => {
    const { container } = show(
      ok("sales_summary", { orders_by_status: { open: 1 }, top_products_by_units: [{ name: "P", sku: "S", units: 4 }] }),
      ok("list_open_issues", { issues: [{ order_number: "NX-1", category: "late", description: "slow" }] }),
      ok("list_issues", { issues: [{ order_number: "NX-1", category: "late", status: "open", customer: { name: "Zed" }, description: "slow" }] }),
      ok("my_issues", { issues: [], note: "No such order." }),
      ok("list_open_issues", { issues: [] }),
      ok("shipments_overview", { shipments: [{ order_number: "NX-2", carrier: "C", status: "delayed", eta: null, last_event: "x" }] }),
      ok("delayed_shipments", { shipments: [{ order_number: "NX-3", carrier: "C", status: "delayed", eta: "d", days_late: 4, last_event: "x" }] }),
      ok("shipments_overview", { shipments: [] }),
      ok("low_stock", { low_stock: [{ sku: "S", name: "N", stock: 2 }] }),
      ok("low_stock", { low_stock: [] }),
      ok("customer_profile", { customer: { name: "Ana", email: "a@b.c", city: "Cairo", segment: "vip", lifetime_spend: 1000, recent_orders: [order] } }),
      ok("customer_profile", { customer: "x" }),
      ok("report_order_issue", { order_number: "NX-1", category: "late", status: "open", message: "Recorded" }),
      ok("calculate", { expression: "2*3", result: 6 }),
    );
    expect(container).toHaveTextContent("Zed");
    expect(container).toHaveTextContent("No such order.");
    expect(container).toHaveTextContent("Days late");
    expect(container).toHaveTextContent("2*3 = 6");
  });

  it("renders products, categories, stock check and shipment tracking", () => {
    const { container } = show(
      ok("product_lookup", { products: [{ sku: "S", name: "N", price: 5, currency: "USD", in_stock: true, margin_pct: 20 }] }),
      ok("product_lookup", { products: [] }),
      ok("browse_products", { categories: [{ category: "TVs", products: 2, from_price: 1, to_price: 2 }] }),
      ok("browse_products", { products: [{ sku: "S", name: "N", price: 5, currency: "USD", in_stock: false }] }),
      ok("browse_products", { products: [], note: "No products match." }),
      ok("browse_products", { products: [] }),
      ok("stock_check", { sku: "S", name: "Earbuds", stock: 3, reorder_point: 10, below_reorder_point: true }),
      ok("stock_check", { sku: "S", name: "Earbuds2", stock: 30, reorder_point: 10, below_reorder_point: false }),
      ok("track_shipment", { order_number: "NX-1", order_status: "shipped", shipment: { carrier: "C", tracking_number: "T", status: "in_transit", last_event: "e", eta: "d", overdue: true }, history: [{ at: "2026-11-01T10:00:00", status: "in_transit", event: "left" }] }),
      ok("track_shipment", { order_number: "NX-2", order_status: "processing", shipment: null, message: "Not shipped yet." }),
    );
    expect(container).toHaveTextContent("20%");
    expect(container).toHaveTextContent("TVs");
    expect(container).toHaveTextContent("No products match.");
    expect(container).toHaveTextContent("2026-11-01 10:00");
    expect(container).toHaveTextContent("Not shipped yet.");
    expect(container).toHaveTextContent("overdue");
  });

  it("falls back to a readable generic card for other tools, never raw JSON", () => {
    const { container } = show(
      ok("cancel_order", { order_number: "NX-1", status: "cancelled", message: "Order cancelled.", message_ar: "x", refund: true, note: "n" }),
      ok("list_stock_requests", { requests: Array.from({ length: 14 }, (_, i) => ({ short_id: `r${i}`, type: "stock.reorder", status: "pending", nested: { a: 1 } })) }),
      ok("escalate_issue", { issue_id: "i" }),
    );
    expect(container).toHaveTextContent("Cancel order");
    expect(container).toHaveTextContent("Order cancelled.");
    expect(container).toHaveTextContent("yes");
    expect(container).toHaveTextContent("2 more not shown");
    expect(container.textContent).not.toContain("{");
  });

  it("shows a denied or failed tool as a note", () => {
    show({ tool: "x", ok: false, error: "Not permitted for your role." }, { tool: "y", ok: false });
    expect(screen.getAllByRole("note")).toHaveLength(2);
    expect(screen.getByText("Not permitted for your role.")).toBeInTheDocument();
  });

  it("translates stamps in Arabic", () => {
    localStorage.setItem("nexus_lang", "ar");
    const { container } = render(<LangProvider><Stamp status="delivered" /><Stamp status="in_transit" /><Stamp status="weird_one" /></LangProvider>);
    expect(container).toHaveTextContent("تم التسليم");
    expect(container).toHaveTextContent("weird one");
    localStorage.removeItem("nexus_lang");
  });

  it("styles stamps by status", () => {
    const { container } = render(<><Stamp status="delivered" /><Stamp status="cancelled" /><Stamp status={undefined} /></>);
    expect(container.querySelector(".stamp--ok")).not.toBeNull();
    expect(container.querySelector(".stamp--bad")).not.toBeNull();
    expect(container.querySelector(".stamp--plain")).toHaveTextContent("–");
  });
});
