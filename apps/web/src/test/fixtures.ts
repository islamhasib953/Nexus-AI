import type { Account, Conversation, ConversationDetail } from "../api/client";

export const customer: Account = { user_id: "u1", email: "ana@example.test", full_name: "Ana Customer", role: "customer", workspace: "customer", organization_id: "o1" };
export const admin: Account = { ...customer, user_id: "u9", email: "admin@nexusretail.test", full_name: "Admin Person", role: "admin", workspace: "internal" };
export const sales: Account = { ...customer, user_id: "u2", email: "sales@nexusretail.test", full_name: "", role: "sales", workspace: "internal" };
export const conv = (id: string, title: string): Conversation => ({ id, title, workspace: "customer", created_at: "", updated_at: "" });
export const detail = (id = "c1", title = "Order help", messages: ConversationDetail["messages"] = []): ConversationDetail => ({ ...conv(id, title), messages });
