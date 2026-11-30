import { useCallback, useEffect, useState } from "react";

import { Approval, ApiError, approveApproval, declineApproval, listApprovals } from "../api/client";
import { Key, useI18n } from "../lib/i18n";
import { formatLeft, money, parseUtc, useCountdown } from "./ApprovalCard";
import { Stamp } from "./ToolCards";

const OPEN = ["pending", "confirmed"];

function Row({ item, onChanged }: { item: Approval; onChanged: () => void }) {
  const { t } = useI18n();
  const left = useCountdown(item.expires_at);
  const [busy, setBusy] = useState<"" | "approve" | "decline">("");
  const [error, setError] = useState("");
  const open = OPEN.includes(item.status) && (left === null || left > 0);
  const canDecide = open && item.can_act === true;
  const approver = item.acts_as === "approver";
  const label = item.summary || item.action_type;
  const act = async (kind: "approve" | "decline") => {
    if (busy) return;
    setBusy(kind);
    setError("");
    try {
      await (kind === "approve" ? approveApproval : declineApproval)(item.id);
      onChanged();
    } catch (e) {
      const status = e instanceof ApiError ? e.status : 0;
      setError(status === 403 ? t("ap.forbidden") : status === 409 || status === 404 ? (e instanceof ApiError && !e.message.startsWith("Request failed") ? e.message : t("ap.decided")) : t("ap.failed"));
      if (status === 409 || status === 404) onChanged();
    } finally { setBusy(""); }
  };
  const amount = money(item.amount, item.currency);
  const waitKey: Key | "" = !open || item.can_act ? "" : item.status === "confirmed" && item.mine ? "ap.confirmedWait" : item.mine ? "ap.staffWait" : "ap.waitRequester";
  return (
    <tr data-status={item.status}>
      <td dir="auto">{label}{item.mode && <small>{t(`ap.mode.${item.mode}` as Key)}</small>}</td>
      <td dir="ltr" className="num">{amount || "–"}</td>
      <td dir="auto">{item.mine ? t("ap.you") : t("ap.other")}</td>
      <td><Stamp status={OPEN.includes(item.status) && left !== null && left <= 0 ? "expired" : item.status} />{open && left !== null && <small dir="ltr">{formatLeft(left)}</small>}</td>
      <td className="approvals__act">
        {canDecide && (
          <>
            <button type="button" className="btn btn--primary" disabled={Boolean(busy)} aria-label={`${approver ? t("ap.approve") : t("ap.confirm")} ${label}`} onClick={() => void act("approve")}>{approver ? t("ap.approve") : t("ap.confirm")}</button>
            <button type="button" className="btn" disabled={Boolean(busy)} aria-label={`${t("ap.decline")} ${label}`} onClick={() => void act("decline")}>{t("ap.decline")}</button>
          </>
        )}
        {waitKey && <small className="approvals__wait">{t(waitKey)}</small>}
        {error && <small className="approvals__err" role="alert">{error}</small>}
      </td>
    </tr>
  );
}

// "Pending approvals": what staff can decide, plus the signed-in user's own requests (status and who has to act next).
export default function ApprovalsPanel({ staff }: { staff: boolean }) {
  const { t } = useI18n();
  const [items, setItems] = useState<Approval[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const load = useCallback(() => listApprovals().then((r) => { setItems(staff ? r.items.filter((i) => OPEN.includes(i.status) && parseUtc(i.expires_at) > Date.now()) : r.items); setError(false); }).catch(() => setError(true)).finally(() => setLoading(false)), [staff]);
  useEffect(() => { void load(); }, [load]);
  const open = items;
  return (
    <section className="admin approvals">
      <header className="chat__head">
        <div><h2>{staff ? t("ap.panelTitle") : t("ap.mine")}</h2><p className="muted">{t("ap.panelIntro")}</p></div>
        <button type="button" className="btn btn--ghost" onClick={() => void load()}>{t("ap.refresh")}</button>
      </header>
      <div className="panel">
        {loading && <p className="muted" role="status">{t("ap.loading")}</p>}
        {error && <p className="alert" role="alert">{t("ap.loadFailed")}</p>}
        {!loading && !error && open.length === 0 && <p className="muted empty-note" role="status">{t("ap.empty")}</p>}
        {open.length > 0 && (
          <div className="table-wrap"><table className="table">
            <thead><tr><th>{t("ap.action")}</th><th className="num">{t("ap.amount")}</th><th>{t("ap.requestedBy")}</th><th>{t("ap.status")}</th><th /></tr></thead>
            <tbody>{open.map((i) => <Row key={i.id} item={i} onChanged={() => void load()} />)}</tbody>
          </table></div>
        )}
      </div>
    </section>
  );
}
