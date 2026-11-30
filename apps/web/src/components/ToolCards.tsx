import { ReactNode } from "react";

import type { ToolResult } from "../api/client";
import { Key, useI18n } from "../lib/i18n";
import ApprovalCard, { approvalFromData } from "./ApprovalCard";

type Row = Record<string, unknown>;
type T = (key: Key, vars?: Record<string, string | number>) => string;

const isRow = (v: unknown): v is Row => typeof v === "object" && v !== null && !Array.isArray(v);
const rows = (v: unknown): Row[] => (Array.isArray(v) ? v.filter(isRow) : []);
const text = (v: unknown) => (v === null || v === undefined || v === "" ? "–" : String(v));
const money = (v: unknown, currency?: unknown) => {
  if (typeof v !== "number") return text(v);
  const n = v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return currency ? `${n} ${String(currency)}` : n;
};

const STATUS_TONE: Record<string, string> = {
  delivered: "ok", approved: "ok", paid: "ok", resolved: "ok", closed: "ok", in_stock: "ok",
  shipped: "amber", in_transit: "amber", processing: "amber", open: "amber", pending: "amber", confirmed: "amber", executing: "amber", packed: "amber", partial: "amber",
  cancelled: "bad", canceled: "bad", overdue: "bad", failed: "bad", declined: "bad", expired: "bad", invalid: "bad", delayed: "bad",
};
const STATUS_AR: Record<string, string> = {
  delivered: "تم التسليم", paid: "مدفوعة", resolved: "تم الحل", closed: "مغلقة", in_stock: "متوفر", shipped: "تم الشحن", in_transit: "قيد النقل",
  processing: "قيد المعالجة", open: "مفتوحة", pending: "قيد الانتظار", confirmed: "تم التأكيد", executing: "قيد التنفيذ", approved: "تمت الموافقة", declined: "مرفوض", expired: "منتهي", invalid: "غير صالح", packed: "قيد التجهيز", partial: "جزئية", cancelled: "ملغى", canceled: "ملغى",
  overdue: "متأخرة", failed: "فشل", delayed: "متأخرة", late: "تأخير", damaged: "تالف", return: "إرجاع", escalated: "مصعّدة",
};
export function Stamp({ status }: { status: unknown }) {
  const { lang } = useI18n();
  const raw = String(status ?? "").toLowerCase();
  const label = lang === "ar" && STATUS_AR[raw] ? STATUS_AR[raw] : raw.replace(/_/g, " ");
  return <span className={`stamp stamp--${STATUS_TONE[raw] ?? "plain"}`}>{label || "–"}</span>;
}

function Card({ title, aside, children, kind }: { title: string; aside?: ReactNode; children: ReactNode; kind: string }) {
  return (
    <section className={`card card--${kind}`} aria-label={title}>
      <header className="card__head"><h4>{title}</h4>{aside}</header>
      {children}
    </section>
  );
}

type Col = { key: string; label: Key; render?: (row: Row) => ReactNode; numeric?: boolean };
function DataTable({ cols, data, t, limit = 12 }: { cols: Col[]; data: Row[]; t: T; limit?: number }) {
  const shown = data.slice(0, limit);
  return (
    <div className="card__scroll">
      <table className="grid">
        <thead><tr>{cols.map((c) => <th key={c.key} className={c.numeric ? "num" : undefined}>{t(c.label)}</th>)}</tr></thead>
        <tbody>
          {shown.map((r, i) => (
            <tr key={i}>{cols.map((c) => <td key={c.key} className={c.numeric ? "num" : undefined} dir={c.numeric ? "ltr" : "auto"}>{c.render ? c.render(r) : text(r[c.key])}</td>)}</tr>
          ))}
        </tbody>
      </table>
      {data.length > shown.length && <p className="card__more">{t("card.more", { n: data.length - shown.length })}</p>}
    </div>
  );
}

const STEPS = ["ordered", "packed", "shipped", "delivered"] as const;
function stepIndex(order: Row, shipment?: Row): number {
  const status = String(order.status ?? "").toLowerCase();
  const ship = String(shipment?.status ?? "").toLowerCase();
  if (status === "delivered" || ship === "delivered") return 3;
  if (status === "shipped" || ship === "in_transit" || ship === "shipped") return 2;
  if (status === "processing" || status === "packed") return 1;
  return 0;
}

export function OrderCard({ order, t }: { order: Row; t: T }) {
  const items = rows(order.items);
  const shipment = isRow(order.shipment) ? order.shipment : undefined;
  const customer = isRow(order.customer) ? order.customer : undefined;
  const cancelled = String(order.status).toLowerCase() === "cancelled";
  const step = stepIndex(order, shipment);
  const hasPrice = items.some((i) => i.unit_price !== undefined);
  return (
    <Card kind="order" title={`${t("card.order")} ${text(order.order_number)}`} aside={<Stamp status={order.status} />}>
      <p className="card__sub">{t("card.placed", { date: text(order.placed_at) })}{customer ? ` · ${text(customer.name)}` : ""}</p>
      {cancelled ? <p className="track track--cancelled">{t("card.cancelled")}</p> : (
        <ol className="track" aria-label={t("card.shipment")}>
          {STEPS.map((s, i) => <li key={s} className={i <= step ? "on" : ""} aria-current={i === step ? "step" : undefined}><i />{t(`card.step.${s}` as Key)}</li>)}
        </ol>
      )}
      <table className="grid">
        <thead><tr><th>{t("card.items")}</th><th className="num">{t("card.qty")}</th>{hasPrice && <th className="num">{t("card.price")}</th>}</tr></thead>
        <tbody>{items.map((i, n) => <tr key={n}><td dir="auto">{text(i.name)}<small>{text(i.sku)}</small></td><td className="num" dir="ltr">{text(i.quantity)}</td>{hasPrice && <td className="num" dir="ltr">{money(i.unit_price)}</td>}</tr>)}</tbody>
      </table>
      {order.total !== undefined && <p className="card__total"><span>{t("card.total")}</span><b dir="ltr">{money(order.total, order.currency)}</b></p>}
      {shipment && (
        <dl className="kv">
          <div><dt>{t("card.carrier")}</dt><dd>{text(shipment.carrier)}</dd></div>
          <div><dt>{t("card.tracking")}</dt><dd dir="ltr">{text(shipment.tracking_number)}</dd></div>
          <div><dt>{t("card.status")}</dt><dd><Stamp status={shipment.status} /></dd></div>
          {shipment.eta ? <div><dt>{t("card.etaCol")}</dt><dd dir="ltr">{text(shipment.eta)}</dd></div> : null}
          <div className="kv__wide"><dt>{t("card.lastEvent")}</dt><dd dir="auto">{text(shipment.last_event)}</dd></div>
        </dl>
      )}
    </Card>
  );
}

const ORDER_COLS: Col[] = [
  { key: "order_number", label: "card.order" },
  { key: "status", label: "card.status", render: (r) => <Stamp status={r.status} /> },
  { key: "placed_at", label: "card.placedCol" },
];
function OrdersCard({ data, t }: { data: Row[]; t: T }) {
  const cols = [...ORDER_COLS];
  if (data.some((r) => isRow(r.customer))) cols.splice(1, 0, { key: "customer", label: "card.customer", render: (r) => text(isRow(r.customer) ? r.customer.name : "") });
  if (data.some((r) => r.total !== undefined)) cols.push({ key: "total", label: "card.total", numeric: true, render: (r) => money(r.total, r.currency) });
  return <Card kind="table" title={`${t("card.orders")} (${data.length})`}><DataTable cols={cols} data={data} t={t} /></Card>;
}

function Metrics({ items }: { items: { label: string; value: string }[] }) {
  return <dl className="metrics-strip">{items.map((m) => <div key={m.label}><dt>{m.label}</dt><dd dir="ltr">{m.value}</dd></div>)}</dl>;
}

function ByStatus({ data, t }: { data: Row; t: T }) {
  const entries = Object.entries(data);
  if (!entries.length) return null;
  return <div className="chips" aria-label={t("card.byStatus")}>{entries.map(([k, v]) => <span key={k} className="chip-count"><Stamp status={k} /> <b dir="ltr">{text(v)}</b></span>)}</div>;
}

const INVOICE_COLS: Col[] = [
  { key: "invoice", label: "card.invoice" },
  { key: "amount", label: "card.amount", numeric: true, render: (r) => money(r.amount) },
  { key: "outstanding", label: "card.outstanding", numeric: true, render: (r) => money(r.outstanding) },
  { key: "status", label: "card.status", render: (r) => <Stamp status={r.status} /> },
];

export function ToolCard({ result, onDecided }: { result: ToolResult; onDecided?: () => void }) {
  const { t, lang } = useI18n();
  if (result.data?.status === "approval_required") {
    const info = approvalFromData(result.data);
    if (info) return <ApprovalCard info={info} onDecided={onDecided} />;
  }
  if (!result.ok) return <aside className="card card--denied" role="note"><b>{t("card.denied")}</b> <span dir="auto">{text(result.error)}</span></aside>;
  const d = result.data ?? {};
  switch (result.tool) {
    case "order_status":
      return isRow(d.order) ? <OrderCard order={d.order} t={t} /> : null;
    case "my_orders":
    case "search_orders":
      return rows(d.orders).length ? <OrdersCard data={rows(d.orders)} t={t} /> : null;
    case "list_invoices": {
      const cols = [...INVOICE_COLS];
      cols.splice(1, 0, { key: "customer", label: "card.customer" });
      return (
        <Card kind="table" title={`${t("card.invoices")} (${text(d.count ?? rows(d.invoices).length)})`}>
          <Metrics items={[{ label: t("card.invoiced"), value: money(d.total_invoiced) }, { label: t("card.outstanding"), value: money(d.total_outstanding) }]} />
          <DataTable cols={cols} data={rows(d.invoices)} t={t} />
        </Card>
      );
    }
    case "customer_balance":
      return (
        <Card kind="table" title={text(d.customer)} aside={<span className="card__big" dir="ltr">{money(d.outstanding_balance)}</span>}>
          <p className="card__sub">{t("card.balance")}</p>
          <DataTable cols={[...INVOICE_COLS.slice(0, 1), { key: "due", label: "card.due" }, ...INVOICE_COLS.slice(1)]} data={rows(d.invoices)} t={t} />
        </Card>
      );
    case "revenue_summary":
      return (
        <Card kind="metrics" title={t("card.revenue")}>
          <Metrics items={[
            { label: t("card.ordersValue"), value: money(d.orders_value) }, { label: t("card.invoiced"), value: money(d.invoiced) },
            { label: t("card.collected"), value: money(d.collected) }, { label: t("card.outstanding"), value: money(d.outstanding) },
          ]} />
          {isRow(d.orders_by_status) && <ByStatus data={d.orders_by_status} t={t} />}
        </Card>
      );
    case "sales_summary":
      return (
        <Card kind="table" title={t("card.topProducts")}>
          {isRow(d.orders_by_status) && <ByStatus data={d.orders_by_status} t={t} />}
          <DataTable cols={[{ key: "name", label: "card.product" }, { key: "sku", label: "card.sku" }, { key: "units", label: "card.units", numeric: true }]} data={rows(d.top_products_by_units)} t={t} />
        </Card>
      );
    case "list_open_issues":
    case "list_issues":
    case "my_issues": {
      const issues = rows(d.issues);
      if (!issues.length) return typeof d.note === "string" ? <aside className="card card--denied" role="note" dir="auto">{d.note}</aside> : null;
      const cols: Col[] = [{ key: "order_number", label: "card.order" }, { key: "category", label: "card.category", render: (r) => <Stamp status={r.category} /> }];
      if (issues.some((r) => r.status !== undefined)) cols.push({ key: "status", label: "card.status", render: (r) => <Stamp status={r.status} /> });
      if (issues.some((r) => isRow(r.customer))) cols.push({ key: "customer", label: "card.customer", render: (r) => text(isRow(r.customer) ? r.customer.name : "") });
      cols.push({ key: "description", label: "card.description" });
      return <Card kind="table" title={`${t("card.issues")} (${issues.length})`}><DataTable cols={cols} data={issues} t={t} /></Card>;
    }
    case "shipments_overview":
    case "delayed_shipments": {
      const ships = rows(d.shipments);
      if (!ships.length) return null;
      const cols: Col[] = [{ key: "order_number", label: "card.order" }, { key: "carrier", label: "card.carrier" }, { key: "status", label: "card.status", render: (r) => <Stamp status={r.status} /> }, { key: "eta", label: "card.etaCol", render: (r) => text(r.eta) }];
      if (ships.some((r) => r.days_late !== undefined)) cols.push({ key: "days_late", label: "card.daysLate", numeric: true });
      cols.push({ key: "last_event", label: "card.lastEvent" });
      return <Card kind="table" title={`${t("card.shipments")} (${ships.length})`}><DataTable cols={cols} data={ships} t={t} /></Card>;
    }
    case "track_shipment": {
      const ship = isRow(d.shipment) ? d.shipment : undefined;
      const history = rows(d.history);
      return (
        <Card kind="order" title={`${t("card.order")} ${text(d.order_number)}`} aside={<Stamp status={ship?.status ?? d.order_status} />}>
          {ship ? (
            <dl className="kv">
              <div><dt>{t("card.carrier")}</dt><dd>{text(ship.carrier)}</dd></div>
              <div><dt>{t("card.tracking")}</dt><dd dir="ltr">{text(ship.tracking_number)}</dd></div>
              <div><dt>{t("card.etaCol")}</dt><dd dir="ltr">{text(ship.eta)}{ship.overdue ? <> <Stamp status="overdue" /></> : null}</dd></div>
              <div className="kv__wide"><dt>{t("card.lastEvent")}</dt><dd dir="auto">{text(ship.last_event)}</dd></div>
            </dl>
          ) : <p dir="auto">{text(lang === "ar" ? d.message_ar ?? d.message : d.message)}</p>}
          {history.length > 0 && (
            <ol className="timeline" aria-label={t("card.history")}>
              {history.map((h, i) => <li key={i}><time dir="ltr">{text(h.at).replace("T", " ").slice(0, 16)}</time> <Stamp status={h.status} /> <span dir="auto">{text(h.event)}</span></li>)}
            </ol>
          )}
        </Card>
      );
    }
    case "stock_check":
      return (
        <Card kind="metrics" title={text(d.name)} aside={d.below_reorder_point ? <Stamp status="delayed" /> : <Stamp status="in_stock" />}>
          <p className="card__sub" dir="ltr">{text(d.sku)}</p>
          <Metrics items={[{ label: t("card.stock"), value: text(d.stock) }, { label: "Reorder", value: text(d.reorder_point) }]} />
        </Card>
      );
    case "browse_products": {
      const cats = rows(d.categories);
      if (cats.length) return <Card kind="table" title={t("card.categories")}><DataTable cols={[{ key: "category", label: "card.category" }, { key: "products", label: "card.count", numeric: true }, { key: "from_price", label: "card.from", numeric: true, render: (r) => money(r.from_price) }, { key: "to_price", label: "card.to", numeric: true, render: (r) => money(r.to_price) }]} data={cats} t={t} /></Card>;
      return rows(d.products).length ? <ToolCard result={{ tool: "product_lookup", ok: true, data: d }} /> : (typeof d.note === "string" ? <aside className="card card--denied" role="note" dir="auto">{d.note}</aside> : null);
    }
    case "low_stock":
      return rows(d.low_stock).length ? <Card kind="table" title={t("card.lowStock")}><DataTable cols={[{ key: "sku", label: "card.sku" }, { key: "name", label: "card.product" }, { key: "stock", label: "card.stock", numeric: true }]} data={rows(d.low_stock)} t={t} /></Card> : null;
    case "product_lookup": {
      const products = rows(d.products);
      if (!products.length) return null;
      const cols: Col[] = [{ key: "name", label: "card.product" }, { key: "sku", label: "card.sku" }, { key: "price", label: "card.price", numeric: true, render: (r) => money(r.price, r.currency) }, { key: "in_stock", label: "card.stock", render: (r) => <Stamp status={r.in_stock ? "in_stock" : "cancelled"} /> }];
      if (products.some((p) => p.margin_pct !== undefined)) cols.push({ key: "margin_pct", label: "card.margin", numeric: true, render: (r) => `${text(r.margin_pct)}%` });
      return <Card kind="table" title={t("card.products")}><DataTable cols={cols} data={products} t={t} /></Card>;
    }
    case "customer_profile":
      return isRow(d.customer) ? (
        <Card kind="profile" title={text(d.customer.name)} aside={<Stamp status={d.customer.segment} />}>
          <p className="card__sub" dir="ltr">{text(d.customer.email)} · {text(d.customer.city)}</p>
          {d.customer.lifetime_spend !== undefined && <Metrics items={[{ label: t("card.lifetime"), value: money(d.customer.lifetime_spend) }]} />}
          <DataTable cols={ORDER_COLS} data={rows(d.customer.recent_orders)} t={t} />
        </Card>
      ) : null;
    case "report_order_issue":
      return <Card kind="issue" title={t("card.issueOpened")} aside={<Stamp status={d.status} />}><p className="card__sub" dir="auto">{text(d.order_number)} · {text(d.category)}</p><p dir="auto">{text(d.message)}</p></Card>;
    case "calculate":
      return <Card kind="calc" title={t("card.calc")}><p className="card__calc" dir="ltr">{text(d.expression)} = <b>{text(d.result)}</b></p></Card>;
    default:
      return <GenericCard tool={result.tool} data={d} lang={lang} t={t} />;
  }
}

const humanize = (name: string) => name.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
const scalar = (v: unknown): v is string | number | boolean => ["string", "number", "boolean"].includes(typeof v);

// Fallback for tools without a dedicated card: a table for row lists, key/value pairs for everything else. Never raw JSON.
function GenericCard({ tool, data, lang, t }: { tool: string; data: Row; lang: string; t: T }) {
  const lists = Object.entries(data).filter(([, v]) => rows(v).length > 0);
  const facts = Object.entries(data).filter(([k, v]) => scalar(v) && !k.endsWith("_ar") && k !== "message" && k !== "note");
  const message = lang === "ar" ? (data.message_ar ?? data.message) : data.message;
  const status = data.status;
  return (
    <Card kind="generic" title={humanize(tool)} aside={status !== undefined ? <Stamp status={status} /> : undefined}>
      {scalar(message) && <p dir="auto">{String(message)}</p>}
      {facts.length > 0 && (
        <dl className="kv">{facts.filter(([k]) => k !== "status").slice(0, 10).map(([k, v]) => <div key={k}><dt>{humanize(k)}</dt><dd dir="auto">{typeof v === "boolean" ? (v ? "yes" : "no") : String(v)}</dd></div>)}</dl>
      )}
      {lists.map(([k, list]) => {
        const items = rows(list);
        const keys = Object.keys(items[0]).filter((c) => items.some((r) => scalar(r[c]) || r[c] === null)).slice(0, 6);
        return (
          <div key={k} className="card__scroll">
            <table className="grid"><caption>{humanize(k)}</caption><thead><tr>{keys.map((c) => <th key={c}>{humanize(c)}</th>)}</tr></thead>
              <tbody>{items.slice(0, 12).map((r, i) => <tr key={i}>{keys.map((c) => <td key={c} dir="auto">{c === "status" ? <Stamp status={r[c]} /> : text(r[c])}</td>)}</tr>)}</tbody></table>
            {items.length > 12 && <p className="card__more">{t("card.more", { n: items.length - 12 })}</p>}
          </div>
        );
      })}
    </Card>
  );
}

export default function ToolCards({ results, onDecided }: { results: ToolResult[]; onDecided?: () => void }) {
  if (!results.length) return null;
  return <div className="cards">{results.map((r, i) => <ToolCard key={i} result={r} onDecided={onDecided} />)}</div>;
}
