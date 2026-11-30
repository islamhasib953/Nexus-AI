import { FormEvent, useCallback, useState } from "react";

import { Stamp } from "../components/ToolCards";
import * as api from "./api";
import { FKey, useFt } from "./i18n";
import { cash, Loading, useLoad, useWrite, when } from "./shared";

function Timeline({ order }: { order: api.TrackedOrder }) {
  const { ft, lang } = useFt();
  const note = order.exception === "cancelled" ? "o.cancelled" : order.exception === "lost" ? "o.lost" : order.exception === "returned" ? "o.returned" : null;
  return (
    <div className="tl">
      <ol className="tl__steps" aria-label={order.order_number}>
        {order.steps.map((s) => (
          <li key={s.key} className={`tl__step tl__step--${s.state}`} aria-current={s.state === "current" ? "step" : undefined}>
            <i /><span>{ft(`o.step.${s.key}` as FKey)}</span>{s.at && <small>{when(s.at, lang)}</small>}
          </li>
        ))}
      </ol>
      {note && <p className="tl__alert" role="status">{ft(note)}</p>}
      {order.shipment && <p className="muted small" dir="auto">{order.shipment.carrier} · <code>{order.shipment.tracking_number}</code> · {order.shipment.last_event}{order.shipment.eta ? ` · ${ft("o.eta", { date: when(order.shipment.eta, lang) })}` : ""}</p>}
    </div>
  );
}

function ReturnForm({ order, onDone }: { order: api.TrackedOrder; onDone: () => void }) {
  const { ft } = useFt();
  const [kind, setKind] = useState<"return" | "exchange">("return");
  const [reason, setReason] = useState("");
  const [condition, setCondition] = useState("unopened");
  const [sku, setSku] = useState("");
  const products = useLoad(api.listProducts);
  const [sent, setSent] = useState(false);
  const { run, notice } = useWrite(() => { setSent(true); onDone(); });
  const submit = (e: FormEvent) => { e.preventDefault(); void run(() => api.openCase({ order_number: order.order_number, kind, reason, condition, exchange_sku: kind === "exchange" ? sku : undefined })); };
  return (
    <form className="deskform" onSubmit={submit} aria-label={ft("o.return")}>
      <p className="hint">{ft("o.daysLeft", { n: order.return.days_left ?? 0 })}</p>
      <div className="row">
        <button type="button" className={kind === "return" ? "btn btn--on" : "btn"} aria-pressed={kind === "return"} onClick={() => setKind("return")}>{ft("o.kindReturn")}</button>
        <button type="button" className={kind === "exchange" ? "btn btn--on" : "btn"} aria-pressed={kind === "exchange"} onClick={() => setKind("exchange")}>{ft("o.kindExchange")}</button>
      </div>
      <label>{ft("o.reason")}<input dir="auto" required value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      <label>{ft("o.condition")}<select value={condition} onChange={(e) => setCondition(e.target.value)}>{["unopened", "opened", "defective"].map((c) => <option key={c} value={c}>{ft(`o.${c}` as FKey)}</option>)}</select></label>
      {kind === "exchange" && <label>{ft("o.replacement")}<select required value={sku} onChange={(e) => setSku(e.target.value)}><option value="">{ft("o.pick")}</option>{products.data?.products.map((p) => <option key={p.sku} value={p.sku}>{p.name} · {cash(p.price, "EGP")}</option>)}</select></label>}
      <button className="btn btn--primary" type="submit">{ft("o.send")}</button>
      {sent && <p className="notice" role="status">{ft("d.saved")}</p>}
      {notice}
    </form>
  );
}

function Orders() {
  const { ft, lang } = useFt();
  const orders = useLoad(api.myOrders);
  const cases = useLoad(api.myCases);
  const [open, setOpen] = useState("");
  const [form, setForm] = useState("");
  const refresh = () => { void orders.reload(); void cases.reload(); };
  if (!orders.data) return <Loading error={orders.error} retry={() => void orders.reload()} />;
  return (
    <div className="deskgrid">
      {orders.data.orders.length === 0 && <p className="muted empty-note">{ft("o.empty")}</p>}
      {orders.data.orders.map((o) => (
        <article key={o.order_number} className="deskcard">
          <header><div><h3>{o.order_number}</h3><p className="muted small">{ft("o.placed", { date: when(o.placed_at, lang) })} · <span dir="ltr">{cash(o.total, o.currency)}</span></p></div><Stamp status={o.status} /></header>
          <Timeline order={o} />
          <div className="row">
            <button type="button" className="link" aria-expanded={open === o.order_number} onClick={() => setOpen(open === o.order_number ? "" : o.order_number)}>{open === o.order_number ? ft("o.hide") : ft("o.track")}</button>
            {o.return.eligible ? <button type="button" className="link" onClick={() => setForm(form === o.order_number ? "" : o.order_number)}>{ft("o.return")}</button> : o.status === "delivered" && <small className="muted" dir="auto">{ft("o.notEligible")}: {o.return.reason}</small>}
          </div>
          {open === o.order_number && <Events number={o.order_number} />}
          {form === o.order_number && <ReturnForm order={o} onDone={refresh} />}
        </article>
      ))}
      {cases.data && cases.data.cases.length > 0 && (
        <section className="deskcard"><h3>{ft("o.cases")}</h3>
          <ul className="plain">{cases.data.cases.map((c) => <li key={c.issue_id}><Stamp status={c.status} /> <strong>{c.kind}</strong> {c.order_number} <span className="muted small" dir="auto">{c.description}</span></li>)}</ul>
        </section>
      )}
    </div>
  );
}

function Events({ number }: { number: string }) {
  const { ft, lang } = useFt();
  const t = useLoad(useCallback(() => api.orderTracking(number), [number]));
  if (!t.data) return <Loading error={t.error} retry={() => void t.reload()} />;
  return <ul className="plain events" aria-label={ft("o.updates")}>{(t.data.events ?? []).map((e, i) => <li key={i}><small className="muted">{when(e.at, lang)}</small> <span dir="auto">{e.text}</span></li>)}</ul>;
}

const EMPTY: Omit<api.Address, "id"> = { label: "", recipient: "", line1: "", line2: "", city: "", governorate: "", postal_code: "", phone: "", is_default: false };

function Addresses() {
  const { ft } = useFt();
  const list = useLoad(api.myAddresses);
  const [draft, setDraft] = useState(EMPTY);
  const { run, notice } = useWrite(() => { setDraft(EMPTY); void list.reload(); });
  if (!list.data) return <Loading error={list.error} retry={() => void list.reload()} />;
  const field = (key: keyof typeof EMPTY, label: FKey, required = false) => <label>{ft(label)}<input dir="auto" required={required} value={String(draft[key])} onChange={(e) => setDraft({ ...draft, [key]: e.target.value })} /></label>;
  return (
    <div className="deskgrid">
      {list.data.addresses.length === 0 && <p className="muted empty-note">{ft("a.empty")}</p>}
      {list.data.addresses.map((a) => (
        <article key={a.id} className="deskcard">
          <header><h3 dir="auto">{a.label}</h3>{a.is_default && <span className="stamp stamp--ok">{ft("a.default")}</span>}</header>
          <p dir="auto">{a.recipient}<br />{a.line1}{a.line2 ? `, ${a.line2}` : ""}<br />{a.city}{a.governorate ? `, ${a.governorate}` : ""} {a.postal_code}</p>
          <div className="row">
            {!a.is_default && <button type="button" className="link" onClick={() => void run(() => api.makeDefaultAddress(a.id))}>{ft("a.makeDefault")}</button>}
            <button type="button" className="link link--danger" aria-label={`${ft("a.delete")} ${a.label}`} onClick={() => void run(() => api.deleteAddress(a.id))}>{ft("a.delete")}</button>
          </div>
        </article>
      ))}
      <form className="deskcard deskform" aria-label={ft("a.add")} onSubmit={(e) => { e.preventDefault(); void run(() => api.addAddress(draft)); }}>
        <h3>{ft("a.add")}</h3>
        {field("label", "a.label", true)}{field("recipient", "a.recipient", true)}{field("line1", "a.line1", true)}{field("line2", "a.line2")}{field("city", "a.city", true)}{field("governorate", "a.governorate")}{field("postal_code", "a.postal")}{field("phone", "a.phone")}
        <button className="btn btn--primary" type="submit">{ft("a.save")}</button>
        {notice}
      </form>
    </div>
  );
}

function Preferences() {
  const { ft } = useFt();
  const prefs = useLoad(api.getPrefs);
  const [draft, setDraft] = useState<api.Prefs | null>(null);
  const [saved, setSaved] = useState(false);
  const { run, notice } = useWrite(() => setSaved(true));
  const current = draft ?? prefs.data?.preferences ?? null;
  if (!current) return <Loading error={prefs.error} retry={() => void prefs.reload()} />;
  const set = (patch: Partial<api.Prefs>) => { setSaved(false); setDraft({ ...current, ...patch }); };
  const select = (key: "language" | "currency" | "contact_channel" | "delivery_window", label: FKey, options: [string, FKey | string][]) => (
    <label>{ft(label)}<select value={current[key]} onChange={(e) => set({ [key]: e.target.value })}>{options.map(([v, l]) => <option key={v} value={v}>{l.includes(".") ? ft(l as FKey) : l}</option>)}</select></label>
  );
  return (
    <form className="deskcard deskform" aria-label={ft("p.title")} onSubmit={(e) => { e.preventDefault(); void run(() => api.putPrefs(current)); }}>
      {select("language", "p.language", [["en", "English"], ["ar", "العربية"]])}
      {select("currency", "p.currency", [["EGP", "EGP"], ["USD", "USD"]])}
      {select("contact_channel", "p.channel", [["email", "p.email"], ["sms", "p.sms"], ["whatsapp", "p.whatsapp"]])}
      {select("delivery_window", "p.window", [["any", "p.any"], ["morning", "p.morning"], ["afternoon", "p.afternoon"], ["evening", "p.evening"]])}
      <label className="check"><input type="checkbox" checked={current.notify_orders} onChange={(e) => set({ notify_orders: e.target.checked })} />{ft("p.notify")}</label>
      <label className="check"><input type="checkbox" checked={current.marketing} onChange={(e) => set({ marketing: e.target.checked })} />{ft("p.marketing")}</label>
      <button className="btn btn--primary" type="submit">{ft("p.save")}</button>
      {saved && <p className="notice" role="status">{ft("d.saved")}</p>}
      {notice}
    </form>
  );
}

export function CompareTool() {
  const { ft } = useFt();
  const products = useLoad(api.listProducts);
  const [picked, setPicked] = useState<string[]>([]);
  const [result, setResult] = useState<api.Compare | null>(null);
  const [error, setError] = useState("");
  const names = new Map((products.data?.products ?? []).map((p) => [p.sku, p.name]));
  const go = async () => { setError(""); try { setResult(await api.compareProducts(picked)); } catch (e) { setResult(null); setError(e instanceof Error ? e.message : "Request failed"); } };
  return (
    <div className="deskcard compare">
      <p className="hint">{ft("c.hint")}</p>
      <div className="row">
        <select aria-label={ft("c.add")} value="" disabled={picked.length >= 4} onChange={(e) => { if (e.target.value) setPicked([...picked, e.target.value]); setResult(null); }}>
          <option value="">{ft("c.add")}</option>
          {products.data?.products.filter((p) => !picked.includes(p.sku)).map((p) => <option key={p.sku} value={p.sku}>{p.name}</option>)}
        </select>
        <button type="button" className="btn btn--primary" disabled={picked.length < 2} onClick={() => void go()}>{ft("c.go")}</button>
      </div>
      <div className="chips">{picked.map((s) => <button key={s} type="button" className="chip" aria-label={ft("c.remove", { name: names.get(s) ?? s })} onClick={() => { setPicked(picked.filter((x) => x !== s)); setResult(null); }}>{names.get(s) ?? s} ✕</button>)}</div>
      {error && <p className="alert" role="alert">{error}</p>}
      {result && (
        <div className="table-wrap"><table className="table compare__table">
          <thead><tr><th />{result.products.map((p) => <th key={p.sku} dir="auto">{p.name}</th>)}</tr></thead>
          <tbody>
            <tr><th>{ft("c.price")}</th>{result.products.map((p) => <td key={p.sku} dir="ltr" className={p.sku === result.lowest_price ? "best" : ""}>{cash(p.price, p.currency)}{p.sku === result.lowest_price && <small> {ft("c.lowest")}</small>}</td>)}</tr>
            <tr><th>{ft("c.stock")}</th>{result.products.map((p) => <td key={p.sku}>{ft(`c.${p.availability}` as FKey)}</td>)}</tr>
            {result.specs.map((s) => <tr key={s.spec}><th>{s.spec}</th>{s.values.map((v, i) => <td key={i} dir="auto">{v || "–"}</td>)}</tr>)}
          </tbody>
        </table></div>
      )}
      {result && !result.same_category && <p className="hint">{ft("c.mixed")}</p>}
      {result && <p className="hint">{ft("c.gap", { amount: cash(result.price_gap, "EGP") })}</p>}
    </div>
  );
}

export default function CustomerDesk({ tab }: { tab: string }) {
  return tab === "addresses" ? <Addresses /> : tab === "prefs" ? <Preferences /> : tab === "compare" ? <CompareTool /> : <Orders />;
}
