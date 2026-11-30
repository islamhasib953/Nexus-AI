import { ChangeEvent, FormEvent, useCallback, useEffect, useState } from "react";

import ApprovalNotice from "./ApprovalNotice";
import AgentSettings from "./AgentSettings";
import PolicyEditor from "./PolicyEditor";
import { Key, useI18n } from "../lib/i18n";
import { adminAddKnowledge, adminDeleteKnowledge, adminListKnowledge, adminListUsers, adminSetRole, adminUploadKnowledge, AdminUser, ApprovalRequired, AUDIENCES, errorText, getOperationsOverview, isApprovalRequired, KnowledgeDoc, OperationsOverview, ROLES } from "../api/client";

type Tab = "users" | "knowledge" | "audit" | "usage" | "health" | "policy" | "agents";

type AuditEntry = { id: string; created_at: string; actor_id: string; action: string; resource_type: string; resource_id: string | null; outcome: string; details: Record<string, unknown> };
type KnowledgeDetail = KnowledgeDoc & { content: string };
type UsageReport = {
  window_days: number;
  generated_at: string;
  model_calls: number;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: number;
  note: string;
  by_provider: { provider: string; calls: number; tokens: number }[];
  by_model: { model: string; calls: number }[];
  runs: { total: number; failed: number };
  agent_calls: number;
  by_agent?: { agent: string; calls: number; tokens: number; avg_ms: number; not_completed: number }[];
  daily?: { day: string; calls: number; tokens: number }[];
};

/* Endpoints without a client.ts helper yet (admin status, audit, usage, knowledge edit).
   Same base URL and bearer token as the shared client. */
const apiBase = (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");

async function adminFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const token = typeof localStorage === "undefined" ? "" : localStorage.getItem("nexus_access_token") ?? "";
  const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
  if (init?.body) headers["Content-Type"] = "application/json";
  const response = await fetch(`${apiBase}${path}`, { ...init, headers });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(errorText(body, response.status));
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

const setUserActive = (userId: string, isActive: boolean) =>
  adminFetch<(AdminUser & { changed: boolean }) | ApprovalRequired>(`/api/v1/admin/users/${userId}/status`, { method: "POST", body: JSON.stringify({ is_active: isActive }) });
const getAuditLog = (action: string, q = "", outcome = "", limit = 50) => {
  const p = new URLSearchParams({ limit: String(limit) });
  if (action) p.set("action", action);
  if (q) p.set("q", q);
  if (outcome) p.set("outcome", outcome);
  return adminFetch<{ items: AuditEntry[]; total?: number }>(`/api/v1/admin/audit?${p.toString()}`);
};
const getUsage = (days: number) => adminFetch<UsageReport>(`/api/v1/admin/usage?days=${days}`);
const getKnowledgeDoc = (id: string) => adminFetch<KnowledgeDetail>(`/api/v1/admin/knowledge/${id}`);
const editKnowledgeDoc = (id: string, patch: { title?: string; content?: string }) =>
  adminFetch<KnowledgeDoc | ApprovalRequired>(`/api/v1/admin/knowledge/${id}`, { method: "PATCH", body: JSON.stringify(patch) });
const reindexKnowledgeDoc = (id: string) =>
  adminFetch<KnowledgeDoc>(`/api/v1/admin/knowledge/${id}/reindex`, { method: "POST" });

const err = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback);

export default function Admin({ selfId }: { selfId: string }) {
  const { t: tr } = useI18n();
  const [tab, setTab] = useState<Tab>("users");
  const tabs: { id: Tab; label: string }[] = [
    { id: "users", label: tr("ad.tab.users") },
    { id: "knowledge", label: tr("ad.tab.knowledge") },
    { id: "audit", label: tr("ad.tab.audit") },
    { id: "usage", label: tr("ad.tab.usage") },
    { id: "health", label: tr("ad.tab.health") },
    { id: "policy", label: tr("pol.tab") },
    { id: "agents", label: tr("ag.tab") },
  ];
  return (
    <section className="admin">
      <header className="chat__head"><div><h2>{tr("ad.title")}</h2><p className="muted">{tr("ad.sub")}</p></div></header>
      <div className="tabs tabs--page" role="tablist" aria-label={tr("ad.sections")}>
        {tabs.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} className={tab === t.id ? "tab tab--on" : "tab"} onClick={() => setTab(t.id)}>{t.label}</button>
        ))}
      </div>
      {tab === "users" && <Users selfId={selfId} />}
      {tab === "knowledge" && <Knowledge />}
      {tab === "audit" && <AuditLog />}
      {tab === "usage" && <Usage />}
      {tab === "health" && <Health />}
      {tab === "policy" && <PolicyEditor />}
      {tab === "agents" && <AgentSettings />}
    </section>
  );
}

function Users({ selfId }: { selfId: string }) {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState("");
  const [pending, setPending] = useState<ApprovalRequired | null>(null);
  const { t } = useI18n();
  const [q, setQ] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const needle = q.trim().toLowerCase();
  const shown = users.filter((u) => (!needle || u.email.toLowerCase().includes(needle) || (u.full_name ?? "").toLowerCase().includes(needle)) && (!roleFilter || u.role === roleFilter) && (!statusFilter || (statusFilter === "active") === u.is_active));
  const load = useCallback(() => adminListUsers().then((r) => setUsers(r.items)).catch((e) => setMessage(String(e.message))).finally(() => setLoading(false)), []);
  useEffect(() => { void load(); }, [load]);
  const change = async (user: AdminUser, role: string) => {
    setPending(null);
    try {
      const res = await adminSetRole(user.user_id, role);
      if (isApprovalRequired(res)) { setMessage(""); setPending(res); } else setMessage(t("us.roleSet", { email: user.email, role: t(`rr.${role}` as Key) }));
      await load();
    } catch (e) { setMessage(err(e, t("ad.failed"))); }
  };
  const toggle = async (user: AdminUser) => {
    try {
      const next = !user.is_active;
      setPending(null);
      const res = await setUserActive(user.user_id, next);
      if (isApprovalRequired(res)) { setMessage(""); setPending(res); } else setMessage(t(next ? "us.reactivated" : "us.deactivated", { email: user.email }));
      await load();
    } catch (e) { setMessage(err(e, t("ad.failed"))); }
  };
  return (
    <div className="panel">
      {message && <p className="notice" role="status">{message}</p>}
      {pending && <ApprovalNotice info={pending} />}
      {loading && <p className="muted" role="status">{t("us.loading")}</p>}
      <div className="filters">
        <input type="search" dir="auto" aria-label={t("us.search")} placeholder={t("us.search")} value={q} onChange={(e) => setQ(e.target.value)} />
        <select aria-label={t("us.allRoles")} value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)}><option value="">{t("us.allRoles")}</option>{ROLES.map((r) => <option key={r} value={r}>{t(`rr.${r}` as Key)}</option>)}</select>
        <select aria-label={t("us.allStatus")} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}><option value="">{t("us.allStatus")}</option><option value="active">{t("us.active")}</option><option value="inactive">{t("us.inactive")}</option></select>
        <span className="muted small">{t("us.total", { n: shown.length })}{users.some((u) => !u.is_active) ? ` · ${t("us.inactiveN", { n: users.filter((u) => !u.is_active).length })}` : ""}</span>
      </div>
      {!loading && shown.length === 0 && <p className="muted empty-note" role="status">{t("us.noMatch")}</p>}
      <div className="table-wrap"><table className="table table--stack">
        <thead><tr><th>{t("us.name")}</th><th>{t("us.email")}</th><th>{t("us.role")}</th><th>{t("us.status")}</th><th /></tr></thead>
        <tbody>
          {shown.map((u) => (
            <tr key={u.user_id}>
              <td dir="auto" data-label={t("us.name")}>{u.full_name || "-"}</td><td dir="ltr" className="cell-ltr" data-label={t("us.email")}>{u.email}</td>
              <td data-label={t("us.role")}>
                <select value={u.role} disabled={u.user_id === selfId} onChange={(e) => change(u, e.target.value)} aria-label={t("us.roleFor", { email: u.email })}>
                  {ROLES.map((r) => <option key={r} value={r}>{t(`rl.${r}` as Key)}</option>)}
                </select>
              </td>
              <td data-label={t("us.status")}><span className={u.is_active ? "chip chip--ok" : "chip chip--warn"}>{u.is_active ? t("us.chipActive") : t("us.chipInactive")}</span></td>
              <td>
                <button className="link link--danger" disabled={u.user_id === selfId} aria-label={t(u.is_active ? "us.deactivateAria" : "us.reactivateAria", { email: u.email })} onClick={() => toggle(u)}>
                  {t(u.is_active ? "us.deactivate" : "us.reactivate")}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table></div>
      <p className="hint">{t("us.hint")}</p>
    </div>
  );
}

function Knowledge() {
  const { t } = useI18n();
  const [docs, setDocs] = useState<KnowledgeDoc[]>([]);
  const [scope, setScope] = useState("customer_kb");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [editing, setEditing] = useState<KnowledgeDoc | null>(null);
  const [message, setMessage] = useState("");
  const [pending, setPending] = useState<ApprovalRequired | null>(null);
  const [loading, setLoading] = useState(true);
  const load = useCallback(() => adminListKnowledge().then((r) => setDocs(r.items)).catch((e) => setMessage(String(e.message))).finally(() => setLoading(false)), []);
  useEffect(() => { void load(); }, [load]);
  const reset = () => { setEditing(null); setTitle(""); setContent(""); };
  const add = async (event: FormEvent) => {
    event.preventDefault();
    try { const doc = await adminAddKnowledge(scope, title, content); setMessage(doc.secrets_redacted ? t("kb.savedSecrets", { title: doc.title, n: doc.secrets_redacted }) : t("kb.saved", { title: doc.title })); reset(); await load(); } catch (e) { setMessage(err(e, t("ad.failed"))); }
  };
  const saveEdit = async (event: FormEvent) => {
    event.preventDefault();
    if (!editing) return;
    setPending(null);
    try {
      const doc = await editKnowledgeDoc(editing.id, { title, content });
      if (isApprovalRequired(doc)) { setMessage(""); setPending(doc); } else setMessage(t("kb.updated", { title: doc.title, v: doc.version }));
      reset();
      await load();
    } catch (e) { setMessage(err(e, t("kb.updateFailed"))); }
  };
  const startEdit = async (doc: KnowledgeDoc) => {
    try {
      const full = await getKnowledgeDoc(doc.id);
      setEditing(doc); setScope(doc.scope); setTitle(full.title); setContent(full.content); setMessage("");
    } catch (e) { setMessage(err(e, t("kb.loadFailed"))); }
  };
  const reindex = async (doc: KnowledgeDoc) => {
    try { const done = await reindexKnowledgeDoc(doc.id); setMessage(t("kb.reindexed", { title: done.title, v: done.version })); await load(); } catch (e) { setMessage(err(e, t("kb.reindexFailed"))); }
  };
  const upload = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    try { const doc = await adminUploadKnowledge(scope, file); setMessage(t("kb.uploaded", { title: doc.title })); await load(); } catch (e) { setMessage(err(e, t("kb.uploadFailed"))); }
  };
  const label = (value: string) => (AUDIENCES.some((a) => a.value === value) || value === "admin_kb" ? t(`aud.${value}` as Key) : value);
  return (
    <div className="panel">
      {message && <p className="notice" role="status">{message}</p>}
      {pending && <ApprovalNotice info={pending} />}
      <form onSubmit={editing ? saveEdit : add} className="kb-form">
        <label>{t("kb.who")}
          <select value={scope} disabled={editing !== null} onChange={(e) => setScope(e.target.value)}>{AUDIENCES.map((a) => <option key={a.value} value={a.value}>{label(a.value)}</option>)}</select>
        </label>
        <label>{t("kb.title")}<input dir="auto" required value={title} onChange={(e) => setTitle(e.target.value)} /></label>
        <label>{t("kb.content")}<textarea dir="auto" required rows={6} value={content} onChange={(e) => setContent(e.target.value)} placeholder={t("kb.placeholder")} /></label>
        <div className="row">
          {editing ? (
            <>
              <button className="btn btn--primary">{t("kb.save")}</button>
              <button type="button" className="btn btn--ghost" onClick={reset}>{t("kb.cancel")}</button>
            </>
          ) : (
            <>
              <button className="btn btn--primary">{t("kb.add")}</button>
              <label className="btn btn--ghost filebtn">{t("kb.upload")}<input type="file" hidden accept=".pdf,.docx,.txt,.md,.csv,.json" onChange={upload} /></label>
            </>
          )}
        </div>
        {editing && <p className="hint">{t("kb.editing", { title: editing.title, aud: label(editing.scope) })}</p>}
      </form>
      {loading && <p className="muted" role="status">{t("kb.loading")}</p>}
      {!loading && docs.length === 0 && <p className="muted empty-note">{t("kb.empty")}</p>}
      <div className="table-wrap"><table className="table table--stack">
        <thead><tr><th>{t("kb.doc")}</th><th>{t("kb.audience")}</th><th>{t("kb.version")}</th><th /></tr></thead>
        <tbody>
          {docs.map((d) => (
            <tr key={d.id}><td dir="auto" data-label={t("kb.doc")}>{d.title}</td><td data-label={t("kb.audience")}><span className="chip">{label(d.scope)}</span></td><td dir="ltr" data-label={t("kb.version")}>v{d.version}</td>
              <td className="row">
                <button className="link" aria-label={t("kb.editAria", { title: d.title })} onClick={() => startEdit(d)}>{t("kb.edit")}</button>
                <button className="link" aria-label={t("kb.reindexAria", { title: d.title })} onClick={() => reindex(d)}>{t("kb.reindex")}</button>
                <button className="link link--danger" aria-label={t("kb.deleteAria", { title: d.title })} onClick={async () => { setPending(null); try { const res = await adminDeleteKnowledge(d.id); if (isApprovalRequired(res)) { setMessage(""); setPending(res); } await load(); } catch (e) { setMessage(err(e, t("kb.deleteFailed"))); } }}>{t("kb.delete")}</button>
              </td></tr>
          ))}
        </tbody>
      </table></div>
    </div>
  );
}

function AuditLog() {
  const [entries, setEntries] = useState<AuditEntry[]>([]);
  const [action, setAction] = useState("");
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(true);
  const { t, lang } = useI18n();
  const [q, setQ] = useState("");
  const [outcome, setOutcome] = useState("");
  const [limit, setLimit] = useState(50);
  const [total, setTotal] = useState(0);
  const load = useCallback((filter: string, search = "", out = "", lim = 50) => {
    return getAuditLog(filter, search, out, lim).then((r) => { setEntries(r.items); setTotal(r.total ?? r.items.length); }).catch((e) => setMessage(err(e, t("ad.failed")))).finally(() => setLoading(false));
  }, [t]);
  useEffect(() => { void load(""); }, [load]);
  return (
    <div className="panel">
      {message && <p className="notice" role="status">{message}</p>}
      <form className="row filters" onSubmit={(e) => { e.preventDefault(); setLoading(true); setLimit(50); void load(action.trim(), q.trim(), outcome, 50); }}>
        <label>{t("au.action")}<input dir="ltr" value={action} onChange={(e) => setAction(e.target.value)} placeholder={t("au.actionPh")} /></label>
        <label>{t("au.search")}<input dir="auto" value={q} onChange={(e) => setQ(e.target.value)} /></label>
        <label>{t("au.outcome")}<select value={outcome} onChange={(e) => setOutcome(e.target.value)}><option value="">{t("au.any")}</option>{["success", "pending", "denied", "failure"].map((o) => <option key={o} value={o}>{t(`oc.${o}` as Key)}</option>)}</select></label>
        <button className="btn btn--ghost">{t("au.apply")}</button>
      </form>
      {loading && <p className="muted" role="status">{t("au.loading")}</p>}
      {!loading && entries.length === 0 && <p className="muted empty-note">{t("au.empty")}</p>}
      <div className="table-wrap"><table className="table table--stack">
        <thead><tr><th>{t("au.time")}</th><th>{t("au.actionCol")}</th><th>{t("au.resource")}</th><th>{t("au.outcome")}</th><th>{t("au.details")}</th></tr></thead>
        <tbody>
          {entries.map((entry) => (
            <tr key={entry.id}>
              <td dir="ltr" data-label={t("au.time")}>{new Date(entry.created_at).toLocaleString(lang === "ar" ? "ar-EG" : undefined)}</td>
              <td dir="ltr" className="cell-ltr" data-label={t("au.actionCol")}>{entry.action}</td>
              <td dir="ltr" className="cell-ltr" data-label={t("au.resource")}>{entry.resource_type}{entry.resource_id ? ` ${entry.resource_id}` : ""}</td>
              <td data-label={t("au.outcome")}><span className={entry.outcome === "success" ? "chip chip--ok" : "chip chip--warn"}>{["success", "pending", "denied", "failure"].includes(entry.outcome) ? t(`oc.${entry.outcome}` as Key) : entry.outcome}</span></td>
              <td data-label={t("au.details")}><code dir="ltr" className="cell-code">{Object.keys(entry.details).length ? JSON.stringify(entry.details) : "-"}</code></td>
            </tr>
          ))}
        </tbody>
      </table></div>
      {entries.length > 0 && <p className="muted small">{t("au.shown", { a: entries.length, b: total })}</p>}
      {entries.length < total && <button type="button" className="btn btn--ghost" onClick={() => { const next = limit + 50; setLimit(next); setLoading(true); void load(action.trim(), q.trim(), outcome, Math.min(next, 200)); }}>{t("au.more")}</button>}
      <p className="hint">{t("au.hint")}</p>
    </div>
  );
}

function Usage() {
  const { t: tu } = useI18n();
  const [days, setDays] = useState(7);
  const [state, setState] = useState<{ days: number; report: UsageReport | null }>({ days: 7, report: null });
  const [message, setMessage] = useState("");
  useEffect(() => {
    let alive = true;
    getUsage(days)
      .then((report) => { if (alive) setState({ days, report }); })
      .catch((e) => { if (alive) setMessage(e instanceof Error ? e.message : " "); });
    return () => { alive = false; };
  }, [days]);
  if (message) return <div className="panel"><p className="alert" role="alert">{message.trim() || tu("ug.unavailable")}</p></div>;
  if (state.days !== days || !state.report) return <div className="panel"><p className="muted" role="status">{tu("ug.loading")}</p></div>;
  const report = state.report;
  return (
    <div className="panel">
      <label>{tu("ug.window")}
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label={tu("ug.windowAria")}>
          {[7, 30, 90].map((d) => <option key={d} value={d}>{tu("ug.last", { d })}</option>)}
        </select>
      </label>
      <div className="metrics">
        <Metric label={tu("ug.modelCalls")} value={String(report.model_calls)} meta={tu("ug.tokensN", { n: report.input_tokens + report.output_tokens })} />
        <Metric label={tu("ug.cost")} value={`$${report.estimated_cost_usd.toFixed(4)}`} meta={tu("ug.freeOnly")} />
        <Metric label={tu("ug.runs")} value={String(report.runs.total)} meta={tu("ug.failedN", { n: report.runs.failed })} />
        <Metric label={tu("ug.agentCalls")} value={String(report.agent_calls)} meta={tu("ug.lastN", { n: report.window_days })} />
      </div>
      <h3>{tu("ug.byProvider")}</h3>
      <div className="providers">
        {report.by_provider.length === 0 && <span className="muted">{tu("ug.noCalls")}</span>}
        {report.by_provider.map((p) => <span key={p.provider} className="chip">{tu("ug.providerLine", { p: p.provider, c: p.calls, t: p.tokens })}</span>)}
      </div>
      <h3>{tu("ug.byModel")}</h3>
      <div className="providers">
        {report.by_model.map((m) => <span key={m.model} className="chip">{m.model}: {m.calls}</span>)}
      </div>
      <h3>{tu("ug.agents")}</h3>
      {(report.by_agent ?? []).length === 0 ? <p className="muted small">{tu("ug.none")}</p> : (
        <div className="table-wrap"><table className="table table--stack">
          <thead><tr><th>{tu("ug.agent")}</th><th className="num">{tu("ug.calls")}</th><th className="num">{tu("ug.tokens")}</th><th className="num">{tu("ug.avg")}</th><th className="num">{tu("ug.failed")}</th></tr></thead>
          <tbody>{(report.by_agent ?? []).map((a) => <tr key={a.agent}><td dir="ltr" data-label={tu("ug.agent")}>{a.agent}</td><td className="num" data-label={tu("ug.calls")}>{a.calls}</td><td className="num" data-label={tu("ug.tokens")}>{a.tokens}</td><td className="num" data-label={tu("ug.avg")}>{a.avg_ms}</td><td className="num" data-label={tu("ug.failed")}>{a.not_completed}</td></tr>)}</tbody>
        </table></div>
      )}
      {(report.daily ?? []).length > 0 && (
        <>
          <h3>{tu("ug.daily")}</h3>
          <div className="bars" role="img" aria-label={tu("ug.daily")}>
            {(report.daily ?? []).map((d) => <div key={d.day} className="bars__col" title={`${d.day}: ${d.calls}`}><i style={{ height: `${Math.max(6, (d.calls / Math.max(...(report.daily ?? []).map((x) => x.calls))) * 100)}%` }} /><small dir="ltr">{d.day.slice(5)}</small></div>)}
          </div>
        </>
      )}
      <p className="hint">{report.note === "Free or local models only; cost is the registry estimate." ? tu("ug.note") : report.note}</p>
    </div>
  );
}

function Health() {
  const { t } = useI18n();
  const [overview, setOverview] = useState<OperationsOverview | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { getOperationsOverview().then(setOverview).catch((e) => setError(e instanceof Error ? e.message : " ")); }, []);
  if (error) return <div className="panel"><p className="alert" role="alert">{error.trim() || t("ug.unavailable")}</p></div>;
  if (!overview) return <div className="panel"><p className="muted" role="status">{t("hl.loading")}</p></div>;
  const s = overview.summary;
  return (
    <div className="panel">
      <div className="metrics">
        <Metric label={t("ug.runs")} value={String(s.runs_total)} meta={t("hl.errors", { p: (s.run_error_rate * 100).toFixed(1) })} />
        <Metric label={t("hl.toolCalls")} value={String(s.tool_calls_total)} meta={t("hl.toolFailed", { p: (s.tool_failure_rate * 100).toFixed(1) })} />
        <Metric label={t("hl.chunks")} value={String(s.documents_indexed_chunks)} meta={t("hl.knowledge")} />
        <Metric label={t("hl.cost")} value={`$${Number(overview.cost.estimated_usd).toFixed(4)}`} meta={t("ug.freeOnly")} />
      </div>
      <h3>{t("hl.providers")}</h3>
      <div className="providers">
        {overview.providers.map((p) => <span key={p.provider} className={p.available ? "chip chip--ok" : "chip chip--warn"}>{p.provider}: {p.available ? t("hl.available") : t("hl.fallback")}</span>)}
      </div>
    </div>
  );
}

function Metric({ label, value, meta }: { label: string; value: string; meta: string }) {
  return <article className="metric"><span className="muted small">{label}</span><strong>{value}</strong><span className="muted small">{meta}</span></article>;
}
