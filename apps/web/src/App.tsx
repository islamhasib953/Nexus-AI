import { FormEvent, useEffect, useRef, useState } from "react";
import {
  addManagedTeamMember,
  AdminAnalytics,
  approveApproval,
  cancelApproval,
  cancelRun,
  clearAccessToken,
  Conversation,
  ConversationDetail,
  createConversation,
  createManagedTeam,
  createRun,
  deleteConversation,
  getAdminAnalytics,
  getConversation,
  getMe,
  getOperationsOverview,
  listApprovals,
  listConversations,
  listManagedDocuments,
  listManagedTeams,
  listManagedUsers,
  login,
  ManagedDocument,
  ManagedTeam,
  ManagedUser,
  OperationsOverview,
  Principal,
  setAccessToken,
  streamRun,
  updateConversation,
  updateManagedDocumentAccess,
  updateManagedUser,
  uploadManagedDocument,
  uploadUserDocument,
} from "./api/client";
import "./styles.css";

// ─── Simple markdown renderer ────────────────────────────────────────────────
function renderMarkdown(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\*(.+?)\*/g, "<em>$1</em>")
    .replace(/`(.+?)`/g, "<code>$1</code>")
    .replace(/^### (.+)$/gm, "<h3>$1</h3>")
    .replace(/^## (.+)$/gm, "<h2>$1</h2>")
    .replace(/^# (.+)$/gm, "<h1>$1</h1>")
    .replace(/^[-*] (.+)$/gm, "<li>$1</li>")
    .replace(/(<li>.*<\/li>)/gs, "<ul>$1</ul>")
    .replace(/\n\n/g, "</p><p>")
    .replace(/^(.+)$/gm, (line) =>
      line.startsWith("<") ? line : line
    );
}

export default function App() {
  const [principal, setPrincipal] = useState<Principal | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [active, setActive] = useState<ConversationDetail | null>(null);
  const [draft, setDraft] = useState("");
  const [status, setStatus] = useState("Ready");
  const [error, setError] = useState("");
  const [runId, setRunId] = useState("");
  const [approvals, setApprovals] = useState<{ id: string; action_type: string; status: string; expires_at: string }[]>([]);
  const [operations, setOperations] = useState<OperationsOverview | null>(null);
  const [managedUsers, setManagedUsers] = useState<ManagedUser[]>([]);
  const [managedDocuments, setManagedDocuments] = useState<ManagedDocument[]>([]);
  const [managedTeams, setManagedTeams] = useState<ManagedTeam[]>([]);
  const [adminAnalytics, setAdminAnalytics] = useState<AdminAnalytics | null>(null);
  const [showOperations, setShowOperations] = useState(false);
  const [showAdmin, setShowAdmin] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [hoveredConv, setHoveredConv] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  useEffect(() => {
    scrollToBottom();
  }, [active?.messages]);

  // Auto-resize textarea
  useEffect(() => {
    const ta = textareaRef.current;
    if (!ta) return;
    ta.style.height = "auto";
    ta.style.height = Math.min(ta.scrollHeight, 200) + "px";
  }, [draft]);

  const refresh = async () => {
    try {
      const [me, convs] = await Promise.all([getMe(), listConversations()]);
      setPrincipal(me);
      setConversations(convs.items);
      if (me.workspace === "internal") {
        const [approvalResult, operationsResult] = await Promise.all([listApprovals(), getOperationsOverview()]);
        setApprovals(approvalResult.items);
        setOperations(operationsResult);
      }
      if (me.role === "admin") {
        const [users, docs, teams, analytics] = await Promise.all([
          listManagedUsers(),
          listManagedDocuments(),
          listManagedTeams(),
          getAdminAnalytics().catch(() => null),
        ]);
        setManagedUsers(users.items);
        setManagedDocuments(docs.items);
        setManagedTeams(teams.items);
        if (analytics) setAdminAnalytics(analytics);
      }
    } catch {
      // not logged in
    }
  };

  const handlePin = async (id: string, currentPin?: boolean) => {
    try {
      const updated = await updateConversation(id, { is_pinned: !currentPin });
      setConversations((prev) =>
        prev
          .map((c) => (c.id === id ? { ...c, is_pinned: updated.is_pinned } : c))
          .sort((a, b) => (b.is_pinned ? 1 : 0) - (a.is_pinned ? 1 : 0))
      );
    } catch {
      setError("Failed to update pin status.");
    }
  };

  const handleRename = async (id: string, oldTitle: string) => {
    const newTitle = window.prompt("Rename conversation:", oldTitle);
    if (!newTitle || newTitle.trim() === oldTitle) return;
    try {
      const updated = await updateConversation(id, { title: newTitle.trim() });
      setConversations((prev) => prev.map((c) => (c.id === id ? { ...c, title: updated.title } : c)));
      if (active?.id === id) setActive((prev) => (prev ? { ...prev, title: updated.title } : prev));
    } catch {
      setError("Failed to rename conversation.");
    }
  };

  const handleDelete = async (id: string) => {
    if (!window.confirm("Delete this conversation?")) return;
    try {
      await deleteConversation(id);
      setConversations((prev) => prev.filter((c) => c.id !== id));
      if (active?.id === id) setActive(null);
    } catch {
      setError("Failed to delete conversation.");
    }
  };

  const signIn = async (profile: "admin" | "internal" | "customer" | "other") => {
    try {
      const session = await login(profile as "internal" | "customer" | "other");
      setAccessToken(session.access_token);
      await refresh();
    } catch {
      setError("Unable to start the session.");
    }
  };

  const selectConversation = async (id: string) => {
    try {
      setShowOperations(false);
      setShowAdmin(false);
      const detail = await getConversation(id);
      setActive(detail);
    } catch {
      setError("Conversation is unavailable.");
    }
  };

  const handleNewChat = async () => {
    setActive(null);
    setShowAdmin(false);
    setShowOperations(false);
  };

  const handleFileUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;
    setIsUploading(true);
    try {
      await uploadUserDocument(file, active?.id);
      setStatus(`✓ Uploaded: ${file.name}`);
      setTimeout(() => setStatus("Ready"), 3000);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed.");
    } finally {
      setIsUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const submit = async (event: FormEvent | { preventDefault: () => void }, overrideDraft?: string) => {
    event.preventDefault();
    const content = overrideDraft ?? draft;
    if (!content.trim() || Boolean(runId)) return;

    let targetConvId = active?.id;
    if (!targetConvId) {
      const conv = await createConversation(content.slice(0, 40) || "New chat");
      setConversations((prev) => [conv, ...prev]);
      targetConvId = conv.id;
      setActive({ ...conv, messages: [] });
    }

    setDraft("");
    setStatus("Thinking...");

    const optimistic: ConversationDetail = {
      ...(active || { id: targetConvId, title: "New chat", workspace: principal?.workspace || "internal", created_at: "", updated_at: "" }),
      messages: [
        ...(active?.messages || []),
        { id: "pending-" + Date.now(), role: "user", content, created_at: new Date().toISOString() },
        { id: "stream-" + Date.now(), role: "assistant", content: "", created_at: new Date().toISOString() },
      ],
    };
    setActive(optimistic);

    try {
      const run = await createRun(targetConvId, content);
      setRunId(run.id);

      await streamRun(run, (type, data) => {
        if (type === "message_delta") {
          setActive((current) =>
            current
              ? {
                  ...current,
                  messages: current.messages.map((m, idx) =>
                    idx === current.messages.length - 1 ? { ...m, content: m.content + String(data.delta ?? "") } : m
                  ),
                }
              : current
          );
        }
        if (type === "run_completed" || type === "run_cancelled") {
          setStatus("Ready");
        }
      });
      await selectConversation(targetConvId);
      await refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Run failed.");
    } finally {
      setRunId("");
      setStatus("Ready");
    }
  };

  // ─── LOGIN VIEW ─────────────────────────────────────────────────────────────
  if (!principal) {
    return (
      <main className="login">
        <div className="login-card">
          <div className="login-logo">
            <svg width="28" height="28" viewBox="0 0 28 28" fill="none">
              <circle cx="14" cy="14" r="14" fill="#10a37f"/>
              <path d="M8 14l4 4 8-8" stroke="white" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"/>
            </svg>
          </div>
          <h2>Welcome to Nexus-AI</h2>
          <p>Enterprise Multi-Agent Intelligence Platform</p>
          <div className="login-actions">
            <button className="primary" onClick={() => signIn("admin")}>
              Sign in as Admin
            </button>
            <button className="login-btn-secondary" onClick={() => signIn("internal")}>
              Sign in as Internal Member
            </button>
            <button className="login-btn-secondary" onClick={() => signIn("customer")}>
              Sign in as Customer
            </button>
          </div>
          {error && <p className="login-error">{error}</p>}
        </div>
      </main>
    );
  }

  const roleClass = principal.role === "admin" ? "admin" : principal.workspace === "internal" ? "internal" : "customer";
  const userInitial = principal.user_id.charAt(0).toUpperCase();
  const pendingApprovals = approvals.filter((a) => a.status === "pending");

  const pinnedConvs = conversations.filter((c) => c.is_pinned);
  const recentConvs = conversations.filter((c) => !c.is_pinned);

  const ConvItem = ({ item }: { item: Conversation }) => (
    <div
      className={`conv-row ${active?.id === item.id ? "active" : ""}`}
      onMouseEnter={() => setHoveredConv(item.id)}
      onMouseLeave={() => setHoveredConv(null)}
    >
      <button
        className="conv-btn"
        onClick={() => selectConversation(item.id)}
        title={item.title}
      >
        <svg className="conv-icon" width="16" height="16" viewBox="0 0 16 16" fill="currentColor">
          <path d="M14 1H2a1 1 0 00-1 1v9a1 1 0 001 1h2v2.5l3-2.5H14a1 1 0 001-1V2a1 1 0 00-1-1z"/>
        </svg>
        <span className="conv-title">{item.title || "Untitled"}</span>
      </button>
      {(hoveredConv === item.id || active?.id === item.id) && (
        <div className="conv-actions">
          <button
            className="conv-action-btn"
            title={item.is_pinned ? "Unpin" : "Pin"}
            onClick={(e) => { e.stopPropagation(); handlePin(item.id, item.is_pinned); }}
          >
            <svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor">
              <path d="M9.5 1.5L14.5 6.5L11 8L8 11H6L5 14L2 11V9L5 6L6.5 3L9.5 1.5Z"/>
            </svg>
          </button>
          <button
            className="conv-action-btn"
            title="Rename"
            onClick={(e) => { e.stopPropagation(); handleRename(item.id, item.title); }}
          >
            <svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor">
              <path d="M11.5 2.5l2 2-8 8H3.5v-2l8-8z"/>
            </svg>
          </button>
          <button
            className="conv-action-btn danger"
            title="Delete"
            onClick={(e) => { e.stopPropagation(); handleDelete(item.id); }}
          >
            <svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor">
              <path d="M6 2h4v1h3v1H3V3h3V2zm-2 3h8l-1 9H5L4 5zm3 1v7h1V6H7zm2 0v7h1V6H9z"/>
            </svg>
          </button>
        </div>
      )}
    </div>
  );

  return (
    <main className="workspace">
      {/* SIDEBAR */}
      <aside className={`sidebar ${sidebarOpen ? "open" : "collapsed"}`}>
        <div className="sidebar-top">
          <button className="icon-btn" title="Toggle sidebar" onClick={() => setSidebarOpen(!sidebarOpen)}>
            <svg width="18" height="18" viewBox="0 0 18 18" fill="currentColor">
              <rect x="2" y="4" width="14" height="1.5" rx="1"/>
              <rect x="2" y="8.25" width="14" height="1.5" rx="1"/>
              <rect x="2" y="12.5" width="14" height="1.5" rx="1"/>
            </svg>
          </button>
          {sidebarOpen && (
            <button className="new-chat-btn" onClick={handleNewChat} title="New chat">
              <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor">
                <path d="M8 1a7 7 0 100 14A7 7 0 008 1zm1 7h2v1H9v2H8v-2H6V8h2V6h1v2z"/>
              </svg>
            </button>
          )}
        </div>

        {sidebarOpen && (
          <>
            <nav className="conversations-list">
              {pinnedConvs.length > 0 && (
                <>
                  <div className="section-label">Pinned</div>
                  {pinnedConvs.map((item) => <ConvItem key={item.id} item={item} />)}
                  <div className="section-divider" />
                </>
              )}

              {recentConvs.length > 0 && (
                <>
                  {pinnedConvs.length > 0 && <div className="section-label">Recent</div>}
                  {recentConvs.map((item) => <ConvItem key={item.id} item={item} />)}
                </>
              )}

              {conversations.length === 0 && (
                <div className="sidebar-empty">No conversations yet</div>
              )}
            </nav>

            <div className="sidebar-footer">
              {principal.role === "admin" && (
                <button
                  className={`sidebar-footer-btn ${showAdmin ? "active" : ""}`}
                  onClick={() => { setShowAdmin(!showAdmin); setShowOperations(false); }}
                >
                  <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor">
                    <path d="M8 1a7 7 0 100 14A7 7 0 008 1zM7 5h2v4H7V5zm0 5h2v2H7v-2z"/>
                  </svg>
                  Admin Dashboard
                  {managedDocuments.length > 0 && (
                    <span className="badge">{managedDocuments.length}</span>
                  )}
                </button>
              )}

              {principal.workspace === "internal" && (
                <button
                  className={`sidebar-footer-btn ${showOperations ? "active" : ""}`}
                  onClick={() => { setShowOperations(!showOperations); setShowAdmin(false); }}
                >
                  <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor">
                    <path d="M2 10h12v1H2zM4 7h8v1H4zM6 4h4v1H6z"/>
                  </svg>
                  System Health
                </button>
              )}

              {pendingApprovals.length > 0 && (
                <div className="approvals-section">
                  <div className="section-label" style={{ padding: "4px 0 6px" }}>
                    Pending Approvals ({pendingApprovals.length})
                  </div>
                  {pendingApprovals.map((a) => (
                    <div key={a.id} className="approval-row">
                      <span className="approval-type">{a.action_type}</span>
                      <button
                        className="approval-btn"
                        onClick={async () => {
                          await approveApproval(a.id);
                          setApprovals((await listApprovals()).items);
                        }}
                      >
                        Approve
                      </button>
                    </div>
                  ))}
                </div>
              )}

              <button
                className="sidebar-footer-btn user-btn"
                onClick={() => {
                  clearAccessToken();
                  setPrincipal(null);
                  setActive(null);
                  setOperations(null);
                }}
              >
                <div className={`user-avatar ${roleClass}`}>{userInitial}</div>
                <div className="user-info">
                  <span className="user-id">{principal.user_id}</span>
                  <span className={`role-badge ${roleClass}`}>{principal.role.replace("_", " ")}</span>
                </div>
                <svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor" style={{ marginLeft: "auto", opacity: 0.5 }}>
                  <path d="M10 8L6 4v8l4-4z"/>
                </svg>
              </button>
            </div>
          </>
        )}
      </aside>

      {/* MAIN CONTENT */}
      <section className="chat-container">
        {showAdmin ? (
          <div className="overlay-panel">
            <div className="overlay-header">
              <h1>Admin & Knowledge Management</h1>
              <button className="secondary" onClick={() => setShowAdmin(false)}>✕ Close</button>
            </div>
            <AdminDashboard
              analytics={adminAnalytics}
              users={managedUsers}
              documents={managedDocuments}
              teams={managedTeams}
              onUpdate={async (id, role) => {
                await updateManagedUser(id, { role });
                setManagedUsers((await listManagedUsers()).items);
              }}
              onUploaded={async () => setManagedDocuments((await listManagedDocuments()).items)}
            />
          </div>
        ) : showOperations && operations ? (
          <div className="overlay-panel">
            <div className="overlay-header">
              <h1>System Health & Observability</h1>
              <button className="secondary" onClick={() => setShowOperations(false)}>✕ Close</button>
            </div>
            <OperationsDashboard overview={operations} />
          </div>
        ) : (
          <>
            {/* CHAT HEADER */}
            {active && (
              <header className="chat-header">
                <div className="chat-title">{active.title}</div>
                <div className="chat-status">
                  {status !== "Ready" ? (
                    <span className="status-thinking">
                      <span className="dot-pulse" />
                      {status}
                    </span>
                  ) : null}
                </div>
              </header>
            )}

            {/* MESSAGES */}
            <div className="chat-messages">
              {!active ? (
                <div className="empty-state">
                  <div className="empty-logo">
                    <svg width="40" height="40" viewBox="0 0 40 40" fill="none">
                      <circle cx="20" cy="20" r="20" fill="#10a37f"/>
                      <path d="M12 20l6 6L28 12" stroke="white" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round"/>
                    </svg>
                  </div>
                  <h2>How can I help you today?</h2>
                  <div className="suggestions-grid">
                    {[
                      { icon: "📋", text: "What's the company policy on remote work?" },
                      { icon: "📊", text: "Show me the latest team performance metrics" },
                      { icon: "🔍", text: "Find information about our product features" },
                      { icon: "💡", text: "Help me draft a professional email" },
                    ].map((s) => (
                      <button
                        key={s.text}
                        className="suggestion-card"
                        onClick={(e) => {
                          setDraft(s.text);
                          setTimeout(() => submit({ preventDefault: () => {} }, s.text), 50);
                        }}
                      >
                        <span className="suggestion-icon">{s.icon}</span>
                        <span>{s.text}</span>
                      </button>
                    ))}
                  </div>
                </div>
              ) : active.messages.length === 0 ? (
                <div className="empty-state">
                  <h3>Start a conversation</h3>
                  <p>Type a message below to begin</p>
                </div>
              ) : (
                active.messages.map((m) => (
                  <div key={m.id} className={`message-row ${m.role}`}>
                    <div className="message-content">
                      {m.role === "assistant" && (
                        <div className="avatar bot">
                          <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
                            <circle cx="8" cy="8" r="8" fill="#10a37f"/>
                            <path d="M4 8l3 3 5-6" stroke="white" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
                          </svg>
                        </div>
                      )}
                      <div className="bubble-wrapper">
                        {m.role === "user" ? (
                          <div className="bubble user-bubble">{m.content}</div>
                        ) : m.content ? (
                          <div
                            className="bubble bot-bubble"
                            dangerouslySetInnerHTML={{ __html: renderMarkdown(m.content) }}
                          />
                        ) : (
                          <div className="bubble bot-bubble">
                            <div className="typing-indicator">
                              <span /><span /><span />
                            </div>
                          </div>
                        )}
                      </div>
                      {m.role === "user" && (
                        <div className={`avatar user ${roleClass}`}>{userInitial}</div>
                      )}
                    </div>
                  </div>
                ))
              )}
              <div ref={messagesEndRef} />
            </div>

            {/* INPUT AREA */}
            <div className="chat-input-wrapper">
              {error && (
                <div className="error-banner">
                  {error}
                  <button onClick={() => setError("")}>✕</button>
                </div>
              )}
              <div className="chat-form-container">
                <form className="chat-form" onSubmit={submit}>
                  <input
                    type="file"
                    ref={fileInputRef}
                    style={{ display: "none" }}
                    accept=".txt,.md,.pdf,.docx"
                    onChange={handleFileUpload}
                  />
                  <button
                    type="button"
                    className="file-upload-btn"
                    title="Attach file to RAG"
                    onClick={() => fileInputRef.current?.click()}
                    disabled={isUploading}
                  >
                    {isUploading ? (
                      <svg className="spin" width="16" height="16" viewBox="0 0 16 16" fill="currentColor">
                        <path d="M8 1a7 7 0 100 14A7 7 0 008 1zm0 2a5 5 0 010 10A5 5 0 018 3z" opacity="0.3"/>
                        <path d="M15 8a7 7 0 01-7 7V13a5 5 0 005-5h2z"/>
                      </svg>
                    ) : (
                      <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor">
                        <path d="M8 1a5 5 0 014 8l-1.5-1.5A3 3 0 008 4a3 3 0 00-3 3v4.5l-1.5-1.5A5 5 0 018 1zM3.5 8.5L2 10a6 6 0 1012 0l-1.5-1.5A4.5 4.5 0 013.5 8.5z"/>
                        <path d="M8 7v7M5 11l3 3 3-3"/>
                      </svg>
                    )}
                  </button>

                  <textarea
                    ref={textareaRef}
                    className="chat-textarea"
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        submit(e);
                      }
                    }}
                    placeholder="Message Nexus-AI..."
                    rows={1}
                  />

                  {runId ? (
                    <button
                      type="button"
                      className="stop-btn"
                      onClick={() => cancelRun(runId)}
                      title="Stop generating"
                    >
                      <svg width="14" height="14" viewBox="0 0 14 14" fill="currentColor">
                        <rect x="3" y="3" width="8" height="8" rx="1"/>
                      </svg>
                    </button>
                  ) : (
                    <button
                      type="submit"
                      className="send-btn"
                      disabled={!draft.trim()}
                      title="Send message"
                    >
                      <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor">
                        <path d="M8 1l7 7-7 7M1 8h14" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" fill="none"/>
                      </svg>
                    </button>
                  )}
                </form>
                <div className="input-footer">
                  Nexus-AI · {principal.role.replace("_", " ")} workspace · Press Shift+Enter for new line
                </div>
              </div>
            </div>
          </>
        )}
      </section>
    </main>
  );
}

// ─── Admin Dashboard ─────────────────────────────────────────────────────────
function AdminDashboard({
  analytics,
  users,
  documents,
  teams,
  onUpdate,
  onUploaded,
}: {
  analytics?: AdminAnalytics | null;
  users: ManagedUser[];
  documents: ManagedDocument[];
  teams: ManagedTeam[];
  onUpdate: (id: string, role: string) => Promise<void>;
  onUploaded: () => Promise<void>;
}) {
  const [folder, setFolder] = useState("company");
  const [external, setExternal] = useState(false);

  return (
    <div className="admin-layout">
      {analytics && (
        <div className="admin-section">
          <h3>System Analytics</h3>
          <div className="analytics-grid">
            <div className="analytics-card">
              <span className="card-title">Token Usage</span>
              <span className="card-value">{analytics.token_usage.total_tokens.toLocaleString()}</span>
              <span className="card-sub">In: {analytics.token_usage.total_input_tokens.toLocaleString()} | Out: {analytics.token_usage.total_output_tokens.toLocaleString()}</span>
            </div>
            <div className="analytics-card">
              <span className="card-title">Total Users</span>
              <span className="card-value">{analytics.total_users}</span>
              <span className="card-sub">
                {Object.entries(analytics.users_by_role).map(([role, count]) => `${role.replace("_", " ")}: ${count}`).join(" · ")}
              </span>
            </div>
            <div className="analytics-card">
              <span className="card-title">Documents</span>
              <span className="card-value">{analytics.total_documents}</span>
              <span className="card-sub">Indexed knowledge base files</span>
            </div>
            <div className="analytics-card">
              <span className="card-title">Conversations</span>
              <span className="card-value">{analytics.total_conversations}</span>
              <span className="card-sub">Active across all users</span>
            </div>
          </div>
        </div>
      )}

      <div className="admin-section">
        <h3>Users & Roles</h3>
        <div className="admin-table">
          {users.map((u) => (
            <div className="admin-row" key={u.id}>
              <div className="admin-user-info">
                <strong>{u.display_name}</strong>
                <small>{u.email}</small>
              </div>
              <select value={u.role} onChange={(e) => void onUpdate(u.id, e.target.value)}>
                <option value="external_customer">External Customer</option>
                <option value="internal_member">Internal Member</option>
                <option value="knowledge_manager">Knowledge Manager</option>
                <option value="admin">Administrator</option>
              </select>
            </div>
          ))}
        </div>
      </div>

      <div className="admin-section">
        <h3>Upload Company Document</h3>
        <div className="upload-row">
          <label>
            Folder:
            <input value={folder} onChange={(e) => setFolder(e.target.value)} style={{ marginLeft: 8 }} />
          </label>
          <label className="checkbox-label">
            <input type="checkbox" checked={external} onChange={(e) => setExternal(e.target.checked)} />
            Visible to External Customers
          </label>
          <input
            type="file"
            accept=".txt,.md,.markdown,.pdf,.docx"
            onChange={async (e) => {
              const file = e.target.files?.[0];
              if (file) {
                await uploadManagedDocument(file, folder, external, []);
                await onUploaded();
              }
            }}
          />
        </div>
      </div>

      <div className="admin-section">
        <h3>Managed Documents ({documents.length})</h3>
        <div className="admin-table">
          {documents.map((d) => (
            <div className="admin-row" key={d.id}>
              <div>
                <strong>{d.title}</strong>
                <small>Scope: {d.scope} · Status: {d.status} · External: {d.external_access ? "Yes" : "No"}</small>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

// ─── Operations Dashboard ─────────────────────────────────────────────────────
function OperationsDashboard({ overview }: { overview: OperationsOverview }) {
  const s = overview.summary;
  return (
    <div>
      <div className="analytics-grid">
        <div className="analytics-card">
          <span className="card-title">Total Runs</span>
          <span className="card-value">{s.runs_total}</span>
          <span className="card-sub">{(s.run_error_rate * 100).toFixed(1)}% error rate</span>
        </div>
        <div className="analytics-card">
          <span className="card-title">Cache Hit Rate</span>
          <span className="card-value">{(s.cache_hit_rate * 100).toFixed(1)}%</span>
          <span className="card-sub">{s.routing_latency_avg_ms}ms avg routing</span>
        </div>
        <div className="analytics-card">
          <span className="card-title">Estimated Cost</span>
          <span className="card-value">${overview.cost.estimated_usd}</span>
          <span className="card-sub">{s.tool_calls_total} tool calls</span>
        </div>
      </div>

      <h3>Provider Status</h3>
      <div className="admin-table">
        {overview.providers.map((p) => (
          <div key={p.provider} className="admin-row">
            <strong>{p.provider}</strong>
            <span style={{ color: p.available ? "#10a37f" : "#ef4444" }}>
              {p.available ? "● Healthy" : "● Offline"}
            </span>
            <small>{p.consecutive_failures} failures</small>
          </div>
        ))}
      </div>
    </div>
  );
}
