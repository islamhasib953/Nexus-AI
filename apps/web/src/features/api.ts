import { ApprovalRequired, json, request } from "../api/client";

export type Step = { key: string; state: "done" | "current" | "todo"; at: string | null };
export type Shipment = { carrier: string; tracking_number: string; status: string; last_event: string; eta: string | null };
export type ReturnInfo = { eligible: boolean; reason?: string; days_left?: number; issue_id?: string };
export type TrackedOrder = { order_number: string; status: string; total: number; currency: string; placed_at: string; steps: Step[]; exception: string | null; shipment: Shipment | null; return: ReturnInfo; events?: { at: string; kind: string; text: string }[] };
export type Address = { id: string; label: string; recipient: string; line1: string; line2: string; city: string; governorate: string; postal_code: string; phone: string; is_default: boolean };
export type Prefs = { language: string; currency: string; contact_channel: string; delivery_window: string; notify_orders: boolean; marketing: boolean };
export type Case = { issue_id: string; short_id: string; kind: string; status: string; order_number: string; description: string; opened_at: string };
export type Product = { sku: string; name: string; category: string; price: number; stock: number };
export type Compare = { products: { sku: string; name: string; category: string; price: number; currency: string; availability: string }[]; specs: { spec: string; values: string[] }[]; same_category: boolean; lowest_price: string; price_gap: number };
export type QuoteRow = { id: string; number: string; status: string; customer: { name: string; email: string; segment: string }; lines: { sku: string; name: string; quantity: number }[]; total: number; discount_pct: number; currency: string; valid_until: string | null; notes: string };
export type Pipeline = { stages: Record<string, { count: number; value: number }>; quotes: QuoteRow[]; win_rate: number | null; open_value: number };
export type Ticket = { issue_id: string; short_id: string; order_number: string; customer: { name: string; segment: string }; category: string; status: string; description: string; priority: string; responded: boolean; resolve_due: string; sla: string; age_hours: number; assignee_id: string | null };
export type Queue = { tickets: Ticket[]; counts: Record<string, number>; targets: Record<string, { first_response_min: number; resolution_hours: number }> };
export type ShipException = { order_number: string; carrier: string; tracking: string; status: string; last_event: string; days_late: number; severity: string; customer: { name: string; city: string }; handled: { resolution: string; note: string } | null };
export type Exceptions = { exceptions: ShipException[]; by_carrier: Record<string, number>; unhandled: number };
export type FinanceQueue = { refunds: { issue_id: string; short_id: string; order_number: string; customer: string; amount: number | null; currency: string; reason: string; waiting_hours: number }[]; invoices: { invoice_number: string; order_number: string; customer: string; outstanding: number; currency: string; days_overdue: number; overdue: boolean }[]; refund_totals: Record<string, number>; overdue_count: number };

export type Written<T> = T | ApprovalRequired;
const P = "/api/v1";
const q = encodeURIComponent;

export const myOrders = () => request<{ orders: TrackedOrder[] }>(`${P}/me/orders`);
export const orderTracking = (n: string) => request<TrackedOrder>(`${P}/me/orders/${q(n)}/tracking`);
export const myAddresses = () => request<{ addresses: Address[] }>(`${P}/me/addresses`);
export const addAddress = (b: Omit<Address, "id">) => request<Written<{ address: Address }>>(`${P}/me/addresses`, json("POST", b));
export const deleteAddress = (id: string) => request<Written<{ deleted: boolean }>>(`${P}/me/addresses/${q(id)}`, { method: "DELETE" });
export const makeDefaultAddress = (id: string) => request<Written<{ address: Address }>>(`${P}/me/addresses/${q(id)}`, json("PATCH", { is_default: true }));
export const getPrefs = () => request<{ preferences: Prefs }>(`${P}/me/preferences`);
export const putPrefs = (b: Partial<Prefs>) => request<Written<{ preferences: Prefs }>>(`${P}/me/preferences`, json("PUT", b));
export const myCases = () => request<{ cases: Case[] }>(`${P}/me/returns`);
export const openCase = (b: { order_number: string; kind: "return" | "exchange"; reason: string; condition: string; exchange_sku?: string }) => request<Written<Record<string, unknown>>>(`${P}/me/returns`, json("POST", b));
export const listProducts = (text = "") => request<{ products: Product[] }>(`${P}/products?q=${q(text)}`);
export const compareProducts = (skus: string[]) => request<Compare>(`${P}/products/compare?skus=${q(skus.join(","))}`);

export const quotePipeline = () => request<Pipeline>(`${P}/staff/quotes`);
export const createQuote = (b: { customer: string; items: { sku: string; quantity: number }[]; discount_pct: number; notes: string }) => request<Written<{ quote: QuoteRow }>>(`${P}/staff/quotes`, json("POST", b));
export const sendQuote = (n: string) => request<Written<{ quote: QuoteRow }>>(`${P}/staff/quotes/${q(n)}/send`, { method: "POST" });
export const quoteOutcome = (n: string, outcome: "accepted" | "declined") => request<Written<{ quote: QuoteRow }>>(`${P}/staff/quotes/${q(n)}/outcome`, json("POST", { outcome }));
export const supportQueue = () => request<Queue>(`${P}/staff/support/queue`);
export const triageTicket = (id: string, b: { priority?: string; assign_to_me?: boolean; first_response?: boolean }) => request<Written<Record<string, unknown>>>(`${P}/staff/support/tickets/${q(id)}/triage`, json("POST", b));
export const setTicketStatus = (id: string, status: string, customer_message = "") => request<Written<Record<string, unknown>>>(`${P}/staff/support/tickets/${q(id)}/status`, json("POST", { status, customer_message }));
export const shipmentExceptions = () => request<Exceptions>(`${P}/staff/logistics/exceptions`);
export const resolveException = (order: string, resolution: string, note: string) => request<Written<Record<string, unknown>>>(`${P}/staff/logistics/exceptions/${q(order)}/resolve`, json("POST", { resolution, note }));
export const financeQueue = () => request<FinanceQueue>(`${P}/staff/finance/queue`);
export const decideRefund = (id: string, decision: "approve" | "reject", note = "") => request<Written<Record<string, unknown>>>(`${P}/staff/finance/refunds/${q(id)}/decision`, json("POST", { decision, note }));
