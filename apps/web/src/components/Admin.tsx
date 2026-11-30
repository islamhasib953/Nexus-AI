import { ChangeEvent, FormEvent, useCallback, useEffect, useState } from "react";

import { adminAddKnowledge, adminDeleteKnowledge, adminListKnowledge, adminListUsers, adminSetRole, adminUploadKnowledge, AdminUser, AUDIENCES, getOperationsOverview, KnowledgeDoc, OperationsOverview, ROLES } from "../api/client";

type Tab = "users" | "knowledge" | "health";

export default function Admin({ selfId }: { selfId: string }) {
  const [tab, setTab] = useState<Tab>("users");
  return (
    <section className="admin">
      <header className="chat__head"><div><h2>Administration</h2><p className="muted">Manage who can see what, and what the assistant knows.</p></div></header>
      <div className="tabs tabs--page" role="tablist" aria-label="Administration sections">
        {(["users", "knowledge", "health"] as Tab[]).map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? "tab tab--on" : "tab"} onClick={() => setTab(t)}>{t === "users" ? "Users & roles" : t === "knowledge" ? "Knowledge" : "Service health"}</button>
        ))}
      </div>
      {tab === "users" && <Users selfId={selfId} />}
      {tab === "knowledge" && <Knowledge />}
      {tab === "health" && <Health />}
    </section>
  );
}

function Users({ selfId }: { selfId: string }) {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState("");
  const load = useCallback(() => adminListUsers().then((r) => setUsers(r.items)).catch((e) => setMessage(String(e.message))).finally(() => setLoading(false)), []);
  useEffect(() => { void load(); }, [load]);
  const change = async (user: AdminUser, role: string) => {
    try { await adminSetRole(user.user_id, role); setMessage(`${user.email} is now ${role}.`); await load(); } catch (e) { setMessage(e instanceof Error ? e.message : "Failed."); }
  };
  return (
    <div className="panel">
      {message && <p className="notice" role="status">{message}</p>}
      {loading && <p className="muted" role="status">Loading users…</p>}
      <div className="table-wrap"><table className="table">
        <thead><tr><th>Name</th><th>Email</th><th>Role</th></tr></thead>
        <tbody>
          {users.map((u) => (
            <tr key={u.user_id}>
              <td>{u.full_name || "-"}</td><td>{u.email}</td>
              <td>
                <select value={u.role} disabled={u.user_id === selfId} onChange={(e) => change(u, e.target.value)} aria-label={`Role for ${u.email}`}>
                  {ROLES.map((r) => <option key={r} value={r}>{r === "customer" ? "customer" : r === "admin" ? "admin" : `${r} department`}</option>)}
                </select>
              </td>
            </tr>
          ))}
        </tbody>
      </table></div>
      <p className="hint">Everyone who signs up starts as a customer. Changing a role takes effect on their next message.</p>
    </div>
  );
}

function Knowledge() {
  const [docs, setDocs] = useState<KnowledgeDoc[]>([]);
  const [scope, setScope] = useState("customer_kb");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(true);
  const load = useCallback(() => adminListKnowledge().then((r) => setDocs(r.items)).catch((e) => setMessage(String(e.message))).finally(() => setLoading(false)), []);
  useEffect(() => { void load(); }, [load]);
  const add = async (event: FormEvent) => {
    event.preventDefault();
    try { const doc = await adminAddKnowledge(scope, title, content); setMessage(`Saved "${doc.title}"${doc.secrets_redacted ? ` (${doc.secrets_redacted} secret(s) removed)` : ""}.`); setTitle(""); setContent(""); await load(); } catch (e) { setMessage(e instanceof Error ? e.message : "Failed."); }
  };
  const upload = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    try { const doc = await adminUploadKnowledge(scope, file); setMessage(`Uploaded "${doc.title}".`); await load(); } catch (e) { setMessage(e instanceof Error ? e.message : "Upload failed."); }
  };
  const label = (value: string) => AUDIENCES.find((a) => a.value === value)?.label ?? value;
  return (
    <div className="panel">
      {message && <p className="notice" role="status">{message}</p>}
      <form onSubmit={add} className="kb-form">
        <label>Who can use it
          <select value={scope} onChange={(e) => setScope(e.target.value)}>{AUDIENCES.map((a) => <option key={a.value} value={a.value}>{a.label}</option>)}</select>
        </label>
        <label>Title<input dir="auto" required value={title} onChange={(e) => setTitle(e.target.value)} /></label>
        <label>Content<textarea dir="auto" required rows={6} value={content} onChange={(e) => setContent(e.target.value)} placeholder="Paste a policy, FAQ or procedure…" /></label>
        <div className="row">
          <button className="btn btn--primary">Add to knowledge</button>
          <label className="btn btn--ghost filebtn">Upload a file<input type="file" hidden accept=".pdf,.docx,.txt,.md,.csv,.json" onChange={upload} /></label>
        </div>
      </form>
      {loading && <p className="muted" role="status">Loading knowledge…</p>}
      {!loading && docs.length === 0 && <p className="muted">No documents yet.</p>}
      <div className="table-wrap"><table className="table">
        <thead><tr><th>Document</th><th>Audience</th><th>Version</th><th /></tr></thead>
        <tbody>
          {docs.map((d) => (
            <tr key={d.id}><td>{d.title}</td><td><span className="chip">{label(d.scope)}</span></td><td>v{d.version}</td>
              <td><button className="link link--danger" aria-label={`Delete ${d.title}`} onClick={async () => { try { await adminDeleteKnowledge(d.id); await load(); } catch (e) { setMessage(e instanceof Error ? e.message : "Delete failed."); } }}>Delete</button></td></tr>
          ))}
        </tbody>
      </table></div>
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
