import { FormEvent, useState } from "react";

import { Stamp } from "../components/ToolCards";
import * as api from "./api";
import { FKey, useFt } from "./i18n";
import { cash, Loading, useLoad, useWrite, when } from "./shared";

const STAGES = ["draft", "sent", "accepted", "declined", "expired"] as const;

export function Quotes() {
  const { ft, lang } = useFt();
  const pipe = useLoad(api.quotePipeline);
  const [customer, setCustomer] = useState("");
  const [items, setItems] = useState("");
  const [discount, setDiscount] = useState("0");
  const [notes, setNotes] = useState("");
  const { run, notice } = useWrite(() => { setCustomer(""); setItems(""); setNotes(""); void pipe.reload(); });
  if (!pipe.data) return <Loading error={pipe.error} retry={() => void pipe.reload()} />;
  const parse = () => items.split(",").map((s) => s.trim()).filter(Boolean).map((s) => { const m = /^(.*?)(?:\s*x\s*(\d+))?$/i.exec(s) as RegExpExecArray; return { sku: m[1].trim().toUpperCase(), quantity: Number(m[2]) || 1 }; });
  const create = (e: FormEvent) => { e.preventDefault(); void run(() => api.createQuote({ customer, items: parse(), discount_pct: Number(discount) || 0, notes })); };
  const data = pipe.data;
  return (
    <div>
      <dl className="metrics-strip">
        <div><dt>{ft("q.win")}</dt><dd>{data.win_rate === null ? "–" : `${Math.round(data.win_rate * 100)}%`}</dd></div>
        <div><dt>{ft("q.open")}</dt><dd dir="ltr">{cash(data.open_value, "EGP")}</dd></div>
      </dl>
      {notice}
      <div className="board">
        {STAGES.map((s) => (
          <section key={s} className={`lane lane--${s}`} aria-label={ft(`q.${s}` as FKey)}>
            <h3>{ft(`q.${s}` as FKey)} <span className="count">{data.stages[s].count}</span></h3>
            <p className="muted small" dir="ltr">{cash(data.stages[s].value, "EGP")}</p>
            {data.quotes.filter((q) => q.status === s).map((q) => (
              <article key={q.number} className="qcard">
                <strong>{q.number}</strong> <span dir="auto">{q.customer.name}</span>
                <p className="small muted" dir="ltr">{cash(q.total, q.currency)}{q.discount_pct ? ` (−${q.discount_pct}%)` : ""}</p>
                {q.valid_until && <p className="small muted">{ft("q.validUntil", { date: when(q.valid_until, lang) })}</p>}
                {s === "draft" && <button type="button" className="link" aria-label={`${ft("q.send")} ${q.number}`} onClick={() => void run(() => api.sendQuote(q.number))}>{ft("q.send")}</button>}
                {s === "sent" && <span className="row"><button type="button" className="link" aria-label={`${ft("q.accept")} ${q.number}`} onClick={() => void run(() => api.quoteOutcome(q.number, "accepted"))}>{ft("q.accept")}</button><button type="button" className="link link--danger" aria-label={`${ft("q.decline")} ${q.number}`} onClick={() => void run(() => api.quoteOutcome(q.number, "declined"))}>{ft("q.decline")}</button></span>}
              </article>
            ))}
          </section>
        ))}
      </div>
      <form className="deskcard deskform" onSubmit={create} aria-label={ft("q.new")}>
        <h3>{ft("q.new")}</h3>
        <label>{ft("q.customer")}<input dir="auto" required value={customer} onChange={(e) => setCustomer(e.target.value)} /></label>
        <label>{ft("q.items")}<input dir="ltr" required placeholder="NX-PH-001 x2, NX-AC-003" value={items} onChange={(e) => setItems(e.target.value)} /></label>
        <label>{ft("q.discount")}<input type="number" min="0" max="100" value={discount} onChange={(e) => setDiscount(e.target.value)} /></label>
        <label>{ft("q.notes")}<input dir="auto" value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
        <button className="btn btn--primary" type="submit">{ft("q.create")}</button>
      </form>
    </div>
  );
}

const SLA_TONE: Record<string, string> = { breached: "bad", response_overdue: "bad", at_risk: "amber", on_track: "ok", with_finance: "plain" };

export function Tickets() {
  const { ft, lang } = useFt();
  const queue = useLoad(api.supportQueue);
  const { run, notice } = useWrite(() => void queue.reload());
  if (!queue.data) return <Loading error={queue.error} retry={() => void queue.reload()} />;
  const { counts, targets, tickets } = queue.data;
  const t = (p: string) => `${targets[p]?.first_response_min}m/${targets[p]?.resolution_hours}h`;
  return (
    <div>
      <div className="chips">{Object.keys(SLA_TONE).map((k) => <span key={k} className={`stamp stamp--${SLA_TONE[k]}`}>{ft(`t.${k}` as FKey)} {counts[k] ?? 0}</span>)}</div>
      <p className="hint">{ft("t.target", { a: t("P1"), b: t("P2"), c: t("P3"), d: t("P4") })}</p>
      {notice}
      {tickets.length === 0 && <p className="muted empty-note">{ft("t.empty")}</p>}
      <div className="table-wrap"><table className="table table--stack">
        <tbody>{tickets.map((x) => (
          <tr key={x.issue_id}>
            <td><span className={`prio prio--${x.priority}`}>{x.priority}</span></td>
            <td dir="auto"><strong>{x.order_number}</strong> {x.customer.name}<small>{x.category} · {x.description}</small></td>
            <td><span className={`stamp stamp--${SLA_TONE[x.sla]}`}>{ft(`t.${x.sla}` as FKey)}</span><small>{ft("t.due", { date: when(x.resolve_due, lang) })}</small></td>
            <td><Stamp status={x.status} /></td>
            <td className="approvals__act">
              <select aria-label={`${ft("t.priority")} ${x.order_number}`} value={x.priority} onChange={(e) => void run(() => api.triageTicket(x.issue_id, { priority: e.target.value }))}>{["P1", "P2", "P3", "P4"].map((p) => <option key={p}>{p}</option>)}</select>
              {!x.assignee_id && <button type="button" className="link" onClick={() => void run(() => api.triageTicket(x.issue_id, { assign_to_me: true }))}>{ft("t.take")}</button>}
              {!x.responded && <button type="button" className="link" onClick={() => void run(() => api.triageTicket(x.issue_id, { first_response: true }))}>{ft("t.respond")}</button>}
              {x.status !== "refund_pending" && <button type="button" className="link" aria-label={`${ft("t.resolve")} ${x.order_number}`} onClick={() => void run(() => api.setTicketStatus(x.issue_id, "resolved"))}>{ft("t.resolve")}</button>}
            </td>
          </tr>
        ))}</tbody>
      </table></div>
    </div>
  );
}

const RESOLUTIONS = ["reship", "hold_at_hub", "contact_customer", "claim_carrier"] as const;

function ExceptionRow({ e, run }: { e: api.ShipException; run: (a: () => Promise<unknown>) => Promise<boolean> }) {
  const { ft } = useFt();
  const [resolution, setResolution] = useState<string>("reship");
  const [note, setNote] = useState("");
  return (
    <article className={`deskcard sev sev--${e.severity}`}>
      <header><div><h3>{e.order_number}</h3><p className="muted small" dir="auto">{e.carrier} · {e.customer.name}, {e.customer.city}</p></div><span className={`stamp stamp--${e.severity === "watch" ? "amber" : "bad"}`}>{ft(`s.${e.severity}` as FKey)}</span></header>
      <p dir="auto">{e.last_event}</p>
      <p className="small muted">{ft("s.late", { n: e.days_late })} · <Stamp status={e.status} /></p>
      {e.handled ? <p className="notice" dir="auto">{ft("s.handled", { what: ft(`s.${e.handled.resolution}` as FKey) })}: {e.handled.note}</p> : (
        <form className="row" onSubmit={(ev) => { ev.preventDefault(); void run(() => api.resolveException(e.order_number, resolution, note)).then((ok) => ok && setNote("")); }}>
          <select aria-label={`${ft("s.resolution")} ${e.order_number}`} value={resolution} onChange={(ev) => setResolution(ev.target.value)}>{RESOLUTIONS.map((r) => <option key={r} value={r}>{ft(`s.${r}` as FKey)}</option>)}</select>
          <input dir="auto" required aria-label={`${ft("s.note")} ${e.order_number}`} placeholder={ft("s.note")} value={note} onChange={(ev) => setNote(ev.target.value)} />
          <button className="btn btn--primary" type="submit">{ft("s.apply")}</button>
        </form>
      )}
    </article>
  );
}

export function Shipments() {
  const { ft } = useFt();
  const data = useLoad(api.shipmentExceptions);
  const { run, notice } = useWrite(() => void data.reload());
  if (!data.data) return <Loading error={data.error} retry={() => void data.reload()} />;
  return (
    <div>
      <div className="chips"><span className="stamp stamp--bad">{ft("s.unhandled", { n: data.data.unhandled })}</span>{Object.entries(data.data.by_carrier).map(([c, n]) => <span key={c} className="chip">{c} {n}</span>)}</div>
      {notice}
      {data.data.exceptions.length === 0 && <p className="muted empty-note">{ft("s.empty")}</p>}
      <div className="deskgrid">{data.data.exceptions.map((e) => <ExceptionRow key={e.order_number} e={e} run={run} />)}</div>
    </div>
  );
}

export function Finance() {
  const { ft } = useFt();
  const queue = useLoad(api.financeQueue);
  const { run, notice } = useWrite(() => void queue.reload());
  if (!queue.data) return <Loading error={queue.error} retry={() => void queue.reload()} />;
  const d = queue.data;
  return (
    <div>
      <dl className="metrics-strip">{Object.entries(d.refund_totals).map(([c, n]) => <div key={c}><dt>{ft("f.refunds")}</dt><dd dir="ltr">{cash(n, c)}</dd></div>)}<div><dt>{ft("f.invoices")}</dt><dd>{d.invoices.length}</dd></div></dl>
      {notice}
      <h3 className="sect">{ft("f.refunds")}</h3>
      {d.refunds.length === 0 && <p className="muted empty-note">{ft("f.noRefunds")}</p>}
      {d.refunds.length > 0 && <div className="table-wrap"><table className="table table--rows"><tbody>{d.refunds.map((r) => (
        <tr key={r.issue_id}>
          <td dir="auto"><strong>{r.order_number}</strong> {r.customer}<small>{r.reason}</small></td>
          <td dir="ltr" className="num">{cash(r.amount, r.currency)}<small>{ft("f.waiting", { n: r.waiting_hours })}</small></td>
          <td className="approvals__act">
            <button type="button" className="btn btn--primary" aria-label={`${ft("f.approve")} ${r.order_number}`} onClick={() => void run(() => api.decideRefund(r.issue_id, "approve"))}>{ft("f.approve")}</button>
            <button type="button" className="btn" aria-label={`${ft("f.reject")} ${r.order_number}`} onClick={() => void run(() => api.decideRefund(r.issue_id, "reject", "Not covered by policy"))}>{ft("f.reject")}</button>
          </td>
        </tr>))}</tbody></table></div>}
      <h3 className="sect">{ft("f.invoices")}</h3>
      <div className="table-wrap"><table className="table table--rows"><tbody>{d.invoices.map((i) => (
        <tr key={i.invoice_number}>
          <td><strong>{i.invoice_number}</strong> <span dir="auto">{i.customer}</span></td>
          <td dir="ltr" className="num">{cash(i.outstanding, i.currency)}</td>
          <td>{i.overdue ? <span className="stamp stamp--bad">{ft("f.overdue", { n: i.days_overdue })}</span> : <span className="stamp stamp--plain">{ft("f.dueSoon")}</span>}</td>
        </tr>))}</tbody></table></div>
    </div>
  );
}
