import { useCallback, useEffect, useState } from "react";

import { Approval, ApiError, approveApproval, declineApproval, listApprovals } from "../api/client";
import { useI18n } from "../lib/i18n";
import { formatLeft, money, useCountdown } from "./ApprovalCard";
import { Stamp } from "./ToolCards";

function Row({ item, staff, onChanged }: { item: Approval; staff: boolean; onChanged: () => void }) {
  const { t } = useI18n();
  const left = useCountdown(item.expires_at);
  const [busy, setBusy] = useState<"" | "approve" | "decline">("");
  const [error, setError] = useState("");
  const pending = item.status === "pending" && (left === null || left > 0);
  const canDecide = staff && pending && item.mode === "staff_approval";
  const act = async (kind: "approve" | "decline") => {
    if (busy) return;
    setBusy(kind);
    setError("");
    try {
      await (kind === "approve" ? approveApproval : declineApproval)(item.id);
      onChanged();
    } catch (e) {
      const status = e instanceof ApiError ? e.status : 0;
      setError(status === 403 ? t("ap.forbidden") : status === 409 || status === 404 ? t("ap.decided") : t("ap.failed"));
      if (status === 409 || status === 404) onChanged();
    } finally { setBusy(""); }
  };
  const amount = money(item.amount, item.currency);
  return (
    <tr>
      <td dir="auto">{item.summary || item.action_type}{item.reason && <small>{item.reason}</small>}</td>
      <td dir="ltr" className="num">{amount || "–"}</td>
      <td dir="auto">{item.requested_by_name ?? item.requested_by ?? "–"}</td>
      <td><Stamp status={item.status === "pending" && left !== null && left <= 0 ? "expired" : item.status} />{pending && left !== null && <small dir="ltr">{formatLeft(left)}</small>}</td>
      <td className="approvals__act">
        {canDecide && (
          <>
            <button type="button" className="btn btn--primary" disabled={Boolean(busy)} aria-label={`${t("ap.approve")} ${item.summary || item.action_type}`} onClick={() => void act("approve")}>{t("ap.approve")}</button>
            <button type="button" className="btn" disabled={Boolean(busy)} aria-label={`${t("ap.decline")} ${item.summary || item.action_type}`} onClick={() => void act("decline")}>{t("ap.decline")}</button>
          </>
        )}
        {error && <small className="approvals__err" role="alert">{error}</small>}
      </td>
    </tr>
  );
}

// "Pending approvals" for staff (decide staff_approval items) and "My requests" for everyone else.
export default function ApprovalsPanel({ staff }: { staff: boolean }) {
  const { t } = useI18n();
  const [items, setItems] = useState<Approval[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const load = useCallback(() => listApprovals().then((r) => { setItems(r.items); setError(false); }).catch(() => setError(true)).finally(() => setLoading(false)), []);
  useEffect(() => { void load(); }, [load]);
  const open = staff ? items.filter((i) => i.status === "pending") : items;
  return (
    <section className="admin approvals">
      <header className="chat__head">
        <div><h2>{staff ? t("ap.panelTitle") : t("ap.mine")}</h2><p className="muted">{t("ap.panelIntro")}</p></div>
        <button type="button" className="btn btn--ghost" onClick={() => void load()}>{t("ap.refresh")}</button>
      </header>
      <div className="panel">
        {loading && <p className="muted" role="status">{t("ap.loading")}</p>}
        {error && <p className="alert" role="alert">{t("ap.loadFailed")}</p>}
        {!loading && !error && open.length === 0 && <p className="muted" role="status">{t("ap.empty")}</p>}
        {open.length > 0 && (
          <div className="table-wrap"><table className="table">
            <thead><tr><th>{t("ap.action")}</th><th className="num">{t("ap.amount")}</th><th>{t("ap.requestedBy")}</th><th>{t("ap.status")}</th><th /></tr></thead>
            <tbody>{open.map((i) => <Row key={i.id} item={i} staff={staff} onChanged={() => void load()} />)}</tbody>
          </table></div>
        )}
      </div>
    </section>
  );
}
