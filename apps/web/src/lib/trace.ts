import type { Handoff, RunTrace } from "../api/client";
import type { Lang } from "./i18n";

export const ROLES = ["analyst", "retriever", "tool_user", "responder", "reviewer"] as const;
export const ACTORS = [...ROLES, "guard", "user"] as const;

export const ROLE_NAME: Record<Lang, Record<string, string>> = {
  en: { analyst: "Analyst", retriever: "Retriever", tool_user: "Tool user", responder: "Responder", reviewer: "Reviewer", guard: "Guard", user: "You" },
  ar: { analyst: "المحلل", retriever: "المسترجع", tool_user: "منفذ الأدوات", responder: "المجيب", reviewer: "المراجع", guard: "الحارس", user: "أنت" },
};

const KIND_EN: Record<string, string> = {
  plan: "Plan", tool_request: "Tool request", tool_result: "Tool result", evidence_request: "Evidence request", evidence: "Evidence",
  draft: "Draft", revision_request: "Sent back", approval: "Approved", final: "Final answer",
};
const KIND_AR: Record<string, string> = {
  plan: "خطة", tool_request: "طلب أداة", tool_result: "نتيجة أداة", evidence_request: "طلب مصادر", evidence: "مصادر",
  draft: "مسودة", revision_request: "إعادة للتعديل", approval: "اعتماد", final: "الإجابة النهائية",
};
export const kindName = (kind: string, lang: Lang) => (lang === "ar" ? KIND_AR : KIND_EN)[kind] ?? kind.replace(/_/g, " ");
export const roleName = (role: string, lang: Lang) => ROLE_NAME[lang][role] ?? role.replace(/_/g, " ");

const str = (v: unknown) => (typeof v === "string" && v.trim() ? v.trim() : "");

export const isApprovalRequired = (h: Handoff) => h.kind === "tool_result" && h.payload?.policy === "approval_required";
export const approvalIdOf = (h: Handoff) => str(h.payload?.approval_id);

// Arabic summaries are built from kind, roles and payload hints; the API text is short English and is shown as is in English.
export function localSummary(h: Handoff, lang: Lang): string {
  if (lang === "en") return str(h.summary) || kindName(h.kind, "en");
  const from = roleName(h.from_role, "ar"), to = roleName(h.to_role, "ar");
  const tool = str(h.payload?.tool) || str(h.payload?.tool_name);
  if (isApprovalRequired(h)) return tool ? `${tool}: تحتاج موافقة قبل التنفيذ` : "الإجراء يحتاج موافقة قبل التنفيذ";
  switch (h.kind) {
    case "plan": return `${from} وضع خطة وسلّمها إلى ${to}`;
    case "tool_request": return tool ? `${from} طلب الأداة ${tool} من ${to}` : `${from} طلب تنفيذ أداة من ${to}`;
    case "tool_result": return tool ? `${from} أعاد نتيجة ${tool} إلى ${to}` : `${from} أعاد نتيجة الأداة إلى ${to}`;
    case "evidence_request": return `${from} طلب مصادر من ${to}`;
    case "evidence": return `${from} سلّم المصادر إلى ${to}`;
    case "draft": return `${from} أرسل مسودة الإجابة إلى ${to}`;
    case "revision_request": return `${from} أعاد المسودة إلى ${to} للتعديل`;
    case "approval": return `${from} اعتمد الإجابة وسلّمها إلى ${to}`;
    case "final": return `${from} سلّم الإجابة النهائية إلى ${to}`;
    default: return `${from} ← ${to}`;
  }
}

export const mergeHandoff = (list: Handoff[], h: Handoff): Handoff[] => {
  const i = list.findIndex((x) => x.sequence === h.sequence);
  const next = i >= 0 ? list.map((x, j) => (j === i ? h : x)) : [...list, h];
  return next.sort((a, b) => a.sequence - b.sequence);
};

export const isHandoff = (d: Record<string, unknown>): d is Handoff & Record<string, unknown> =>
  typeof d.sequence === "number" && typeof d.kind === "string" && typeof d.from_role === "string" && typeof d.to_role === "string";

// The API summary when present, otherwise derived from the handoffs (live runs).
export type Digest = { count: number; rounds: number; approved: boolean; sentBack: number; approvalRequired: boolean };
export function digest(handoffs: Handoff[], api?: RunTrace["summary"]): Digest {
  if (api) return { count: api.handoff_count, rounds: api.rounds, approved: api.approved, sentBack: api.sent_back, approvalRequired: api.approval_required };
  return {
    count: handoffs.length,
    rounds: handoffs.reduce((m, h) => Math.max(m, h.round || 0), 0),
    approved: handoffs.some((h) => h.kind === "approval" || h.kind === "final"),
    sentBack: handoffs.filter((h) => h.kind === "revision_request").length,
    approvalRequired: handoffs.some(isApprovalRequired),
  };
}

export const modelsFrom = (roles: RunTrace["roles"] | undefined, handoffs: Handoff[]): Record<string, string | null> => {
  const out: Record<string, string | null> = {};
  for (const h of handoffs) if (h.model && !out[h.from_role]) out[h.from_role] = h.model;
  for (const r of roles ?? []) if (r.model) out[r.role] = r.model;
  return out;
};

// Seconds since the previous handoff, "" when timestamps are missing.
export function gap(prev: Handoff | undefined, h: Handoff): string {
  if (!prev?.created_at || !h.created_at) return "";
  const a = Date.parse(/(Z|[+-]\d\d:?\d\d)$/i.test(prev.created_at) ? prev.created_at : `${prev.created_at}Z`);
  const b = Date.parse(/(Z|[+-]\d\d:?\d\d)$/i.test(h.created_at) ? h.created_at : `${h.created_at}Z`);
  if (Number.isNaN(a) || Number.isNaN(b)) return "";
  const ms = Math.max(0, b - a);
  return ms < 1000 ? `+${ms}ms` : `+${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)}s`;
}
