import { ChangeEvent, FormEvent, useEffect, useRef, useState } from "react";

import { Account, cancelRun, ConversationDetail, createRun, deleteMyFile, KnowledgeDoc, listMyFiles, streamRun, uploadMyFile } from "../api/client";

type Step = { agent: string; text: string };
type View = { id: string; role: "user" | "assistant"; content: string; steps?: Step[]; pending?: boolean };

const AGENT_LABEL: Record<string, string> = { guard: "Security", analyzer: "Analyzer", data: "Data", knowledge: "Knowledge", writer: "Writer" };

export default function Chat({ account, conversation, onChanged, onReload }: { account: Account; conversation: ConversationDetail; onChanged: () => void; onReload: () => Promise<void> | void }) {
  const [live, setLive] = useState<View[]>([]);
  const messages: View[] = [...conversation.messages.map((m) => ({ id: m.id, role: m.role, content: m.content })), ...live];
  const setMessages = setLive;
  const [draft, setDraft] = useState("");
  const [runId, setRunId] = useState("");
  const [error, setError] = useState("");
  const [files, setFiles] = useState<KnowledgeDoc[]>([]);
  const [uploading, setUploading] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);
  const picker = useRef<HTMLInputElement>(null);

  useEffect(() => { listMyFiles().then((r) => setFiles(r.items)).catch(() => undefined); }, [conversation.id]);
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [conversation.messages, live]);

  const send = async (event: FormEvent) => {
    event.preventDefault();
    const content = draft.trim();
    if (!content || runId) return;
    setDraft("");
    setError("");
    setMessages([{ id: "u-pending", role: "user", content }, { id: "a-pending", role: "assistant", content: "", steps: [], pending: true }]);
    try {
      const run = await createRun(conversation.id, content);
      setRunId(run.id);
      await streamRun(run, (type, data) => {
        if (type === "agent_step") setMessages((cur) => cur.map((m) => (m.id === "a-pending" ? { ...m, steps: [...(m.steps ?? []), { agent: String(data.agent_id), text: String(data.message) }] } : m)));
        if (type === "message_delta") setMessages((cur) => cur.map((m) => (m.id === "a-pending" ? { ...m, content: m.content + String(data.delta ?? "") } : m)));
        if (type === "run_failed") setError(String(data.reason ?? "The request failed."));
      });
      await onReload();
      setLive([]);
      onChanged();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Run failed.");
      await onReload();
      setLive([]);
    } finally {
      setRunId("");
    }
  };

  const attach = async (event: ChangeEvent<HTMLInputElement>) => {
    const list = Array.from(event.target.files ?? []);
    event.target.value = "";
    if (!list.length) return;
    setUploading(true);
    setError("");
    try {
      for (const file of list) {
        const doc = await uploadMyFile(file, conversation.id);
        setFiles((cur) => [doc, ...cur.filter((d) => d.id !== doc.id && d.title !== doc.title)]);
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const removeFile = async (id: string) => {
    await deleteMyFile(id).catch(() => undefined);
    setFiles((cur) => cur.filter((d) => d.id !== id));
  };

  const staff = account.workspace === "internal";
  return (
    <section className="chat">
      <header className="chat__head">
        <div>
          <h2 dir="auto">{conversation.title}</h2>
          <p className="muted">{staff ? `${account.role} workspace` : "Customer support"} · replies in your language</p>
        </div>
      </header>
      <div className="messages" role="log" aria-live="polite" aria-label="Conversation" tabIndex={0}>
        {messages.length === 0 && (
          <div className="empty">
            <h3>How can I help?</h3>
            <p>{staff ? "Ask about orders, customers, stock or your department's data and policies." : "Ask about your orders, prices, returns or delivery. You can also attach a file."}</p>
          </div>
        )}
        {messages.map((m) => (
          <article key={m.id} className={`bubble bubble--${m.role}`}>
            <span className="bubble__who" >{m.role === "user" ? "You" : "Nexus assistant"}</span>
            {m.role === "assistant" && m.steps && m.steps.length > 0 && (
              <details className="steps" open={m.pending}>
                <summary>{m.pending ? "Working…" : "How I answered"}</summary>
                <ul>{m.steps.map((s, i) => <li key={i}><b>{AGENT_LABEL[s.agent] ?? s.agent}</b> {s.text}</li>)}</ul>
              </details>
            )}
            <p dir="auto">{m.content || (m.pending ? "…" : "")}</p>
          </article>
        ))}
        <div ref={bottom} />
      </div>
      {files.length > 0 && (
        <div className="files" aria-label="Your private files">
          <span className="muted">Private files:</span>
          {files.slice(0, 6).map((f) => (
            <span key={f.id} className="chip chip--file" title="Only you can use this file">{f.title}<button aria-label={`Remove ${f.title}`} onClick={() => removeFile(f.id)}>×</button></span>
          ))}
        </div>
      )}
      {error && <p className="alert" role="alert">{error}</p>}
      <form className="composer" onSubmit={send}>
        <input ref={picker} type="file" hidden multiple accept=".pdf,.docx,.txt,.md,.csv,.json,.tsv" onChange={attach} />
        <button type="button" className="btn btn--ghost" onClick={() => picker.current?.click()} disabled={uploading} title="Attach a file. It stays private to you.">{uploading ? "Uploading…" : "Attach"}</button>
        <textarea dir="auto" aria-label="Message" rows={1} value={draft} placeholder="Type your message…" disabled={Boolean(runId)} onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(e as unknown as FormEvent); } }} />
        {runId ? <button type="button" className="btn" onClick={() => { cancelRun(runId).catch(() => setError("Could not stop the run.")); }}>Stop</button> : <button className="btn btn--primary" disabled={!draft.trim()}>Send</button>}
      </form>
    </section>
  );
}
