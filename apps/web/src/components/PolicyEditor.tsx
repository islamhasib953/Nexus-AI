import { FormEvent, useEffect, useState } from "react";

import { ApiError, ApprovalMode, ApprovalRequired, getPolicy, isApprovalRequired, MODES, PolicyDoc, PolicyRule, PolicySettings, putPolicy } from "../api/client";
import { Key, useI18n } from "../lib/i18n";
import ApprovalNotice from "./ApprovalNotice";

const CURRENCIES = ["", "EGP", "USD", "units", "pct"];
const STAFF = ["sales", "finance", "support", "logistics", "admin"];
const KNOWN_ROLES = ["*", "customer", ...STAFF, "external_customer"];
// A draft keeps the server's original rule in `raw`, so fields this screen does not edit (id, updated_by, anything new) travel back unchanged.
type Draft = { raw: PolicyRule | null; action: string; roles: string; currency: string; threshold: string; mode: ApprovalMode; approvers: string; self: boolean; enabled: boolean; description: string };
const list = (v: string) => v.split(",").map((x) => x.trim()).filter(Boolean);
const blank = (): Draft => ({ raw: null, action: "", roles: "customer", currency: "EGP", threshold: "500", mode: "confirm", approvers: "", self: false, enabled: true, description: "" });
const toDraft = (r: PolicyRule): Draft => ({ raw: r, action: r.action, roles: (r.roles ?? ["*"]).join(", "), currency: r.currency ?? "", threshold: String(r.threshold ?? 0), mode: r.mode, approvers: (r.approver_roles ?? []).join(", "), self: Boolean(r.allow_self_approval), enabled: r.enabled !== false, description: r.description ?? "" });
const toRule = (d: Draft): PolicyRule => ({ ...(d.raw ?? {}), action: d.action.trim(), roles: list(d.roles), currency: d.currency, threshold: Number(d.threshold), mode: d.mode, approver_roles: list(d.approvers), allow_self_approval: d.self, enabled: d.enabled, description: d.description.trim() });

export function validatePolicy(rows: Draft[], rate = "1"): { key: Key; n: number }[] {
  const errors: { key: Key; n: number }[] = [];
  const seen = new Set<string>();
  const r0 = Number(rate);
  if (rate.trim() === "" || !Number.isFinite(r0) || r0 <= 0) errors.push({ key: "pol.err.rate", n: 0 });
  rows.forEach((r, i) => {
    const n = i + 1;
    const action = r.action.trim();
    if (!action) errors.push({ key: "pol.err.action", n });
    const th = Number(r.threshold);
    if (r.threshold.trim() === "" || !Number.isFinite(th) || th < 0) errors.push({ key: "pol.err.threshold", n });
    const roles = list(r.roles);
    if (roles.length === 0 || roles.some((x) => !KNOWN_ROLES.includes(x))) errors.push({ key: "pol.err.roles", n });
    const approvers = list(r.approvers);
    if (approvers.some((x) => !STAFF.includes(x))) errors.push({ key: "pol.err.approvers", n });
    if ((r.mode === "staff_approval" || r.mode === "confirm_staff") && approvers.length === 0) errors.push({ key: "pol.err.needApprovers", n });
    const id = `${action}|${roles.slice().sort().join(",")}|${r.currency}|${th}`;
    if (action && seen.has(id)) errors.push({ key: "pol.err.dup", n });
    seen.add(id);
  });
  return errors;
}

export default function PolicyEditor() {
  const { t } = useI18n();
  const [rows, setRows] = useState<Draft[]>([]);
  const [settings, setSettings] = useState<PolicySettings>({});
  const [doc, setDoc] = useState<PolicyDoc | null>(null);
  const [rate, setRate] = useState("50");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [saving, setSaving] = useState(false);
  const [problems, setProblems] = useState<{ key: Key; n: number }[]>([]);
  const [message, setMessage] = useState<"" | "saved">("");
  const [serverError, setServerError] = useState("");
  const [pending, setPending] = useState<ApprovalRequired | null>(null);

  const apply = (d: PolicyDoc) => {
    setDoc(d);
    setRows(d.rules.map(toDraft));
    setSettings(d.settings);
    setRate(String(d.settings.egp_per_usd ?? 50));
  };
  useEffect(() => {
    getPolicy().then(apply).catch(() => setLoadError(true)).finally(() => setLoading(false));
  }, []);

  const clear = () => { setMessage(""); setServerError(""); setPending(null); };
  const edit = (i: number, patch: Partial<Draft>) => { clear(); setRows((cur) => cur.map((r, n) => (n === i ? { ...r, ...patch } : r))); };
  const actions = (doc?.actions as { action: string }[] | undefined)?.map((a) => a.action) ?? [];
  const modes = (Array.isArray(doc?.modes) && (doc?.modes as string[]).every((m) => (MODES as string[]).includes(m)) ? (doc?.modes as ApprovalMode[]) : MODES);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    const errors = validatePolicy(rows, rate);
    setProblems(errors);
    clear();
    if (errors.length) return;
    setSaving(true);
    try {
      const res = await putPolicy(rows.map(toRule), { ...settings, egp_per_usd: Number(rate) });
      if (isApprovalRequired(res)) setPending(res);
      else { setMessage("saved"); if (Array.isArray((res as PolicyDoc).rules)) apply({ ...doc, ...(res as PolicyDoc) }); }
    } catch (e) { setServerError(e instanceof ApiError ? e.message : t("pol.saveFailed")); } finally { setSaving(false); }
  };

  return (
    <form className="panel policy" onSubmit={save} noValidate>
      <h3>{t("pol.title")}</h3>
      <p className="hint">{t("pol.intro")}</p>
      {loading && <p className="muted" role="status">{t("pol.loading")}</p>}
      {loadError && <p className="alert" role="alert">{t("pol.loadFailed")}</p>}
      {!loading && !loadError && (
        <label className="policy__rate">{t("pol.rate")}
          <input dir="ltr" inputMode="decimal" aria-label={t("pol.rate")} value={rate} onChange={(e) => { clear(); setRate(e.target.value); }} />
          <small className="muted">{t("pol.rateHint")}</small>
        </label>
      )}
      {!loading && !loadError && rows.length === 0 && <p className="muted">{t("pol.empty")}</p>}
      {rows.length > 0 && (
        <div className="table-wrap"><table className="table table--stack policy__table">
          <thead><tr><th>{t("pol.action")}</th><th>{t("pol.roles")}</th><th>{t("pol.currency")}</th><th>{t("pol.threshold")}</th><th>{t("pol.mode")}</th><th>{t("pol.approvers")}</th><th>{t("pol.self")}</th><th>{t("pol.enabled")}</th><th>{t("pol.description")}</th><th /></tr></thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i} className={r.enabled ? undefined : "policy__off"}>
                <td data-label={t("pol.action")}><input dir="ltr" list="policy-actions" aria-label={`${t("pol.action")} ${i + 1}`} value={r.action} onChange={(e) => edit(i, { action: e.target.value })} /></td>
                <td data-label={t("pol.roles")}><input dir="ltr" aria-label={`${t("pol.roles")} ${i + 1}`} value={r.roles} onChange={(e) => edit(i, { roles: e.target.value })} /></td>
                <td data-label={t("pol.currency")}><select aria-label={`${t("pol.currency")} ${i + 1}`} value={r.currency} onChange={(e) => edit(i, { currency: e.target.value })}>
                  {CURRENCIES.map((c) => <option key={c} value={c}>{c || t("pol.noAmount")}</option>)}
                </select></td>
                <td data-label={t("pol.threshold")}><input dir="ltr" inputMode="decimal" aria-label={`${t("pol.threshold")} ${i + 1}`} value={r.threshold} onChange={(e) => edit(i, { threshold: e.target.value })} /></td>
                <td data-label={t("pol.mode")}><select aria-label={`${t("pol.mode")} ${i + 1}`} value={r.mode} onChange={(e) => edit(i, { mode: e.target.value as ApprovalMode })}>
                  {modes.map((m) => <option key={m} value={m}>{t(`pol.mode.${m}` as Key)}</option>)}
                </select></td>
                <td data-label={t("pol.approvers")}><input dir="ltr" aria-label={`${t("pol.approvers")} ${i + 1}`} value={r.approvers} onChange={(e) => edit(i, { approvers: e.target.value })} /></td>
                <td data-label={t("pol.self")}><input type="checkbox" aria-label={`${t("pol.self")} ${i + 1}`} checked={r.self} onChange={(e) => edit(i, { self: e.target.checked })} /></td>
                <td data-label={t("pol.enabled")}><input type="checkbox" aria-label={`${t("pol.enabled")} ${i + 1}`} checked={r.enabled} onChange={(e) => edit(i, { enabled: e.target.checked })} /></td>
                <td data-label={t("pol.description")}><input dir="auto" maxLength={300} aria-label={`${t("pol.description")} ${i + 1}`} value={r.description} onChange={(e) => edit(i, { description: e.target.value })} /></td>
                <td><button type="button" className="link link--danger" aria-label={t("pol.remove", { n: i + 1 })} onClick={() => { clear(); setRows((cur) => cur.filter((_, n) => n !== i)); }}>✕</button></td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
      <datalist id="policy-actions">{actions.map((a) => <option key={a} value={a} />)}</datalist>
      {problems.length > 0 && <ul className="alert policy__errors" role="alert">{problems.map((p, i) => <li key={i}>{t(p.key, { n: p.n })}</li>)}</ul>}
      {serverError && <p className="alert" role="alert">{serverError}</p>}
      {pending && <ApprovalNotice info={pending} />}
      {message === "saved" && <p className="notice" role="status">{t("pol.saved")} <span className="muted small">{t("pol.audit")}</span></p>}
      <div className="policy__actions">
        <button type="button" className="btn" disabled={loading || loadError} onClick={() => { clear(); setRows((cur) => [...cur, blank()]); }}>{t("pol.add")}</button>
        <button className="btn btn--primary" disabled={saving || loading || loadError}>{saving ? t("pol.saving") : t("pol.save")}</button>
      </div>
    </form>
  );
}
