import { useEffect, useState } from "react";

import { ApiError, approveApproval, declineApproval } from "../api/client";
import { Key, useI18n } from "../lib/i18n";

export type ApprovalInfo = {
  id: string; summary: string; amount?: number | string; currency?: string; reason?: string; expiresAt?: string; mode?: string;
};

const str = (v: unknown) => (typeof v === "string" && v.trim() ? v : undefined);

// Reads the approval_required payload. Field names are accepted loosely so the card survives small contract drift.
export function approvalFromData(d: Record<string, unknown>): ApprovalInfo | null {
  const id = str(d.approval_id) ?? str(d.id);
  if (!id) return null;
  const amount = typeof d.amount === "number" || typeof d.amount === "string" ? d.amount : undefined;
  return {
    id,
    summary: str(d.summary) ?? str(d.action_summary) ?? str(d.action) ?? str(d.tool) ?? "",
    amount,
    currency: str(d.currency),
    reason: str(d.reason) ?? str(d.threshold_reason),
    expiresAt: str(d.expires_at),
    mode: str(d.mode),
  };
}

export const formatLeft = (ms: number) => {
  const total = Math.max(0, Math.ceil(ms / 1000));
  const h = Math.floor(total / 3600), m = Math.floor((total % 3600) / 60), s = total % 60;
  const mm = String(m).padStart(2, "0"), ss = String(s).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${m}:${ss}`;
};

export function useCountdown(expiresAt?: string) {
  const end = expiresAt ? Date.parse(expiresAt) : NaN;
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (Number.isNaN(end)) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [end]);
  return Number.isNaN(end) ? null : end - now;
}

type Phase = "idle" | "approving" | "declining" | "approved" | "declined" | "decided" | "forbidden" | "expired";

export const money = (amount: number | string | undefined, currency?: string) => {
  if (amount === undefined || amount === "") return "";
  const n = typeof amount === "number" ? amount : Number(amount);
  const shown = Number.isFinite(n) ? n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : String(amount);
  return currency ? `${shown} ${currency}` : shown;
};

export default function ApprovalCard({ info, canDecide = true, onDecided }: { info: ApprovalInfo; canDecide?: boolean; onDecided?: () => void }) {
  const { t } = useI18n();
  const left = useCountdown(info.expiresAt);
  const [phase, setPhase] = useState<Phase>("idle");
  const [failed, setFailed] = useState(false);
  const expired = phase === "idle" && left !== null && left <= 0;
  const busy = phase === "approving" || phase === "declining";
  const waitingForStaff = info.mode === "staff_approval" && !canDecide;

  const decide = async (kind: "approve" | "decline") => {
    if (busy || phase !== "idle") return;
    setFailed(false);
    setPhase(kind === "approve" ? "approving" : "declining");
    try {
      await (kind === "approve" ? approveApproval : declineApproval)(info.id);
      setPhase(kind === "approve" ? "approved" : "declined");
      onDecided?.();
    } catch (e) {
      const status = e instanceof ApiError ? e.status : 0;
      if (status === 403) setPhase("forbidden");
      else if (status === 409 || status === 404) {
        if (left !== null && left <= 0) setPhase("expired");
        else { setPhase("decided"); onDecided?.(); }
      } else { setPhase("idle"); setFailed(true); }
    }
  };

  const amount = money(info.amount, info.currency);
  const done = phase === "approved" || phase === "declined" || phase === "decided" || phase === "forbidden" || phase === "expired" || expired;
  const note: Key | "" = phase === "approved" ? "ap.approved" : phase === "declined" ? "ap.declined" : phase === "decided" ? "ap.decided"
    : phase === "forbidden" ? "ap.forbidden" : phase === "expired" || expired ? "ap.expired" : waitingForStaff ? "ap.staffWait" : "";
  const tone = phase === "approved" ? "ok" : phase === "declined" ? "plain" : phase === "idle" && !expired && !waitingForStaff ? "amber" : "plain";
  return (
    <section className={`card card--approval card--approval-${tone}`} aria-label={t("ap.title")} data-phase={expired ? "expired" : phase}>
      <header className="card__head">
        <h4>{t("ap.title")}</h4>
        {left !== null && !done && <span className="stamp stamp--amber" role="timer" dir="ltr">{t("ap.expires", { time: formatLeft(left) })}</span>}
      </header>
      <dl className="kv">
        <div className="kv__wide"><dt>{t("ap.action")}</dt><dd dir="auto">{info.summary || t("ap.defaultAction")}</dd></div>
        {amount && <div><dt>{t("ap.amount")}</dt><dd dir="ltr"><b>{amount}</b></dd></div>}
        {info.reason && <div className="kv__wide"><dt>{t("ap.reason")}</dt><dd dir="auto">{info.reason}</dd></div>}
      </dl>
      {note && <p className={phase === "approved" ? "notice" : phase === "forbidden" ? "alert alert--inline" : "approval__note"} role="status">{t(note)}</p>}
      {failed && <p className="alert alert--inline" role="alert">{t("ap.failed")}</p>}
      {!done && !waitingForStaff && (
        <div className="approval__actions">
          <button type="button" className="btn btn--primary" disabled={busy} aria-busy={phase === "approving"} onClick={() => void decide("approve")}>{phase === "approving" ? t("ap.confirming") : t("ap.confirm")}</button>
          <button type="button" className="btn" disabled={busy} aria-busy={phase === "declining"} onClick={() => void decide("decline")}>{phase === "declining" ? t("ap.declining") : t("ap.decline")}</button>
        </div>
      )}
    </section>
  );
}
