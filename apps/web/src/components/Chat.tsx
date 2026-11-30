import { FormEvent, useEffect, useMemo, useRef, useState } from "react";

import { Account, cancelRun, Citation, ConversationDetail, createRun, deleteMyFile, Handoff, KnowledgeDoc, listMyFiles, streamRun, ToolResult, uploadMyFile } from "../api/client";
import { Key, useI18n } from "../lib/i18n";
import { Markdown } from "../lib/markdown";
import { roleProfile } from "../lib/roles";
import { isHandoff, mergeHandoff } from "../lib/trace";
import { SavedTrace, TraceView } from "./AgentTrace";
import FilePanel from "./FilePanel";
import Sources, { citationsFromText } from "./Sources";
import ToolCards from "./ToolCards";

type Step = { agent: string; text: string };
type Extras = { tools: ToolResult[]; citations: Citation[]; runId?: string };
type View = { id: string; role: "user" | "assistant"; content: string; steps?: Step[]; pending?: boolean; tools: ToolResult[]; citations: Citation[]; runId?: string; handoffs?: Handoff[] };

// Structured results from the live turn, kept so cards survive the reload that swaps in saved messages.
const KEEP = new Map<string, Extras>();
const keepKey = (conversationId: string, content: string) => `${conversationId}\u0000${content.trim()}`;

export function Welcome({ account, onPick, disabled }: { account: Account; onPick?: (prompt: string) => void; disabled?: boolean }) {
  const { lang, t } = useI18n();
  const profile = roleProfile(account.role);
  const first = account.full_name?.split(" ")[0];
  return (
    <div className="welcome">
      <p className="welcome__kicker">{first ? `${first} · ` : ""}{profile.label[lang]} · {profile.kicker[lang]}</p>
      <h3>{t("chat.welcomeTitle")}</h3>
      <p className="welcome__intro">{profile.intro[lang]}</p>
      {onPick && (
        <>
          <p className="welcome__try">{t("chat.tryAsking")}</p>
          <ul className="prompts">
            {profile.prompts[lang].map((p) => <li key={p}><button type="button" className="prompt" dir="auto" disabled={disabled} onClick={() => onPick(p)}>{p}</button></li>)}
          </ul>
        </>
      )}
    </div>
  );
}

function Assistant({ m, t, onDecided }: { m: View; t: (k: Key, v?: Record<string, string | number>) => string; onDecided: () => void }) {
  const [open, setOpen] = useState(0);
  const [copied, setCopied] = useState(false);
  const citations = m.citations.length ? m.citations : citationsFromText(m.content);
  const copy = () => { void navigator.clipboard?.writeText(m.content).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); }, () => undefined); };
  return (
    <>
      {m.steps && m.steps.length > 0 && (
        <details className="steps" open={m.pending}>
          <summary>{m.pending ? t("chat.working") : t("chat.how")}</summary>
          <ul>{m.steps.map((s, i) => <li key={i}><b>{(["guard", "analyzer", "data", "knowledge", "writer"].includes(s.agent) ? t(`agent.${s.agent}` as Key) : s.agent)}</b> {s.text}</li>)}</ul>
        </details>
      )}
      {m.pending ? (m.handoffs?.length ? <TraceView handoffs={m.handoffs} live status="running" /> : null) : m.runId && <SavedTrace runId={m.runId} />}
      <ToolCards results={m.tools} onDecided={onDecided} />
      {m.content ? <Markdown text={m.content} onCite={citations.length ? (n) => setOpen((cur) => (cur === n ? 0 : n)) : undefined} /> : m.pending && <span className="typing" role="status" aria-label={t("chat.working")}><i /><i /><i /></span>}
      <Sources citations={citations} openIndex={open} onToggle={(n) => setOpen((cur) => (cur === n ? 0 : n))} />
      {!m.pending && m.content && <button type="button" className="link bubble__copy" onClick={copy}>{copied ? t("chat.copied") : t("chat.copy")}</button>}
    </>
  );
}

export default function Chat({ account, conversation, onChanged, onReload }: { account: Account; conversation: ConversationDetail; onChanged: () => void; onReload: () => Promise<void> | void }) {
  const { t, lang } = useI18n();
  const [live, setLive] = useState<View[]>([]);
  const [draft, setDraft] = useState("");
  const [runId, setRunId] = useState("");
  const [error, setError] = useState("");
  const [files, setFiles] = useState<KnowledgeDoc[]>([]);
  const [panel, setPanel] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [finding, setFinding] = useState(false);
  const [query, setQuery] = useState("");
  const [hit, setHit] = useState(0);
  const bottom = useRef<HTMLDivElement>(null);
  const log = useRef<HTMLDivElement>(null);

  const saved: View[] = useMemo(() => conversation.messages.map((m) => {
    const kept = m.role === "assistant" ? KEEP.get(keepKey(conversation.id, m.content)) : undefined;
    return { id: m.id, role: m.role, content: m.content, tools: m.meta?.tool_results ?? kept?.tools ?? [], citations: m.meta?.citations ?? kept?.citations ?? [], runId: m.role === "assistant" ? (m.run_id ?? m.meta?.run_id ?? kept?.runId ?? undefined) : undefined };
  }), [conversation.messages, conversation.id]);
  const messages: View[] = useMemo(() => [...saved, ...live], [saved, live]);

  const needle = query.trim().toLowerCase();
  const matches = useMemo(() => (needle ? messages.filter((m) => m.content.toLowerCase().includes(needle)).map((m) => m.id) : []), [messages, needle]);

  useEffect(() => { listMyFiles().then((r) => setFiles(r.items)).catch(() => undefined); }, [conversation.id]);
  useEffect(() => { if (!needle) bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [conversation.messages, live, needle]);
  useEffect(() => {
    if (!matches.length) return;
    log.current?.querySelector(`[data-mid="${CSS.escape(matches[hit % matches.length])}"]`)?.scrollIntoView({ block: "center" });
  }, [matches, hit]);

  const run = async (content: string) => {
    if (!content || runId) return;
    setError("");
    setLive([{ id: "u-pending", role: "user", content, tools: [], citations: [] }, { id: "a-pending", role: "assistant", content: "", steps: [], pending: true, tools: [], citations: [] }]);
    const patch = (fn: (m: View) => View) => setLive((cur) => cur.map((m) => (m.id === "a-pending" ? fn(m) : m)));
    const extras: Extras = { tools: [], citations: [] };
    let answer = "";
    try {
      const started = await createRun(conversation.id, content);
      setRunId(started.id);
      extras.runId = started.id;
      await streamRun(started, (type, data) => {
        if (type === "agent_step") patch((m) => ({ ...m, steps: [...(m.steps ?? []), { agent: String(data.agent_id), text: String(data.message) }] }));
        if (type === "message_delta") { answer += String(data.delta ?? ""); patch((m) => ({ ...m, content: m.content + String(data.delta ?? "") })); }
        if (type === "handoff" && isHandoff(data)) patch((m) => ({ ...m, handoffs: mergeHandoff(m.handoffs ?? [], data) }));
        if (type === "tool_result") { const r = data as unknown as ToolResult; extras.tools.push(r); patch((m) => ({ ...m, tools: [...m.tools, r] })); }
        if (type === "citations" && Array.isArray(data.citations)) { extras.citations = data.citations as Citation[]; patch((m) => ({ ...m, citations: extras.citations })); }
        if (type === "run_failed") setError(String(data.reason ?? t("chat.runFailed")));
      });
      if (answer && (extras.tools.length || extras.citations.length || extras.runId)) KEEP.set(keepKey(conversation.id, answer), extras);
      await onReload();
      setLive([]);
      onChanged();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("chat.runError"));
      await onReload();
      setLive([]);
    } finally {
      setRunId("");
    }
  };

  const send = (event: FormEvent) => {
    event.preventDefault();
    const content = draft.trim();
    if (!content || runId) return;
    setDraft("");
    void run(content);
  };

  const upload = async (list: File[]) => {
    setUploading(true);
    setPanel(true);
    setError("");
    try {
      for (const file of list) {
        const doc = await uploadMyFile(file, conversation.id);
        setFiles((cur) => [doc, ...cur.filter((d) => d.id !== doc.id && d.title !== doc.title)]);
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("chat.uploadFailed"));
    } finally {
      setUploading(false);
    }
  };

  const removeFile = async (id: string) => {
    await deleteMyFile(id).catch(() => undefined);
    setFiles((cur) => cur.filter((d) => d.id !== id));
  };

  const profile = roleProfile(account.role);
  const staff = account.workspace === "internal";
  const picker = useRef<HTMLInputElement>(null);
  return (
    <section className={panel ? "chat chat--panel" : "chat"}>
      <header className="chat__head">
        <div className="chat__titles">
          <h2 dir="auto">{conversation.title}</h2>
          <p className="muted">{staff ? `${profile.label[lang]} · ` : ""}{t("chat.replies")}</p>
        </div>
        <div className="chat__tools">
          <button type="button" className={finding ? "btn btn--ghost btn--on" : "btn btn--ghost"} aria-pressed={finding} onClick={() => { setFinding((v) => !v); setQuery(""); }}>{t("chat.findIn")}</button>
          <button type="button" className={panel ? "btn btn--ghost btn--on" : "btn btn--ghost"} aria-pressed={panel} aria-label={panel ? t("chat.filesClose") : t("chat.filesOpen")} onClick={() => setPanel((v) => !v)}>{t("chat.files")}{files.length ? ` (${files.length})` : ""}</button>
        </div>
      </header>
      {finding && (
        <div className="findbar" role="search">
          <input dir="auto" autoFocus aria-label={t("chat.findPlaceholder")} placeholder={t("chat.findPlaceholder")} value={query} onChange={(e) => { setQuery(e.target.value); setHit(0); }} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); setHit((h) => h + 1); } if (e.key === "Escape") { setFinding(false); setQuery(""); } }} />
          {needle && <span className="muted small" role="status">{t("chat.findCount", { n: matches.length })}</span>}
        </div>
      )}
      <div className="chat__body">
        <div className="messages" ref={log} role="log" aria-live="polite" aria-label="Conversation" tabIndex={0}>
          {messages.length === 0 && <Welcome account={account} onPick={(p) => void run(p)} disabled={Boolean(runId)} />}
          {messages.map((m) => (
            <article key={m.id} data-mid={m.id} className={`bubble bubble--${m.role}${needle && !matches.includes(m.id) ? " bubble--dim" : ""}${needle && matches.includes(m.id) ? " bubble--hit" : ""}`}>
              <span className="bubble__who">{m.role === "user" ? t("chat.you") : t("chat.assistant")}</span>
              {m.role === "user" ? <p dir="auto">{m.content}</p> : <Assistant m={m} t={t} onDecided={() => void onReload()} />}
            </article>
          ))}
          <div ref={bottom} />
        </div>
        {panel && <FilePanel files={files} uploading={uploading} onUpload={(list) => void upload(list)} onRemove={(id) => void removeFile(id)} onClose={() => setPanel(false)} />}
      </div>
      {files.length > 0 && !panel && (
        <div className="files" aria-label={t("files.title")}>
          {files.slice(0, 6).map((f) => <button key={f.id} type="button" className="chip chip--file" dir="auto" title={t("files.hint")} onClick={() => setPanel(true)}>{f.title}</button>)}
        </div>
      )}
      {error && <p className="alert" role="alert">{error}</p>}
      <form className="composer" onSubmit={send}>
        <input ref={picker} type="file" hidden multiple accept=".pdf,.docx,.txt,.md,.csv,.json,.tsv" aria-label={t("files.drop")} onChange={(e) => { const list = Array.from(e.target.files ?? []); e.target.value = ""; if (list.length) void upload(list); }} />
        <button type="button" className="btn btn--ghost" onClick={() => picker.current?.click()} disabled={uploading} title={t("files.hint")}>{uploading ? t("chat.uploading") : t("chat.attach")}</button>
        <textarea dir="auto" aria-label="Message" rows={1} value={draft} placeholder={t("chat.placeholder")} disabled={Boolean(runId)} onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(e as unknown as FormEvent); } }} />
        {runId ? <button type="button" className="btn" onClick={() => { cancelRun(runId).catch(() => setError(t("chat.stopFailed"))); }}>{t("chat.stop")}</button> : <button className="btn btn--primary" disabled={!draft.trim()}>{t("chat.send")}</button>}
      </form>
    </section>
  );
}
