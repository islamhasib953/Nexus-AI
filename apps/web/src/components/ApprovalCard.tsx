import { useCallback, useEffect, useRef, useState } from "react";

import { Approval, ApprovalMode, ApiError, approveApproval, declineApproval, listApprovals } from "../api/client";
import { Key, useI18n } from "../lib/i18n";

export type ApprovalInfo = {
  id: string; summary: string; amount?: number | string; currency?: string; threshold?: number; expiresAt?: string; mode?: ApprovalMode; message?: string;
};

const str = (v: unknown) => (typeof v === "string" && v.trim() ? v : undefined);

// Reads the approval_required tool result: {status, approval_id, action, summary, amount, currency, threshold, mode, expires_at, message}.
export function approvalFromData(d: Record<string, unknown>): ApprovalInfo | null {
  const id = str(d.approval_id);
  if (!id) return null;
  const amount = typeof d.amount === "number" || typeof d.amount === "string" ? d.amount : undefined;
  const mode = str(d.mode) as ApprovalMode | undefined;
  return {
    id,
    summary: str(d.summary) ?? str(d.action) ?? "",
    amount,
    currency: str(d.currency),
    threshold: typeof d.threshold === "number" ? d.threshold : undefined,
    expiresAt: str(d.expires_at),
    mode,
    message: str(d.message),
  };
}

export const formatLeft = (ms: number) => {
  const total = Math.max(0, Math.ceil(ms / 1000));
  const h = Math.floor(total / 3600), m = Math.floor((total % 3600) / 60), s = total % 60;
  const mm = String(m).padStart(2, "0"), ss = String(s).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${m}:${ss}`;
};

// The list endpoint can send a timestamp without a zone ("2026-12-01T10:00:00"); it is UTC, so never read it as local time.
export const parseUtc = (value: string) => Date.parse(/(Z|[+-]\d\d:?\d\d)$/i.test(value) ? value : `${value}Z`);

export function useCountdown(expiresAt?: string) {
  const end = expiresAt ? parseUtc(expiresAt) : NaN;
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (Number.isNaN(end)) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [end]);
  return Number.isNaN(end) ? null : end - now;
}

type Phase = "idle" | "approving" | "declining" | "confirmed" | "approved" | "declined" | "decided" | "forbidden" | "expired" | "failed" | "invalid" | "cancelled";
const TERMINAL: Phase[] = ["approved", "declined", "decided", "forbidden", "expired", "failed", "invalid", "cancelled"];
const POLL_MS = 4000;

export const money = (amount: number | string | null | undefined, currency?: string) => {
  if (amount === undefined || amount === null || amount === "") return "";
  const n = typeof amount === "number" ? amount : Number(amount);
  const shown = Number.isFinite(n) ? n.toLocaleString("en-US", { minimumFractionDigits: currency === "units" || currency === "pct" ? 0 : 2, maximumFractionDigits: 2 }) : String(amount);
  return currency ? `${shown} ${currency === "pct" ? "%" : currency}` : shown;
};

// The status the server reports maps onto a card phase.
const fromStatus = (s: string): Phase | null =>
  s === "approved" ? "approved" : s === "declined" ? "declined" : s === "expired" ? "expired" : s === "failed" ? "failed" : s === "invalid" ? "invalid" : s === "cancelled" ? "cancelled" : s === "confirmed" ? "confirmed" : null;

export default function ApprovalCard({ info, onDecided }: { info: ApprovalInfo; onDecided?: () => void }) {
  const { t } = useI18n();
  const left = useCountdown(info.expiresAt);
  const [phase, setPhase] = useState<Phase>("idle");
  const [live, setLive] = useState<Approval | null>(null);
  const [failed, setFailed] = useState(false);
  const [reason, setReason] = useState("");
  const notified = useRef(false);

  const finish = useCallback(() => { if (!notified.current) { notified.current = true; onDecided?.(); } }, [onDecided]);
  const refresh = useCallback((quiet = false) => listApprovals().then((r) => {
    const item = r.items.find((a) => a.id === info.id);
    if (!item) return;
    setLive(item);
    const next = fromStatus(item.status);
    if (next) { setPhase((cur) => (cur === "approving" || cur === "declining" ? cur : next)); if (next !== "confirmed" && !quiet) finish(); }
  }).catch(() => undefined /* keep what the card already knows */), [info.id, finish]);
  useEffect(() => { void refresh(true); }, [refresh]);

  // Where the request is in its life: the requester's own chat only ever sees their own approvals, so before the first read the mode decides.
  const mode = live?.mode ?? info.mode;
  const waiting = phase === "confirmed" || (phase === "idle" && (live ? !live.can_act : mode === "staff_approval"));
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => void refresh(), POLL_MS);
    return () => clearInterval(timer);
  }, [waiting, refresh]);

  const expired = phase === "idle" && left !== null && left <= 0;
  const busy = phase === "approving" || phase === "declining";
  const done = TERMINAL.includes(phase) || expired;
  const approver = live?.acts_as === "approver";

  const decide = async (kind: "approve" | "decline") => {
    if (busy || phase !== "idle") return;
    setFailed(false);
    setReason("");
    setPhase(kind === "approve" ? "approving" : "declining");
    try {
      const res = await (kind === "approve" ? approveApproval : declineApproval)(info.id);
      if (kind === "decline") setPhase("declined");
      else if (res.status === "confirmed") setPhase("confirmed");
      else if (res.status === "failed") setPhase("failed");
      else setPhase("approved");
      if (res.status !== "confirmed") finish();
      else void refresh();
    } catch (e) {
      const status = e instanceof ApiError ? e.status : 0;
      if (status === 403) setPhase("forbidden");
      else if (status === 409 || status === 404) {
        const message = e instanceof ApiError ? e.message : "";
        setReason(message.startsWith("Request failed") ? "" : message);
        if (left !== null && left <= 0) setPhase("expired");
        else { setPhase(/changed|blocks|no longer|integrity/i.test(message) ? "invalid" : "decided"); finish(); }
      } else { setPhase("idle"); setFailed(true); }
    }
  };

  const amount = money(info.amount ?? live?.amount, info.currency ?? live?.currency);
  const threshold = info.threshold ?? live?.threshold;
  const noteKey: Key | "" = phase === "approved" ? "ap.approved" : phase === "declined" ? "ap.declined" : phase === "decided" ? "ap.decided"
    : phase === "forbidden" ? "ap.forbidden" : phase === "expired" || expired ? "ap.expired" : phase === "failed" ? "ap.runFailed" : phase === "invalid" ? "ap.invalid"
    : phase === "cancelled" ? "ap.cancelled" : phase === "confirmed" ? "ap.confirmedWait" : waiting ? "ap.staffWait" : "";
  const hint: Key | "" = done || waiting ? "" : mode === "confirm_staff" ? (approver ? "ap.hintApprover" : "ap.hintConfirmStaff") : mode === "staff_approval" ? "ap.hintApprover" : "ap.hintConfirm";
  const tone = phase === "approved" ? "ok" : phase === "idle" && !expired && !waiting ? "amber" : "plain";
  const confirmLabel = busy && phase === "approving" ? t("ap.confirming") : approver ? t("ap.approve") : t("ap.confirm");
  return (
    <section className={`card card--approval card--approval-${tone}`} aria-label={t("ap.title")} data-phase={expired ? "expired" : waiting && phase === "idle" ? "waiting" : phase} data-mode={mode}>
      <header className="card__head">
        <h4>{t("ap.title")}</h4>
        {left !== null && !done && <span className="stamp stamp--amber" role="timer" dir="ltr">{t("ap.expires", { time: formatLeft(left) })}</span>}
      </header>
      <dl className="kv">
        <div className="kv__wide"><dt>{t("ap.action")}</dt><dd dir="auto">{info.summary || t("ap.defaultAction")}</dd></div>
        {amount && <div><dt>{t("ap.amount")}</dt><dd dir="ltr"><b>{amount}</b></dd></div>}
        {threshold !== undefined && info.amount !== undefined && <div><dt>{t("ap.threshold")}</dt><dd dir="ltr">{money(threshold, info.currency ?? live?.currency)}</dd></div>}
        {mode && <div className="kv__wide"><dt>{t("ap.rule")}</dt><dd>{t(`ap.mode.${mode}` as Key)}</dd></div>}
      </dl>
      {hint && <p className="approval__hint">{t(hint)}</p>}
      {noteKey && <p className={phase === "approved" ? "notice" : phase === "forbidden" || phase === "failed" || phase === "invalid" ? "alert alert--inline" : "approval__note"} role="status">{t(noteKey)}{reason && (phase === "invalid" || phase === "decided") ? ` ${reason}` : ""}</p>}
      {failed && <p className="alert alert--inline" role="alert">{t("ap.failed")}</p>}
      {!done && !waiting && (
        <div className="approval__actions">
          <button type="button" className="btn btn--primary" disabled={busy} aria-busy={phase === "approving"} onClick={() => void decide("approve")}>{confirmLabel}</button>
          <button type="button" className="btn" disabled={busy} aria-busy={phase === "declining"} onClick={() => void decide("decline")}>{phase === "declining" ? t("ap.declining") : t("ap.decline")}</button>
        </div>
      )}
    </section>
  );
}
