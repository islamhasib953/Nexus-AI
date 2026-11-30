import { ReactNode, useCallback, useEffect, useState } from "react";

import { ApiError, ApprovalRequired, approveApproval, declineApproval, isApprovalRequired } from "../api/client";
import { money } from "../components/ApprovalCard";
import { useFt } from "./i18n";

// Load a resource once and on demand. `error` stays set until the next load succeeds.
export function useLoad<T>(fetcher: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState(false);
  const load = useCallback(() => fetcher().then((d) => { setData(d); setError(false); }).catch(() => setError(true)), [fetcher]);
  useEffect(() => { void load(); }, [load]);
  return { data, error, reload: load };
}

export const when = (iso: string | null | undefined, lang: string) => (iso ? new Date(iso).toLocaleDateString(lang === "ar" ? "ar-EG" : "en-GB", { day: "numeric", month: "short" }) : "");
export const cash = (amount: number | null | undefined, currency?: string) => money(amount ?? undefined, currency);

export function Loading({ error, retry }: { error: boolean; retry: () => void }) {
  const { ft } = useFt();
  return error ? <p className="alert" role="alert">{ft("d.failed")} <button type="button" className="link" onClick={retry}>{ft("d.retry")}</button></p> : <p className="muted" role="status">{ft("d.loading")}</p>;
}

// An approval a write asked for. The requester can confirm here; an approver has to use the Approvals page.
export function Pending({ approval, onDone }: { approval: ApprovalRequired; onDone: () => void }) {
  const { ft } = useFt();
  const [state, setState] = useState<"open" | "done" | "declined" | "failed">("open");
  const mine = approval.mode === "confirm" || approval.mode === "confirm_staff";
  const decide = async (kind: "approve" | "decline") => {
    try {
      if (kind === "approve") await approveApproval(approval.approval_id); else await declineApproval(approval.approval_id);
      setState(kind === "approve" ? "done" : "declined");
      onDone();
    } catch { setState("failed"); }
  };
  return (
    <div className="pending" role="status">
      <strong>{ft("d.wait")}</strong>
      <span dir="auto">{approval.summary}</span>
      {state === "open" && mine && <span className="pending__act"><button type="button" className="btn btn--primary" onClick={() => void decide("approve")}>{ft("d.confirmNow")}</button><button type="button" className="btn" onClick={() => void decide("decline")}>{ft("d.cancel")}</button></span>}
      {state === "open" && !mine && <small>{ft("d.approverNeeded")}</small>}
      {state === "done" && <small>{ft("d.confirmed")}</small>}
      {state === "declined" && <small>{ft("d.declined")}</small>}
      {state === "failed" && <small role="alert">{ft("d.actionFailed")}</small>}
    </div>
  );
}

// Runs a write. A 202 becomes a Pending card; anything else refreshes the page.
export function useWrite(onDone: () => void) {
  const [pending, setPending] = useState<ApprovalRequired | null>(null);
  const [error, setError] = useState("");
  const run = async (action: () => Promise<unknown>) => {
    setError("");
    try {
      const out = await action();
      if (isApprovalRequired(out)) setPending(out); else { setPending(null); onDone(); }
      return true;
    } catch (e) { setError(e instanceof ApiError ? e.message : "Request failed"); return false; }
  };
  const notice: ReactNode = (
    <>
      {pending && <Pending approval={pending} onDone={onDone} />}
      {error && <p className="alert" role="alert">{error}</p>}
    </>
  );
  return { run, notice };
}
