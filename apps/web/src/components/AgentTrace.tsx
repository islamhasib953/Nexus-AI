import { useCallback, useEffect, useRef, useState } from "react";

import { getRunTrace, Handoff, RunTrace } from "../api/client";
import { useI18n } from "../lib/i18n";
import { ACTORS, approvalIdOf, digest, Digest, gap, isApprovalRequired, kindName, localSummary, modelsFrom, roleName, ROLES } from "../lib/trace";
import { traceText, TraceKey } from "../lib/traceText";
import "./AgentTrace.css";

type TFn = (key: TraceKey, vars?: Record<string, string | number>) => string;
const arrow = (dir: string) => (dir === "rtl" ? "←" : "→");

export function statusWord(d: Digest, status: string | undefined, t: TFn): string {
  if (status === "running" || status === "queued") return d.approvalRequired ? t("sGate") : t("sRunning");
  if (status === "failed") return t("sFailed");
  if (status === "cancelled") return t("sCancelled");
  if (d.approvalRequired && !d.approved) return t("sGate");
  return d.approved ? t("sApproved") : t("sOpen");
}

export function summaryLine(d: Digest, status: string | undefined, t: TFn): string {
  const parts = [d.count === 1 ? t("h1") : t("hN", { n: d.count })];
  if (d.rounds > 0) parts.push(d.rounds === 1 ? t("r1") : t("rN", { n: d.rounds }));
  parts.push(statusWord(d, status, t));
  return parts.join(t("sep"));
}

// Scrolls to the nth approval card rendered in the same message bubble and pulses it.
function goToApproval(from: HTMLElement | null, index: number) {
  const cards = from?.closest("article")?.querySelectorAll<HTMLElement>(".card--approval");
  const card = cards?.[Math.min(index, Math.max(0, (cards?.length ?? 1) - 1))];
  if (!card) return;
  card.scrollIntoView({ behavior: "smooth", block: "center" });
  card.classList.add("trace-pulse");
  setTimeout(() => card.classList.remove("trace-pulse"), 1800);
}

function Row({ h, prev, round, lang, dir, t, approvalIndex }: { h: Handoff; prev?: Handoff; round: boolean; lang: "en" | "ar"; dir: string; t: TFn; approvalIndex: number }) {
  const ref = useRef<HTMLLIElement>(null);
  const back = h.kind === "revision_request";
  const gate = isApprovalRequired(h);
  const wait = gap(prev, h);
  return (
    <>
      {round && <li className="trace__round" aria-hidden="true"><span>{t("round", { n: h.round })}</span></li>}
      <li ref={ref} className={`trace__row trace__row--${h.kind}${back ? " trace__row--back" : ""}${gate ? " trace__row--gate" : ""}`} data-kind={h.kind} data-sequence={h.sequence}>
        <span className="trace__node" aria-hidden="true">{h.sequence}</span>
        <div className="trace__body">
          <p className="trace__route">
            <span className={`actor actor--${h.from_role}`}>{roleName(h.from_role, lang)}</span>
            <i aria-hidden="true">{arrow(dir)}</i>
            <span className={`actor actor--${h.to_role}`}>{roleName(h.to_role, lang)}</span>
            <span className={`kind kind--${h.kind}`}>{kindName(h.kind, lang)}</span>
            {wait && <time className="trace__gap" dir="ltr">{wait}</time>}
          </p>
          <p className="trace__text" dir="auto">{localSummary(h, lang)}</p>
          {back && <p className="trace__flag">{t("sentBack")}</p>}
          {gate && (
            <p className="trace__gatebar">
              <b>{t("gate")}</b>
              {approvalIdOf(h) && <button type="button" className="link" onClick={() => goToApproval(ref.current, approvalIndex)}>{t("gateGo")}</button>}
            </p>
          )}
        </div>
      </li>
    </>
  );
}

export type TraceViewProps = { handoffs: Handoff[]; roles?: RunTrace["roles"]; summary?: RunTrace["summary"]; status?: string; live?: boolean; defaultOpen?: boolean };

export function TraceView({ handoffs, roles, summary, status, live, defaultOpen }: TraceViewProps) {
  const { lang, dir } = useI18n();
  const t: TFn = (k, v) => traceText(lang, k, v);
  const d = digest(handoffs, summary);
  const models = modelsFrom(roles, handoffs);
  const involved = new Set(handoffs.flatMap((h) => [h.from_role, h.to_role]));
  const last = handoffs[handoffs.length - 1];
  const gateIndex = handoffs.map((_, i) => handoffs.slice(0, i + 1).filter(isApprovalRequired).length - 1);
  return (
    <details className={`trace${live ? " trace--live" : ""}${d.sentBack ? " trace--sentback" : ""}`} open={defaultOpen} aria-label={t("title")}>
      <summary>
        <span className="trace__mark" aria-hidden="true"><i /><i /><i /></span>
        <span className="trace__title">{t("title")}</span>
        <span className="trace__line" role="status">{summaryLine(d, status, t)}</span>
        {d.sentBack > 0 && <span className="trace__chip trace__chip--back">{t("sSentBack", { n: d.sentBack })}</span>}
        {d.approvalRequired && <span className="trace__chip trace__chip--gate">{t("sGate")}</span>}
        {live && last && <span className="trace__now" dir="auto" key={last.sequence}>{roleName(last.from_role, lang)} {arrow(dir)} {roleName(last.to_role, lang)}</span>}
      </summary>
      <div className="trace__panel">
        <p className="trace__label">{t("cast")}</p>
        <ul className="trace__cast">
          {ACTORS.filter((a) => (ROLES as readonly string[]).includes(a) || involved.has(a)).map((a) => (
            <li key={a} className={`cast actor--${a}${involved.has(a) ? " cast--on" : ""}`}>
              <b>{roleName(a, lang)}</b>
              {(ROLES as readonly string[]).includes(a) && <small dir="ltr" title={t("model")}>{models[a] ?? t("none")}</small>}
            </li>
          ))}
        </ul>
        <p className="trace__label">{t("steps")}</p>
        <ol className="trace__list">
          {handoffs.map((h, i) => <Row key={h.sequence} h={h} prev={handoffs[i - 1]} round={i === 0 || h.round !== handoffs[i - 1].round} lang={lang} dir={dir} t={t} approvalIndex={gateIndex[i]} />)}
        </ol>
      </div>
    </details>
  );
}

const CACHE = new Map<string, RunTrace>();
export const clearTraceCache = () => CACHE.clear();

// Saved turn: loads GET /runs/{id}/trace. Old runs (empty handoffs) and 404s render nothing.
export function SavedTrace({ runId }: { runId: string }) {
  const { lang } = useI18n();
  const [trace, setTrace] = useState<RunTrace | null>(CACHE.get(runId) ?? null);
  const [state, setState] = useState<"loading" | "ok" | "gone" | "error">(trace ? "ok" : "loading");
  const load = useCallback(() => {
    getRunTrace(runId).then((r) => { CACHE.set(runId, r); setTrace(r); setState("ok"); }, (e: unknown) => setState((e as { status?: number })?.status === 404 ? "gone" : "error"));
  }, [runId]);
  useEffect(() => { if (!CACHE.has(runId)) load(); }, [runId, load]);
  const t: TFn = (k, v) => traceText(lang, k, v);
  if (state === "gone" || (state === "ok" && trace && trace.handoffs.length === 0)) return null;
  if (state === "error") return <p className="trace__note" role="status">{t("failed")} <button type="button" className="link" onClick={() => { setState("loading"); load(); }}>{t("retry")}</button></p>;
  if (!trace) return <p className="trace__note" role="status">{t("loading")}</p>;
  return <TraceView handoffs={trace.handoffs} roles={trace.roles} summary={trace.summary} status={trace.status} />;
}
