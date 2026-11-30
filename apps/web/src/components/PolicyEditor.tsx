import { FormEvent, useEffect, useState } from "react";

import { getPolicy, PolicyMode, PolicyRule, putPolicy, ROLES } from "../api/client";
import { Key, useI18n } from "../lib/i18n";

const MODES: PolicyMode[] = ["self_confirm", "staff_approval", "none"];
type Draft = { action: string; role: string; currency: string; threshold: string; mode: PolicyMode };
const blank = (): Draft => ({ action: "", role: "customer", currency: "EGP", threshold: "500", mode: "self_confirm" });
const toDraft = (r: PolicyRule): Draft => ({ action: r.action, role: r.role, currency: r.currency, threshold: String(r.threshold), mode: r.mode });

export function validatePolicy(rows: Draft[]): { key: Key; n: number }[] {
  const errors: { key: Key; n: number }[] = [];
  const seen = new Set<string>();
  rows.forEach((r, i) => {
    const n = i + 1;
    const action = r.action.trim();
    if (!action) errors.push({ key: "pol.err.action", n });
    if (!/^[A-Za-z]{3}$/.test(r.currency.trim())) errors.push({ key: "pol.err.currency", n });
    const th = Number(r.threshold);
    if (r.threshold.trim() === "" || !Number.isFinite(th) || th < 0) errors.push({ key: "pol.err.threshold", n });
    const id = `${action}|${r.role}|${r.currency.trim().toUpperCase()}`;
    if (action && seen.has(id)) errors.push({ key: "pol.err.dup", n });
    seen.add(id);
  });
  return errors;
}

export default function PolicyEditor() {
  const { t } = useI18n();
  const [rows, setRows] = useState<Draft[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [saving, setSaving] = useState(false);
  const [problems, setProblems] = useState<{ key: Key; n: number }[]>([]);
  const [message, setMessage] = useState<"" | "saved" | "failed">("");

  useEffect(() => {
    getPolicy().then((r) => setRows(r.map(toDraft))).catch(() => setLoadError(true)).finally(() => setLoading(false));
  }, []);

  const edit = (i: number, patch: Partial<Draft>) => { setMessage(""); setRows((cur) => cur.map((r, n) => (n === i ? { ...r, ...patch } : r))); };

  const save = async (event: FormEvent) => {
    event.preventDefault();
    const errors = validatePolicy(rows);
    setProblems(errors);
    setMessage("");
    if (errors.length) return;
    setSaving(true);
    try {
      await putPolicy(rows.map((r) => ({ action: r.action.trim(), role: r.role, currency: r.currency.trim().toUpperCase(), threshold: Number(r.threshold), mode: r.mode })));
      setMessage("saved");
    } catch { setMessage("failed"); } finally { setSaving(false); }
  };

  return (
    <form className="panel policy" onSubmit={save} noValidate>
      <h3>{t("pol.title")}</h3>
      <p className="hint">{t("pol.intro")}</p>
      {loading && <p className="muted" role="status">{t("pol.loading")}</p>}
      {loadError && <p className="alert" role="alert">{t("pol.loadFailed")}</p>}
      {!loading && !loadError && rows.length === 0 && <p className="muted">{t("pol.empty")}</p>}
      {rows.length > 0 && (
        <div className="table-wrap"><table className="table policy__table">
          <thead><tr><th>{t("pol.action")}</th><th>{t("pol.role")}</th><th>{t("pol.currency")}</th><th>{t("pol.threshold")}</th><th>{t("pol.mode")}</th><th /></tr></thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                <td><input dir="ltr" aria-label={`${t("pol.action")} ${i + 1}`} value={r.action} onChange={(e) => edit(i, { action: e.target.value })} /></td>
                <td><select aria-label={`${t("pol.role")} ${i + 1}`} value={r.role} onChange={(e) => edit(i, { role: e.target.value })}>
                  <option value="*">{t("pol.roleAny")}</option>
                  {ROLES.map((role) => <option key={role} value={role}>{role}</option>)}
                </select></td>
                <td><input dir="ltr" maxLength={3} aria-label={`${t("pol.currency")} ${i + 1}`} value={r.currency} onChange={(e) => edit(i, { currency: e.target.value })} /></td>
                <td><input dir="ltr" inputMode="decimal" aria-label={`${t("pol.threshold")} ${i + 1}`} value={r.threshold} onChange={(e) => edit(i, { threshold: e.target.value })} /></td>
                <td><select aria-label={`${t("pol.mode")} ${i + 1}`} value={r.mode} onChange={(e) => edit(i, { mode: e.target.value as PolicyMode })}>
                  {MODES.map((m) => <option key={m} value={m}>{t(`pol.mode.${m}` as Key)}</option>)}
                </select></td>
                <td><button type="button" className="link link--danger" aria-label={t("pol.remove", { n: i + 1 })} onClick={() => { setMessage(""); setRows((cur) => cur.filter((_, n) => n !== i)); }}>✕</button></td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
      {problems.length > 0 && <ul className="alert policy__errors" role="alert">{problems.map((p, i) => <li key={i}>{t(p.key, { n: p.n })}</li>)}</ul>}
      {message === "saved" && <p className="notice" role="status">{t("pol.saved")} <span className="muted small">{t("pol.audit")}</span></p>}
      {message === "failed" && <p className="alert" role="alert">{t("pol.saveFailed")}</p>}
      <div className="policy__actions">
        <button type="button" className="btn" disabled={loading || loadError} onClick={() => { setMessage(""); setRows((cur) => [...cur, blank()]); }}>{t("pol.add")}</button>
        <button className="btn btn--primary" disabled={saving || loading || loadError}>{saving ? t("pol.saving") : t("pol.save")}</button>
      </div>
    </form>
  );
}
