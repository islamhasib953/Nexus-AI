const base = (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");

export type Account = {
  user_id: string;
  email: string;
  full_name: string;
  role: string;
  workspace: string;
  organization_id: string;
};
export type Conversation = { id: string; title: string; workspace: string; created_at: string; updated_at: string; is_pinned?: boolean };
export type ToolResult = { tool: string; ok: boolean; data?: Record<string, unknown>; error?: string };
export type Citation = { title: string; document_id?: string; chunk_index?: number; excerpt?: string };
export type MessageMeta = { tool_results?: ToolResult[]; citations?: Citation[]; run_id?: string };
export type Message = { id: string; role: "user" | "assistant"; content: string; created_at: string; meta?: MessageMeta | null; run_id?: string | null };
export type ConversationDetail = Conversation & { messages: Message[] };
export type Run = { id: string; conversation_id: string; status: string; events_url: string };
export type KnowledgeDoc = { id: string; title: string; version: number; status: string; source_type: string; scope: string; updated_at: string | null; secrets_redacted?: number };
export type AdminUser = Account & { is_active: boolean };
export type ApprovalMode = "auto" | "confirm" | "staff_approval" | "confirm_staff" | "deny";
export const MODES: ApprovalMode[] = ["auto", "confirm", "staff_approval", "confirm_staff", "deny"];
export type Approval = {
  id: string; action_type: string; status: string; expires_at: string; requested_by?: string; mine?: boolean;
  // Policy approvals only:
  summary?: string; action?: string; mode?: ApprovalMode; amount?: number | string | null; currency?: string; threshold?: number;
  approver_roles?: string[]; can_act?: boolean; acts_as?: "requester" | "approver" | null;
};
export type ApprovalDecision = { status: string; result?: Record<string, unknown>; awaiting?: string; replay?: boolean };
// What a gated tool or REST route answers (tool_result data, or a 202 body).
export type ApprovalRequired = {
  status: "approval_required"; approval_id: string; action?: string; summary?: string; amount?: number | string | null; currency?: string;
  threshold?: number; mode?: ApprovalMode; expires_at?: string; message?: string;
};
export const isApprovalRequired = (v: unknown): v is ApprovalRequired =>
  typeof v === "object" && v !== null && (v as { status?: unknown }).status === "approval_required" && typeof (v as { approval_id?: unknown }).approval_id === "string";
export type PolicyRule = {
  id?: string; action: string; roles: string[]; currency: string; threshold: number; mode: ApprovalMode; approver_roles: string[];
  allow_self_approval: boolean; enabled: boolean; description: string; updated_by?: string | null; updated_at?: string | null;
  [extra: string]: unknown;
};
export type PolicySettings = { egp_per_usd?: number; [extra: string]: unknown };
export type PolicyDoc = { rules: PolicyRule[]; settings: PolicySettings; [extra: string]: unknown };
export type OperationsOverview = {
  generated_at: string;
  window_hours: number;
  organization_id: string;
  summary: { runs_total: number; runs_failed: number; run_error_rate: number; queue_depth: number; queue_oldest_seconds: number; run_duration_avg_ms: number; tool_calls_total: number; tool_failure_rate: number; cache_hit_rate: number; routing_latency_avg_ms: number; documents_indexed_chunks: number };
  cost: { estimated_usd: string; by_provider: Record<string, string>; by_model: Record<string, string>; by_agent: Record<string, string>; by_task: Record<string, string> };
  providers: { provider: string; available: boolean; consecutive_failures: number; unhealthy_until: string | null }[];
};

export const ROLES = ["customer", "sales", "finance", "support", "logistics", "admin"] as const;
export const AUDIENCES: { value: string; label: string }[] = [
  { value: "customer_kb", label: "Customers" },
  { value: "company_kb", label: "All employees" },
  { value: "dept:sales", label: "Sales department" },
  { value: "dept:finance", label: "Finance department" },
  { value: "dept:support", label: "Support department" },
  { value: "dept:logistics", label: "Logistics department" },
];

const storage = typeof localStorage === "undefined" ? null : localStorage;
let token = storage?.getItem("nexus_access_token") ?? "";
export const hasToken = () => Boolean(token);
export function setAccessToken(value: string) { token = value; storage?.setItem("nexus_access_token", value); }
export function clearAccessToken() { token = ""; storage?.removeItem("nexus_access_token"); }

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) { super(message); this.status = status; }
}

// FastAPI errors: detail is a string (our 4xx), an object {status, reason, ...} (approval 409s) or a list of validation items (422).
export function errorText(body: unknown, status: number): string {
  const b = body as { error?: { message?: unknown }; detail?: unknown } | null;
  const detail = b?.error?.message ?? b?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail)) {
    const parts = detail.map((d) => (typeof d === "string" ? d : typeof d?.msg === "string" ? `${Array.isArray(d.loc) ? `${d.loc.filter((x: unknown) => x !== "body").join(".")}: ` : ""}${d.msg}` : "")).filter(Boolean);
    if (parts.length) return parts.join("; ");
  }
  if (detail && typeof detail === "object") {
    const reason = (detail as { reason?: unknown }).reason;
    if (typeof reason === "string" && reason) return reason;
  }
  return `Request failed (${status})`;
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json", ...(init.headers as Record<string, string>) };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(`${base}${path}`, { ...init, headers });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(errorText(body, response.status), response.status);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
export const json = (method: string, body?: unknown): RequestInit => ({ method, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });

export type Session = { access_token: string; user: Account };
export const register = (email: string, password: string, full_name: string) => request<Session>("/api/v1/auth/register", json("POST", { email, password, full_name }));
export const login = (email: string, password: string) => request<Session>("/api/v1/auth/login", json("POST", { email, password }));
export const getAccount = () => request<Account>("/api/v1/account");

export const listConversations = () => request<{ items: Conversation[] }>("/api/v1/conversations");
export const createConversation = (title = "New conversation") => request<Conversation>("/api/v1/conversations", json("POST", { title }));
export const getConversation = (id: string) => request<ConversationDetail>(`/api/v1/conversations/${id}`);
export const renameConversation = (id: string, title: string) => request<Conversation>(`/api/v1/conversations/${id}`, json("PATCH", { title }));
export const pinConversation = (id: string, is_pinned: boolean) => request<Conversation>(`/api/v1/conversations/${id}`, json("PATCH", { is_pinned }));
export const deleteConversation = (id: string) => request<void>(`/api/v1/conversations/${id}`, { method: "DELETE" });
export const createRun = (id: string, content: string) => request<Run>(`/api/v1/conversations/${id}/runs`, json("POST", { content }));
export const cancelRun = (id: string) => request<Run>(`/api/v1/runs/${id}/cancel`, { method: "POST" });

export const listMyFiles = () => request<{ items: KnowledgeDoc[] }>("/api/v1/knowledge/documents");
export function uploadMyFile(file: File, conversationId?: string) {
  const form = new FormData();
  form.append("file", file);
  if (conversationId) form.append("conversation_id", conversationId);
  return request<KnowledgeDoc>("/api/v1/knowledge/upload", { method: "POST", body: form });
}
export const deleteMyFile = (id: string) => request<void>(`/api/v1/knowledge/documents/${id}`, { method: "DELETE" });

export const adminListUsers = () => request<{ items: AdminUser[] }>("/api/v1/admin/users");
export const adminSetRole = (userId: string, role: string) => request<Account | ApprovalRequired>(`/api/v1/admin/users/${userId}/role`, json("POST", { role }));
export const adminListKnowledge = () => request<{ items: KnowledgeDoc[] }>("/api/v1/admin/knowledge");
export const adminAddKnowledge = (scope: string, title: string, content: string) => request<KnowledgeDoc>("/api/v1/admin/knowledge", json("POST", { scope, title, content }));
export function adminUploadKnowledge(scope: string, file: File) {
  const form = new FormData();
  form.append("scope", scope);
  form.append("file", file);
  return request<KnowledgeDoc>("/api/v1/admin/knowledge/upload", { method: "POST", body: form });
}
export const adminDeleteKnowledge = (id: string) => request<void | ApprovalRequired>(`/api/v1/admin/knowledge/${id}`, { method: "DELETE" });
export const listApprovals = () => request<{ items: Approval[] }>("/api/v1/approvals");
export const approveApproval = (id: string) => request<ApprovalDecision>(`/api/v1/approvals/${encodeURIComponent(id)}/approve`, { method: "POST" });
export const declineApproval = (id: string) => request<ApprovalDecision>(`/api/v1/approvals/${encodeURIComponent(id)}/decline`, { method: "POST" });
// GET returns {rules, settings, actions, modes}; PUT takes {rules, settings} and answers 202 approval_required (the edit is itself gated) or the saved policy.
export async function getPolicy(): Promise<PolicyDoc> {
  const body = await request<PolicyRule[] | Partial<PolicyDoc>>("/api/v1/admin/policy");
  if (Array.isArray(body)) return { rules: body, settings: {} };
  return { ...body, rules: body.rules ?? [], settings: body.settings ?? {} };
}
export const putPolicy = (rules: PolicyRule[], settings: PolicySettings) => request<PolicyDoc | ApprovalRequired>("/api/v1/admin/policy", json("PUT", { rules, settings }));
export const getOperationsOverview = () => request<OperationsOverview>("/api/v1/operations/overview");

export async function streamRun(run: Run, onEvent: (type: string, data: Record<string, unknown>) => void) {
  const response = await fetch(`${base}${run.events_url}`, { headers: { Accept: "text/event-stream", Authorization: `Bearer ${token}` } });
  if (!response.ok || !response.body) throw new Error("Unable to open the response stream.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const records = buffer.split("\n\n");
    buffer = records.pop() ?? "";
    for (const record of records) {
      const type = record.match(/^event: (.+)$/m)?.[1] ?? "message";
      const raw = record.match(/^data: (.+)$/m)?.[1];
      if (raw) onEvent(type, JSON.parse(raw) as Record<string, unknown>);
    }
  }
}

// Agent collaboration trace (read-only). Same objects stream live as SSE event_type "handoff".
export type TraceRole = "analyst" | "retriever" | "tool_user" | "responder" | "reviewer";
export type TraceActor = TraceRole | "guard" | "user";
export type HandoffKind = "plan" | "tool_request" | "tool_result" | "evidence_request" | "evidence" | "draft" | "revision_request" | "approval" | "final";
export type Handoff = {
  sequence: number; round: number; from_role: string; to_role: string; kind: string; summary: string;
  payload?: Record<string, unknown> | null; model?: string | null; created_at?: string | null;
};
export type RunTrace = {
  run_id: string; status: string; engine?: string;
  roles: { role: string; model: string | null }[];
  handoffs: Handoff[];
  summary?: { handoff_count: number; rounds: number; approved: boolean; sent_back: number; approval_required: boolean };
};
export const getRunTrace = (runId: string) => request<RunTrace>(`/api/v1/runs/${encodeURIComponent(runId)}/trace`);
// Admin features: agent/model settings and approval notifications.
export type AgentSetting = { agent_role: string; label: string; model_id: string; enabled: boolean; temperature: number | null; max_tokens: number | null };
export type ModelOption = { id: string; provider: string; test_only: boolean };
export type AgentSettingsDoc = { agents: AgentSetting[]; models: ModelOption[]; notifications: { email_enabled: boolean; stub: boolean } };
export type AgentSettingsBody = { agents: { agent_role: string; model_id: string; enabled: boolean; temperature: number | null; max_tokens: number | null }[]; notifications: { email_enabled: boolean } };
export const getAgentSettings = () => request<AgentSettingsDoc>("/api/v1/admin/agent-settings");
export const putAgentSettings = (body: AgentSettingsBody) => request<AgentSettingsDoc | ApprovalRequired>("/api/v1/admin/agent-settings", json("PUT", body));

export type AppNotification = { key: string; kind: "approval_needed" | "approval_waiting" | "approval_update"; approval_id: string; status: string; action: string; summary: string; amount: number | null; currency: string | null; expires_at: string; read: boolean };
export type NotificationsDoc = { unread: number; action_needed: number; items: AppNotification[] };
export const getNotifications = () => request<NotificationsDoc>("/api/v1/notifications");
export const markNotificationsRead = (body: { keys?: string[]; all?: boolean }) => request<{ marked: number }>("/api/v1/notifications/read", json("POST", body));

export type MemoryItem = { id: string; text: string; kind: string; source_type: string; source_ref: string | null; updated_at: string | null };
export const listMemoryItems = () => request<{ items: MemoryItem[] }>("/api/v1/memory/items");
export const deleteMemoryItem = (id: string) => request<void>(`/api/v1/memory/items/${id}`, { method: "DELETE" });
export const clearMemoryItems = () => request<void>("/api/v1/memory/items", { method: "DELETE" });
