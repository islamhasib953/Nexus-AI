"""Default approval policy. Seeded per organization on first use; admins edit it afterwards.

Modes (strongest wins when several rules trigger):
  auto           run immediately
  confirm        the requesting user confirms in the approvals endpoint, then it runs
  staff_approval a staff role named by the rule approves; the requester never can unless the
                 rule sets allow_self_approval
  confirm_staff  the requester confirms, then a named staff role approves (critical actions)
  deny           never runs

A rule triggers when the action amount is above `threshold` in the rule's currency/unit.
Actions without a natural amount (cancel an order, change a role) have amount None and
trigger on every call. Amounts are never converted to match a rule: a rule for EGP only sees
EGP amounts, a rule for USD only USD. A call that no rule applies to (other currency) falls
back to the action's risk default in RISK_DEFAULTS.

Risk levels: low (auto), medium (confirm), high (staff_approval), critical (confirm_staff),
forbidden (deny). Reads are never gated.
"""

from dataclasses import dataclass, field

CUSTOMER_ROLES = ["customer", "external_customer"]
STAFF_ROLES = ["sales", "finance", "support", "logistics", "admin"]

# EGP per 1 USD. Used only to price a product in a currency other than its own, and always
# reported in the tool result. It never decides which threshold applies.
DEFAULT_SETTINGS = {"egp_per_usd": 50.0}

RISK_DEFAULTS = {
    "low": ("auto", []),
    "medium": ("confirm", []),
    "high": ("staff_approval", ["admin"]),
    "critical": ("confirm_staff", ["admin"]),
    "forbidden": ("deny", []),
}


@dataclass(frozen=True)
class ActionSpec:
    risk: str
    description: str
    rules: list[dict] = field(default_factory=list)


def rule(
    mode,
    *,
    roles=("*",),
    currency="",
    threshold=0.0,
    approvers=(),
    self_ok=False,
    note="",
) -> dict:
    return {
        "roles": list(roles),
        "currency": currency,
        "threshold": float(threshold),
        "mode": mode,
        "approver_roles": list(approvers),
        "allow_self_approval": self_ok,
        "description": note,
    }


ACTIONS: dict[str, ActionSpec] = {
    "place_order": ActionSpec(
        "medium",
        "Customer buys products",
        [
            rule(
                "confirm",
                roles=CUSTOMER_ROLES,
                currency="EGP",
                threshold=500,
                note="Purchase above 500 EGP is confirmed by the same customer.",
            ),
            rule(
                "confirm",
                roles=CUSTOMER_ROLES,
                currency="USD",
                threshold=10,
                note="Purchase above 10 USD is confirmed by the same customer.",
            ),
        ],
    ),
    "cancel_order": ActionSpec(
        "medium",
        "Cancel an order that has not shipped",
        [rule("confirm", note="Cancelling an order is confirmed by whoever asked.")],
    ),
    "cancel_shipped_order": ActionSpec(
        "forbidden",
        "Cancel an order that already shipped",
        [rule("deny", note="A shipped order cannot be cancelled. Use a return.")],
    ),
    "return_request": ActionSpec(
        "medium",
        "Open a return",
        [rule("confirm", note="A return request is confirmed by whoever asked.")],
    ),
    "refund": ActionSpec(
        "high",
        "Request a refund",
        [
            rule(
                "staff_approval",
                currency="USD",
                threshold=100,
                approvers=["finance", "admin"],
                note="Refund above 100 USD needs finance or admin approval.",
            ),
            rule(
                "staff_approval",
                currency="EGP",
                threshold=5000,
                approvers=["finance", "admin"],
                note="Refund above 5000 EGP needs finance or admin approval.",
            ),
        ],
    ),
    "refund_decision": ActionSpec(
        "high",
        "Approve a pending refund",
        [
            rule(
                "staff_approval",
                currency="USD",
                threshold=100,
                approvers=["admin"],
                note="Approving a refund above 100 USD needs a second person (admin).",
            ),
            rule(
                "staff_approval",
                currency="EGP",
                threshold=5000,
                approvers=["admin"],
                note="Approving a refund above 5000 EGP needs a second person (admin).",
            ),
        ],
    ),
    "credit_note": ActionSpec(
        "high",
        "Issue a credit note",
        [
            rule(
                "staff_approval",
                currency="USD",
                threshold=100,
                approvers=["admin"],
                note="Credit note above 100 USD needs admin approval.",
            ),
            rule(
                "staff_approval",
                currency="EGP",
                threshold=5000,
                approvers=["admin"],
                note="Credit note above 5000 EGP needs admin approval.",
            ),
        ],
    ),
    "stock_adjustment": ActionSpec(
        "medium",
        "Adjust stock levels",
        [
            rule(
                "confirm",
                currency="units",
                threshold=25,
                note="Stock adjustment above 25 units is confirmed by the requester.",
            )
        ],
    ),
    "stock_reorder": ActionSpec(
        "medium",
        "Request or receive a reorder",
        [
            rule(
                "confirm",
                currency="units",
                threshold=100,
                note="Reorder above 100 units is confirmed by the requester.",
            )
        ],
    ),
    "stock_decision": ActionSpec(
        "medium",
        "Approve or reject a stock request",
        [rule("confirm", note="A stock decision is confirmed by the decider.")],
    ),
    "discount": ActionSpec(
        "high",
        "Discount for a customer",
        [
            rule(
                "staff_approval",
                currency="pct",
                threshold=15,
                approvers=["admin"],
                note="Discount above 15 percent needs admin approval.",
            )
        ],
    ),
    "shipment_update": ActionSpec(
        "low",
        "Create a shipment or change its routine status",
        [rule("auto", note="Routine shipment updates run directly.")],
    ),
    "shipment_exception": ActionSpec(
        "medium",
        "Mark a shipment lost or returned (notifies the customer)",
        [rule("confirm", note="Lost or returned shipment status is confirmed by logistics.")],
    ),
    "issue_update": ActionSpec(
        "low",
        "Update or escalate an issue",
        [rule("auto", note="Routine issue updates run directly.")],
    ),
    "issue_close": ActionSpec(
        "medium",
        "Resolve or close an issue (tells the customer)",
        [rule("confirm", note="Closing an issue is confirmed by support.")],
    ),
    "customer_visible_note": ActionSpec(
        "medium",
        "Add a note the customer can read",
        [rule("confirm", note="A customer-visible note is confirmed by its author.")],
    ),
    "internal_note": ActionSpec(
        "low",
        "Add a staff-only note",
        [rule("auto", note="Staff-only notes run directly.")],
    ),
    "own_data_write": ActionSpec(
        "low",
        "A user changes their own records (report, comment, receipt, memory)",
        [rule("auto", note="Own data only; scoped by the signed-in account.")],
    ),
    "user_deactivate": ActionSpec(
        "critical",
        "Deactivate a user account",
        [
            rule(
                "confirm_staff",
                approvers=["admin"],
                note="Requester confirms, then another admin approves.",
            )
        ],
    ),
    "user_reactivate": ActionSpec(
        "high",
        "Reactivate a user account",
        [rule("staff_approval", approvers=["admin"], note="Another admin approves.")],
    ),
    "user_role_change": ActionSpec(
        "critical",
        "Change a user's role",
        [
            rule(
                "confirm_staff",
                approvers=["admin"],
                note="Requester confirms, then another admin approves.",
            )
        ],
    ),
    "knowledge_edit": ActionSpec(
        "high",
        "Edit a shared knowledge document",
        [rule("staff_approval", approvers=["admin"], note="Another admin approves.")],
    ),
    "knowledge_reindex": ActionSpec(
        "medium",
        "Reindex a shared knowledge document",
        [rule("confirm", note="The admin confirms the reindex.")],
    ),
    "knowledge_delete": ActionSpec(
        "critical",
        "Delete a shared knowledge document",
        [
            rule(
                "confirm_staff",
                approvers=["admin"],
                note="Requester confirms, then another admin approves.",
            )
        ],
    ),
    "policy_edit": ActionSpec(
        "critical",
        "Edit this policy",
        [
            rule(
                "confirm_staff",
                approvers=["admin"],
                self_ok=True,
                note=(
                    "Requester confirms, then an admin approves. Self-approval is allowed so a "
                    "single-admin deployment cannot lock itself out; turn it off once a second "
                    "admin exists."
                ),
            )
        ],
    ),
    "admin_settings_edit": ActionSpec(
        "medium",
        "Change which model each agent uses, or the approval email notice",
        [rule("confirm", note="The admin confirms their own change before it applies.")],
    ),
}

# Chat tool -> policy action (a tool may add derived actions at run time, see engine.assess).
TOOL_ACTIONS: dict[str, str] = {
    "place_order": "place_order",
    "cancel_order": "cancel_order",
    "request_return": "return_request",
    "request_refund": "refund",
    "decide_refund": "refund_decision",
    "issue_credit_note": "credit_note",
    "request_stock_adjustment": "stock_adjustment",
    "request_reorder": "stock_reorder",
    "receive_reorder": "stock_reorder",
    "decide_stock_request": "stock_decision",
    "request_discount_approval": "discount",
    "create_shipment": "shipment_update",
    "update_shipment": "shipment_update",
    "update_shipment_status": "shipment_update",
    "escalate_issue": "issue_update",
    "update_issue_status": "issue_update",
    "add_issue_note": "internal_note",
    "add_case_note": "internal_note",
    "admin_set_user_active": "user_deactivate",
    "report_order_issue": "own_data_write",
    "add_issue_comment": "own_data_write",
    "attach_receipt": "own_data_write",
    "forget_my_memory": "own_data_write",
}

# REST route -> (policy action, roles allowed to call it at all)
ROUTE_ACTIONS: dict[tuple[str, str], str] = {
    ("POST", "/api/v1/admin/users/{user_id}/role"): "user_role_change",
    ("POST", "/api/v1/admin/users/{user_id}/status"): "user_deactivate",
    ("PATCH", "/api/v1/admin/knowledge/{document_id}"): "knowledge_edit",
    ("POST", "/api/v1/admin/knowledge/{document_id}/reindex"): "knowledge_reindex",
    ("DELETE", "/api/v1/admin/knowledge/{document_id}"): "knowledge_delete",
    ("PUT", "/api/v1/admin/policy"): "policy_edit",
    ("PUT", "/api/v1/admin/agent-settings"): "admin_settings_edit",
}

# Write routes that are deliberately not gated, with the reason.
ROUTE_ALLOWLIST: dict[tuple[str, str], str] = {
    (
        "POST",
        "/api/v1/admin/knowledge",
    ): "adds a new shared document; changes nothing existing, audited",
    ("POST", "/api/v1/admin/knowledge/upload"): "adds a new shared document from a file; audited",
    ("POST", "/api/v1/auth/register"): "creates a customer account; role is never client-supplied",
    ("POST", "/api/v1/auth/login"): "authentication",
    ("POST", "/api/v1/notifications/read"): "marks the caller's own notifications as read",
    ("POST", "/api/v1/auth/dev/session"): "development sign-in, refused in production",
    ("POST", "/api/v1/conversations"): "own conversation CRUD",
    ("PATCH", "/api/v1/conversations/{conversation_id}"): "own conversation CRUD",
    ("DELETE", "/api/v1/conversations/{conversation_id}"): "own conversation CRUD",
    ("POST", "/api/v1/conversations/{conversation_id}/runs"): "sends a chat message; tools "
    "are gated in the dispatcher",
    ("POST", "/api/v1/runs/{run_id}/cancel"): "own run control",
    ("POST", "/api/v1/runs/{run_id}/resume"): "own run control",
    ("POST", "/api/v1/knowledge/documents"): "own private file CRUD",
    ("POST", "/api/v1/knowledge/upload"): "own private file CRUD",
    ("POST", "/api/v1/knowledge/search"): "read-only search",
    ("DELETE", "/api/v1/memory/items/{item_id}"): "own memory item only; audited",
    ("DELETE", "/api/v1/memory/items"): "clears the caller's own memory only; audited",
    ("DELETE", "/api/v1/knowledge/documents/{document_id}"): "own private file only "
    "(allow_shared is false); shared documents have no delete route",
    ("POST", "/api/v1/tools/execute"): "legacy MCP demo tools for the internal_member role, "
    "which is not assignable; it keeps its own approval engine",
    (
        "POST",
        "/api/v1/a2a",
    ): "sends an agent message over JSON-RPC; authenticated; tools are gated in the dispatcher",
    ("POST", "/api/v1/approvals"): "creates a pending approval for a human to decide",
    ("POST", "/api/v1/approvals/{approval_id}/approve"): "approval decision",
    ("POST", "/api/v1/approvals/{approval_id}/decline"): "approval decision",
    ("POST", "/api/v1/approvals/{approval_id}/cancel"): "own approval cancel",
}
from app.features.routes_policy import ROUTE_ALLOWLIST_FEATURES  # noqa: E402

ROUTE_ALLOWLIST.update(ROUTE_ALLOWLIST_FEATURES)

from app.policy.defaults_features import register as _register_features  # noqa: E402

_register_features(ACTIONS, TOOL_ACTIONS, rule, ActionSpec)

DEFAULT_RULES: list[dict] = [
    {"action": name, **r} for name, spec in ACTIONS.items() for r in spec.rules
]
