import { ChangeEvent, FormEvent, useCallback, useEffect, useState } from "react";

import ApprovalNotice from "./ApprovalNotice";
import AgentSettings from "./AgentSettings";
import PolicyEditor from "./PolicyEditor";
import { useI18n } from "../lib/i18n";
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
    { id: "users", label: "Users & roles" },
    { id: "knowledge", label: "Knowledge" },
    { id: "audit", label: "Audit log" },
    { id: "usage", label: "Usage & cost" },
    { id: "health", label: "Service health" },
    { id: "policy", label: tr("pol.tab") },
    { id: "agents", label: tr("ag.tab") },
  ];
  return (
    <section className="admin">
      <header className="chat__head"><div><h2>Administration</h2><p className="muted">Manage who can see what, and what the assistant knows.</p></div></header>
      <div className="tabs tabs--page" role="tablist" aria-label="Administration sections">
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
      if (isApprovalRequired(res)) { setMessage(""); setPending(res); } else setMessage(`${user.email} is now ${role}.`);
      await load();
    } catch (e) { setMessage(err(e, "Failed.")); }
  };
  const toggle = async (user: AdminUser) => {
    try {
      const next = !user.is_active;
      setPending(null);
      const res = await setUserActive(user.user_id, next);
      if (isApprovalRequired(res)) { setMessage(""); setPending(res); } else setMessage(`${user.email} ${next ? "reactivated" : "deactivated"}.`);
      await load();
    } catch (e) { setMessage(err(e, "Failed.")); }
  };
  return (
    <div className="panel">
      {message && <p className="notice" role="status">{message}</p>}
      {pending && <ApprovalNotice info={pending} />}
      {loading && <p className="muted" role="status">Loading users…</p>}
      <div className="filters">
        <input type="search" dir="auto" aria-label={t("us.search")} placeholder={t("us.search")} value={q} onChange={(e) => setQ(e.target.value)} />
        <select aria-label={t("us.allRoles")} value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)}><option value="">{t("us.allRoles")}</option>{ROLES.map((r) => <option key={r} value={r}>{r}</option>)}</select>
        <select aria-label={t("us.allStatus")} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}><option value="">{t("us.allStatus")}</option><option value="active">{t("us.active")}</option><option value="inactive">{t("us.inactive")}</option></select>
        <span className="muted small">{t("us.total", { n: shown.length })}{users.some((u) => !u.is_active) ? ` · ${t("us.inactiveN", { n: users.filter((u) => !u.is_active).length })}` : ""}</span>
      </div>
      {!loading && shown.length === 0 && <p className="muted empty-note" role="status">{t("us.noMatch")}</p>}
      <div className="table-wrap"><table className="table">
        <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th /></tr></thead>
        <tbody>
          {shown.map((u) => (
            <tr key={u.user_id}>
              <td>{u.full_name || "-"}</td><td>{u.email}</td>
              <td>
                <select value={u.role} disabled={u.user_id === selfId} onChange={(e) => change(u, e.target.value)} aria-label={`Role for ${u.email}`}>
                  {ROLES.map((r) => <option key={r} value={r}>{r === "customer" ? "customer" : r === "admin" ? "admin" : `${r} department`}</option>)}
                </select>
              </td>
              <td><span className={u.is_active ? "chip chip--ok" : "chip chip--warn"}>{u.is_active ? "active" : "inactive"}</span></td>
              <td>
                <button className="link link--danger" disabled={u.user_id === selfId} aria-label={`${u.is_active ? "Deactivate" : "Reactivate"} ${u.email}`} onClick={() => toggle(u)}>
                  {u.is_active ? "Deactivate" : "Reactivate"}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table></div>
      <p className="hint">Everyone who signs up starts as a customer. Changing a role takes effect on their next message. Deactivated accounts cannot log in; reactivating also clears a login lockout.</p>
    </div>
  );
}

function Knowledge() {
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
    try { const doc = await adminAddKnowledge(scope, title, content); setMessage(`Saved "${doc.title}"${doc.secrets_redacted ? ` (${doc.secrets_redacted} secret(s) removed)` : ""}.`); reset(); await load(); } catch (e) { setMessage(err(e, "Failed.")); }
  };
  const saveEdit = async (event: FormEvent) => {
    event.preventDefault();
    if (!editing) return;
    setPending(null);
    try {
      const doc = await editKnowledgeDoc(editing.id, { title, content });
      if (isApprovalRequired(doc)) { setMessage(""); setPending(doc); } else setMessage(`Updated "${doc.title}" (v${doc.version}, re-indexed).`);
      reset();
      await load();
    } catch (e) { setMessage(err(e, "Update failed.")); }
  };
  const startEdit = async (doc: KnowledgeDoc) => {
    try {
      const full = await getKnowledgeDoc(doc.id);
      setEditing(doc); setScope(doc.scope); setTitle(full.title); setContent(full.content); setMessage("");
    } catch (e) { setMessage(err(e, "Could not load the document.")); }
  };
  const reindex = async (doc: KnowledgeDoc) => {
    try { const done = await reindexKnowledgeDoc(doc.id); setMessage(`Re-indexed "${done.title}" (v${done.version}).`); await load(); } catch (e) { setMessage(err(e, "Re-index failed.")); }
  };
  const upload = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    try { const doc = await adminUploadKnowledge(scope, file); setMessage(`Uploaded "${doc.title}".`); await load(); } catch (e) { setMessage(err(e, "Upload failed.")); }
  };
  const label = (value: string) => AUDIENCES.find((a) => a.value === value)?.label ?? value;
  return (
    <div className="panel">
      {message && <p className="notice" role="status">{message}</p>}
      {pending && <ApprovalNotice info={pending} />}
      <form onSubmit={editing ? saveEdit : add} className="kb-form">
        <label>Who can use it
          <select value={scope} disabled={editing !== null} onChange={(e) => setScope(e.target.value)}>{AUDIENCES.map((a) => <option key={a.value} value={a.value}>{a.label}</option>)}</select>
        </label>
        <label>Title<input dir="auto" required value={title} onChange={(e) => setTitle(e.target.value)} /></label>
        <label>Content<textarea dir="auto" required rows={6} value={content} onChange={(e) => setContent(e.target.value)} placeholder="Paste a policy, FAQ or procedure…" /></label>
        <div className="row">
          {editing ? (
            <>
              <button className="btn btn--primary">Save changes</button>
              <button type="button" className="btn btn--ghost" onClick={reset}>Cancel edit</button>
            </>
          ) : (
            <>
              <button className="btn btn--primary">Add to knowledge</button>
              <label className="btn btn--ghost filebtn">Upload a file<input type="file" hidden accept=".pdf,.docx,.txt,.md,.csv,.json" onChange={upload} /></label>
            </>
          )}
        </div>
        {editing && <p className="hint">Editing "{editing.title}". Saving creates a new version and re-indexes it; the audience stays {label(editing.scope)}.</p>}
      </form>
      {loading && <p className="muted" role="status">Loading knowledge…</p>}
      {!loading && docs.length === 0 && <p className="muted empty-note">No documents yet.</p>}
      <div className="table-wrap"><table className="table">
        <thead><tr><th>Document</th><th>Audience</th><th>Version</th><th /></tr></thead>
        <tbody>
          {docs.map((d) => (
            <tr key={d.id}><td>{d.title}</td><td><span className="chip">{label(d.scope)}</span></td><td>v{d.version}</td>
              <td className="row">
                <button className="link" aria-label={`Edit ${d.title}`} onClick={() => startEdit(d)}>Edit</button>
                <button className="link" aria-label={`Re-index ${d.title}`} onClick={() => reindex(d)}>Re-index</button>
                <button className="link link--danger" aria-label={`Delete ${d.title}`} onClick={async () => { setPending(null); try { const res = await adminDeleteKnowledge(d.id); if (isApprovalRequired(res)) { setMessage(""); setPending(res); } await load(); } catch (e) { setMessage(err(e, "Delete failed.")); } }}>Delete</button>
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
  const { t } = useI18n();
  const [q, setQ] = useState("");
  const [outcome, setOutcome] = useState("");
  const [limit, setLimit] = useState(50);
  const [total, setTotal] = useState(0);
  const load = useCallback((filter: string, search = "", out = "", lim = 50) => {
    return getAuditLog(filter, search, out, lim).then((r) => { setEntries(r.items); setTotal(r.total ?? r.items.length); }).catch((e) => setMessage(err(e, "Failed."))).finally(() => setLoading(false));
  }, []);
  useEffect(() => { void load(""); }, [load]);
  return (
    <div className="panel">
      {message && <p className="notice" role="status">{message}</p>}
      <form className="row filters" onSubmit={(e) => { e.preventDefault(); setLoading(true); setLimit(50); void load(action.trim(), q.trim(), outcome, 50); }}>
        <label>Action filter<input value={action} onChange={(e) => setAction(e.target.value)} placeholder="e.g. user. or finance." /></label>
        <label>{t("au.search")}<input dir="auto" value={q} onChange={(e) => setQ(e.target.value)} /></label>
        <label>{t("au.outcome")}<select value={outcome} onChange={(e) => setOutcome(e.target.value)}><option value="">{t("au.any")}</option>{["success", "pending", "denied", "failure"].map((o) => <option key={o} value={o}>{o}</option>)}</select></label>
        <button className="btn btn--ghost">Apply</button>
      </form>
      {loading && <p className="muted" role="status">Loading audit log…</p>}
      {!loading && entries.length === 0 && <p className="muted empty-note">No audit entries yet.</p>}
      <div className="table-wrap"><table className="table">
        <thead><tr><th>Time</th><th>Action</th><th>Resource</th><th>Outcome</th><th>Details</th></tr></thead>
        <tbody>
          {entries.map((entry) => (
            <tr key={entry.id}>
              <td>{new Date(entry.created_at).toLocaleString()}</td>
              <td>{entry.action}</td>
              <td>{entry.resource_type}{entry.resource_id ? ` ${entry.resource_id}` : ""}</td>
              <td><span className={entry.outcome === "success" ? "chip chip--ok" : "chip chip--warn"}>{entry.outcome}</span></td>
              <td><code>{Object.keys(entry.details).length ? JSON.stringify(entry.details) : "-"}</code></td>
            </tr>
          ))}
        </tbody>
      </table></div>
      {entries.length > 0 && <p className="muted small">{t("au.shown", { a: entries.length, b: total })}</p>}
      {entries.length < total && <button type="button" className="btn btn--ghost" onClick={() => { const next = limit + 50; setLimit(next); setLoading(true); void load(action.trim(), q.trim(), outcome, Math.min(next, 200)); }}>{t("au.more")}</button>}
      <p className="hint">Every sensitive action is recorded here: role and status changes, knowledge edits, tool executions, refund and credit-note decisions.</p>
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
      .catch((e) => { if (alive) setMessage(err(e, "Unavailable")); });
    return () => { alive = false; };
  }, [days]);
  if (message) return <div className="panel"><p className="alert" role="alert">{message}</p></div>;
  if (state.days !== days || !state.report) return <div className="panel"><p className="muted" role="status">Loading usage…</p></div>;
  const report = state.report;
  return (
    <div className="panel">
      <label>Window
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Usage window">
          {[7, 30, 90].map((d) => <option key={d} value={d}>last {d} days</option>)}
        </select>
      </label>
      <div className="metrics">
        <Metric label="Model calls" value={String(report.model_calls)} meta={`${report.input_tokens + report.output_tokens} tokens`} />
        <Metric label="Estimated cost" value={`$${report.estimated_cost_usd.toFixed(4)}`} meta="free models only" />
        <Metric label="Runs" value={String(report.runs.total)} meta={`${report.runs.failed} failed`} />
        <Metric label="Agent calls" value={String(report.agent_calls)} meta={`last ${report.window_days} days`} />
      </div>
      <h3>By provider</h3>
      <div className="providers">
        {report.by_provider.length === 0 && <span className="muted">No model calls in this window.</span>}
        {report.by_provider.map((p) => <span key={p.provider} className="chip">{p.provider}: {p.calls} calls, {p.tokens} tokens</span>)}
      </div>
      <h3>By model</h3>
      <div className="providers">
        {report.by_model.map((m) => <span key={m.model} className="chip">{m.model}: {m.calls}</span>)}
      </div>
      <h3>{tu("ug.agents")}</h3>
      {(report.by_agent ?? []).length === 0 ? <p className="muted small">{tu("ug.none")}</p> : (
        <div className="table-wrap"><table className="table">
          <thead><tr><th>{tu("ug.agent")}</th><th className="num">{tu("ug.calls")}</th><th className="num">{tu("ug.tokens")}</th><th className="num">{tu("ug.avg")}</th><th className="num">{tu("ug.failed")}</th></tr></thead>
          <tbody>{(report.by_agent ?? []).map((a) => <tr key={a.agent}><td>{a.agent}</td><td className="num">{a.calls}</td><td className="num">{a.tokens}</td><td className="num">{a.avg_ms}</td><td className="num">{a.not_completed}</td></tr>)}</tbody>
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
      <p className="hint">{report.note}</p>
    </div>
  );
}

function Health() {
  const [overview, setOverview] = useState<OperationsOverview | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { getOperationsOverview().then(setOverview).catch((e) => setError(e instanceof Error ? e.message : "Unavailable")); }, []);
  if (error) return <div className="panel"><p className="alert" role="alert">{error}</p></div>;
  if (!overview) return <div className="panel"><p className="muted" role="status">Loading service health…</p></div>;
  const s = overview.summary;
  return (
    <div className="panel">
      <div className="metrics">
        <Metric label="Runs" value={String(s.runs_total)} meta={`${(s.run_error_rate * 100).toFixed(1)}% errors`} />
        <Metric label="Tool calls" value={String(s.tool_calls_total)} meta={`${(s.tool_failure_rate * 100).toFixed(1)}% failed`} />
        <Metric label="Indexed chunks" value={String(s.documents_indexed_chunks)} meta="knowledge" />
        <Metric label="Model cost" value={`$${Number(overview.cost.estimated_usd).toFixed(4)}`} meta="free models only" />
      </div>
      <h3>Model providers</h3>
      <div className="providers">
        {overview.providers.map((p) => <span key={p.provider} className={p.available ? "chip chip--ok" : "chip chip--warn"}>{p.provider}: {p.available ? "available" : "fallback active"}</span>)}
      </div>
    </div>
  );
}

function Metric({ label, value, meta }: { label: string; value: string; meta: string }) {
  return <article className="metric"><span className="muted small">{label}</span><strong>{value}</strong><span className="muted small">{meta}</span></article>;
}
