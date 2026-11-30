const base = (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");

export type Account = {
  user_id: string;
  email: string;
  full_name: string;
  role: string;
  workspace: string;
  organization_id: string;
};
export type Conversation = { id: string; title: string; workspace: string; created_at: string; updated_at: string };
export type ToolResult = { tool: string; ok: boolean; data?: Record<string, unknown>; error?: string };
export type Citation = { title: string; document_id?: string; chunk_index?: number; excerpt?: string };
export type MessageMeta = { tool_results?: ToolResult[]; citations?: Citation[] };
export type Message = { id: string; role: "user" | "assistant"; content: string; created_at: string; meta?: MessageMeta | null };
export type ConversationDetail = Conversation & { messages: Message[] };
export type Run = { id: string; conversation_id: string; status: string; events_url: string };
export type KnowledgeDoc = { id: string; title: string; version: number; status: string; source_type: string; scope: string; updated_at: string | null; secrets_redacted?: number };
export type AdminUser = Account & { is_active: boolean };
export type ApprovalMode = "self_confirm" | "staff_approval";
export type Approval = {
  id: string; action_type: string; status: string; expires_at: string;
  mode?: ApprovalMode; summary?: string; amount?: number | string; currency?: string; reason?: string; requested_by?: string; requested_by_name?: string;
};
export type ApprovalDecision = { status: string; result?: Record<string, unknown> };
export type PolicyMode = "self_confirm" | "staff_approval" | "none";
export type PolicyRule = { action: string; role: string; currency: string; threshold: number; mode: PolicyMode };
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

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json", ...(init.headers as Record<string, string>) };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(`${base}${path}`, { ...init, headers });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.error?.message ?? body?.detail;
    throw new ApiError(typeof detail === "string" ? detail : `Request failed (${response.status})`, response.status);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
const json = (method: string, body?: unknown): RequestInit => ({ method, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });

export type Session = { access_token: string; user: Account };
export const register = (email: string, password: string, full_name: string) => request<Session>("/api/v1/auth/register", json("POST", { email, password, full_name }));
export const login = (email: string, password: string) => request<Session>("/api/v1/auth/login", json("POST", { email, password }));
export const getAccount = () => request<Account>("/api/v1/account");

export const listConversations = () => request<{ items: Conversation[] }>("/api/v1/conversations");
export const createConversation = (title = "New conversation") => request<Conversation>("/api/v1/conversations", json("POST", { title }));
export const getConversation = (id: string) => request<ConversationDetail>(`/api/v1/conversations/${id}`);
export const renameConversation = (id: string, title: string) => request<Conversation>(`/api/v1/conversations/${id}`, json("PATCH", { title }));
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
export const adminSetRole = (userId: string, role: string) => request<Account>(`/api/v1/admin/users/${userId}/role`, json("POST", { role }));
export const adminListKnowledge = () => request<{ items: KnowledgeDoc[] }>("/api/v1/admin/knowledge");
export const adminAddKnowledge = (scope: string, title: string, content: string) => request<KnowledgeDoc>("/api/v1/admin/knowledge", json("POST", { scope, title, content }));
export function adminUploadKnowledge(scope: string, file: File) {
  const form = new FormData();
  form.append("scope", scope);
  form.append("file", file);
  return request<KnowledgeDoc>("/api/v1/admin/knowledge/upload", { method: "POST", body: form });
}
export const adminDeleteKnowledge = (id: string) => request<void>(`/api/v1/admin/knowledge/${id}`, { method: "DELETE" });
export const listApprovals = () => request<{ items: Approval[] }>("/api/v1/approvals");
export const approveApproval = (id: string) => request<ApprovalDecision>(`/api/v1/approvals/${encodeURIComponent(id)}/approve`, { method: "POST" });
export const declineApproval = (id: string) => request<ApprovalDecision>(`/api/v1/approvals/${encodeURIComponent(id)}/decline`, { method: "POST" });
// GET may answer {rules}, {items} or a bare array; PUT sends {rules}.
export async function getPolicy(): Promise<PolicyRule[]> {
  const body = await request<PolicyRule[] | { rules?: PolicyRule[]; items?: PolicyRule[] }>("/api/v1/admin/policy");
  return Array.isArray(body) ? body : body.rules ?? body.items ?? [];
}
export const putPolicy = (rules: PolicyRule[]) => request<unknown>("/api/v1/admin/policy", json("PUT", { rules }));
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
