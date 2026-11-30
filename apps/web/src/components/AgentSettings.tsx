import { useEffect, useState } from "react";

import { AgentSettingsDoc, ApprovalRequired, getAgentSettings, isApprovalRequired, putAgentSettings } from "../api/client";
import { useI18n } from "../lib/i18n";
import ApprovalNotice from "./ApprovalNotice";

type Row = { role: string; label: string; model: string; enabled: boolean; temp: string; max: string };
const toRows = (doc: AgentSettingsDoc): Row[] => doc.agents.map((a) => ({ role: a.agent_role, label: a.label, model: a.model_id, enabled: a.enabled, temp: a.temperature === null ? "" : String(a.temperature), max: a.max_tokens === null ? "" : String(a.max_tokens) }));

export default function AgentSettings() {
  const { t } = useI18n();
  const [doc, setDoc] = useState<AgentSettingsDoc | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [email, setEmail] = useState(false);
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<"" | "saved" | "failed" | "temp" | "max">("");
  const [pending, setPending] = useState<ApprovalRequired | null>(null);
  const apply = (d: AgentSettingsDoc) => { setDoc(d); setRows(toRows(d)); setEmail(d.notifications.email_enabled); };
  useEffect(() => { getAgentSettings().then((d) => { apply(d); setState("ready"); }).catch(() => setState("failed")); }, []);
  const edit = (role: string, patch: Partial<Row>) => setRows((rs) => rs.map((r) => (r.role === role ? { ...r, ...patch } : r)));
  const save = async () => {
    setMessage(""); setPending(null);
    for (const r of rows) {
      if (r.temp.trim() !== "" && !(Number(r.temp) >= 0 && Number(r.temp) <= 2)) { setMessage("temp"); return; }
      if (r.max.trim() !== "" && !(Number.isInteger(Number(r.max)) && Number(r.max) >= 16 && Number(r.max) <= 32768)) { setMessage("max"); return; }
    }
    setSaving(true);
    try {
      const res = await putAgentSettings({
        agents: rows.map((r) => ({ agent_role: r.role, model_id: r.model, enabled: r.enabled, temperature: r.temp.trim() === "" ? null : Number(r.temp), max_tokens: r.max.trim() === "" ? null : Number(r.max) })),
        notifications: { email_enabled: email },
      });
      if (isApprovalRequired(res)) setPending(res); else { apply(res); setMessage("saved"); }
    } catch { setMessage("failed"); } finally { setSaving(false); }
  };
  if (state === "loading") return <div className="panel"><p className="muted" role="status">{t("ag.loading")}</p></div>;
  if (state === "failed" || !doc) return <div className="panel"><p className="alert" role="alert">{t("ag.loadFailed")}</p></div>;
  return (
    <div className="panel agents">
      <h3>{t("ag.title")}</h3>
      <p className="hint">{t("ag.intro")}</p>
      {message === "saved" && <p className="notice" role="status">{t("ag.saved")}</p>}
      {message === "failed" && <p className="alert" role="alert">{t("ag.saveFailed")}</p>}
      {message === "temp" && <p className="alert" role="alert">{t("ag.badTemp")}</p>}
      {message === "max" && <p className="alert" role="alert">{t("ag.badMax")}</p>}
      {pending && <ApprovalNotice info={pending} />}
      <div className="table-wrap"><table className="table table--stack">
        <thead><tr><th>{t("ag.agent")}</th><th>{t("ag.model")}</th><th>{t("ag.temp")}</th><th>{t("ag.max")}</th><th>{t("ag.enabled")}</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.role}>
              <td dir="auto" data-label={t("ag.agent")}><strong>{r.label}</strong><small className="agents__role" dir="ltr">{r.role}</small></td>
              <td data-label={t("ag.model")}>
                <select aria-label={`${t("ag.model")}: ${r.label}`} value={r.model} onChange={(e) => edit(r.role, { model: e.target.value })}>
                  <option value="">{t("ag.auto")}</option>
                  {doc.models.map((m) => <option key={m.id} value={m.id}>{m.id}{m.test_only ? ` (${t("ag.testOnly")})` : ""}</option>)}
                </select>
              </td>
              <td data-label={t("ag.temp")}><input dir="ltr" inputMode="decimal" aria-label={`${t("ag.temp")}: ${r.label}`} value={r.temp} placeholder="–" onChange={(e) => edit(r.role, { temp: e.target.value })} /></td>
              <td data-label={t("ag.max")}><input dir="ltr" inputMode="numeric" aria-label={`${t("ag.max")}: ${r.label}`} value={r.max} placeholder="–" onChange={(e) => edit(r.role, { max: e.target.value })} /></td>
              <td data-label={t("ag.enabled")}>
                <input type="checkbox" className="agents__check" aria-label={`${t("ag.enabled")}: ${r.label}`} checked={r.enabled} disabled={r.role === "guard"} title={r.role === "guard" ? t("ag.guardLocked") : undefined} onChange={(e) => edit(r.role, { enabled: e.target.checked })} />
              </td>
            </tr>
          ))}
        </tbody>
      </table></div>
      <h3>{t("ag.emailTitle")}</h3>
      <label className="agents__toggle"><input type="checkbox" checked={email} onChange={(e) => setEmail(e.target.checked)} /> {t("ag.emailLabel")}</label>
      <p className="hint">{t("ag.emailHint")}</p>
      <div className="row"><button type="button" className="btn btn--primary" disabled={saving} onClick={() => void save()}>{saving ? t("ag.saving") : t("ag.save")}</button></div>
    </div>
  );
}
