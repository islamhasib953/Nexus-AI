# Approval policy (human in the loop)

Important actions are checked by the server, not by the prompt. The chat model can ask for
anything; the tool dispatcher decides whether the call runs, waits for a person, or is refused.

## Where it is enforced

- Chat tools: `app/memory/tools.py run_tool` and `app/retail/tools.py run_tool` call
  `app/policy/engine.py gate_tool` for every tool with `writes=True`. Reads are never gated.
  The only code path that runs a stored call without the gate is `execute_tool`, used by the
  approvals endpoint after the checks below.
- REST routes: the `enforce_policy(action)` dependency in `app/policy/rest_actions.py`
  (admin role change, user deactivate/reactivate, knowledge edit/reindex/delete, policy edit).
  A gated call answers `202 {status: "approval_required", approval_id, ...}`.
- `tests/policy/test_registry.py` fails when a write tool has no policy action, or a write route
  is neither gated nor on the allowlist below with a reason.

## Policy rules

A rule is `{action, roles, currency, threshold, mode, approver_roles, allow_self_approval,
enabled}` stored in `policy_rules` (migration 0015), per organization. Defaults live in
`app/policy/defaults.py` and are seeded on first use. A rule triggers when the amount is above
`threshold` in the rule's currency or unit (`EGP`, `USD`, `units`, `pct`; empty = no amount, every
call triggers). When several rules trigger, the strongest mode wins:
`auto < confirm < staff_approval < confirm_staff < deny`.

Modes:

- `auto`: runs.
- `confirm`: the requesting user confirms via `POST /api/v1/approvals/{id}/approve`. Nobody
  else can, including staff acting for a customer.
- `staff_approval`: a staff role named in `approver_roles` approves. The requester cannot,
  unless the rule sets `allow_self_approval`.
- `confirm_staff`: the requester confirms (status `confirmed`), then a named staff approver
  approves and the action runs.
- `deny`: never runs; the tool returns "Blocked by policy" and the attempt is audited.

If no rule applies to a call (for example an amount in another currency) the action's risk
default applies: low auto, medium confirm, high staff_approval (admin), critical confirm_staff
(admin), forbidden deny. A write tool with no action at all runs as `confirm`.

### Currency

The company base currency is EGP. Thresholds are never converted: an EGP rule only sees EGP
amounts and a USD rule only USD amounts. `place_order` takes `currency` (EGP or USD). Catalogue
prices are in the product's currency (EGP unless the catalogue says otherwise). Ordering in
another currency uses the admin-set `egp_per_usd` rate (default 50) and the result says so.
Refund and credit-note amounts use the order's own currency.

## Flow for a gated call

1. The dispatcher stores an `Approval` (`action_type` `tool:<name>` or `rest:<name>`,
   `requested_by` = acting user, signed payload with the exact tool and args, 30 minute expiry)
   and returns `{status: "approval_required", approval_id, action, summary, amount, currency,
   threshold, mode, expires_at}` as the tool result. Nothing ran.
2. `GET /api/v1/approvals` lists the user's own approvals and, for staff, the approvals they can
   decide (`can_act`).
3. `POST /api/v1/approvals/{id}/approve` or `/decline`. The server ignores any client body,
   verifies the payload signature (HMAC), expiry and who is deciding, re-checks the requester
   (still active, role still allowed), re-prices the call (amount or currency changed gives 409
   `invalid` with was/now), then runs the tool as the original user inside a savepoint.
   200 returns `{status, result}`. A second approve returns the stored result with
   `replay: true` and does not run again.
4. The result is appended to the conversation as an assistant message (`meta.approval_id`).
5. Audit rows: `approval.requested`, `approval.confirmed`, `approval.executed`,
   `approval.failed`, `approval.declined`, `approval.expired`, `approval.invalid`,
   `approval.refused`, `policy.denied`, `policy.updated`. They show in the admin audit tab.

Statuses: `pending`, `confirmed`, `executing`, `approved`, `failed`, `declined`, `expired`,
`invalid`, `cancelled`.

## Editing the policy

`GET /api/v1/admin/policy` (admin) returns rules, settings and the action list.
`PUT /api/v1/admin/policy` with `{rules: [...], settings: {egp_per_usd: 50}}` replaces the
rule set. It is itself the gated action `policy_edit`: the call answers 202, then the admin
approves it. Every change is audited with the rules before and after.

Single-admin deployments: the `policy_edit` rule ships with `allow_self_approval` on so one admin
cannot lock the system. Other admin-approved rules need a second person. If the deployment has
one admin, set `allow_self_approval` on those rules (through the policy edit) or add a second
admin. Role changes and user deactivation by the only admin otherwise wait for a second admin.

## Action table (generated from `app/policy/defaults.py`)

| Action | Risk | What | Default rule | Chat tools | REST routes |
| --- | --- | --- | --- | --- | --- |
| `place_order` | medium | Customer buys products | confirm above 500 EGP; confirm above 10 USD | place_order | - |
| `cancel_order` | medium | Cancel an order that has not shipped | confirm | cancel_order | - |
| `cancel_shipped_order` | forbidden | Cancel an order that already shipped | deny | - | - |
| `return_request` | medium | Open a return | confirm | request_return | - |
| `refund` | high | Request a refund | staff_approval above 100 USD (approvers: finance, admin); staff_approval above 5000 EGP (approvers: finance, admin) | request_refund | - |
| `refund_decision` | high | Approve a pending refund | staff_approval above 100 USD (approvers: admin); staff_approval above 5000 EGP (approvers: admin) | decide_refund | - |
| `credit_note` | high | Issue a credit note | staff_approval above 100 USD (approvers: admin); staff_approval above 5000 EGP (approvers: admin) | issue_credit_note | - |
| `stock_adjustment` | medium | Adjust stock levels | confirm above 25 units | request_stock_adjustment | - |
| `stock_reorder` | medium | Request or receive a reorder | confirm above 100 units | request_reorder, receive_reorder | - |
| `stock_decision` | medium | Approve or reject a stock request | confirm | decide_stock_request | - |
| `discount` | high | Discount for a customer | staff_approval above 15 pct (approvers: admin) | request_discount_approval | - |
| `shipment_update` | low | Create a shipment or change its routine status | auto | create_shipment, update_shipment, update_shipment_status | - |
| `shipment_exception` | medium | Mark a shipment lost or returned (notifies the customer) | confirm | - | - |
| `issue_update` | low | Update or escalate an issue | auto | escalate_issue, update_issue_status | - |
| `issue_close` | medium | Resolve or close an issue (tells the customer) | confirm | - | - |
| `customer_visible_note` | medium | Add a note the customer can read | confirm | - | - |
| `internal_note` | low | Add a staff-only note | auto | add_issue_note, add_case_note | - |
| `own_data_write` | low | A user changes their own records (report, comment, receipt, memory) | auto | report_order_issue, add_issue_comment, attach_receipt, forget_my_memory | - |
| `user_deactivate` | critical | Deactivate a user account | confirm_staff (approvers: admin) | admin_set_user_active | POST /api/v1/admin/users/{user_id}/status |
| `user_reactivate` | high | Reactivate a user account | staff_approval (approvers: admin) | - | - |
| `user_role_change` | critical | Change a user's role | confirm_staff (approvers: admin) | - | POST /api/v1/admin/users/{user_id}/role |
| `knowledge_edit` | high | Edit a shared knowledge document | staff_approval (approvers: admin) | - | PATCH /api/v1/admin/knowledge/{document_id} |
| `knowledge_reindex` | medium | Reindex a shared knowledge document | confirm | - | POST /api/v1/admin/knowledge/{document_id}/reindex |
| `knowledge_delete` | critical | Delete a shared knowledge document | confirm_staff (approvers: admin) | - | DELETE /api/v1/admin/knowledge/{document_id} |
| `admin_settings_edit` | medium | Change which model each agent uses, or the approval email notice | confirm | - | PUT /api/v1/admin/agent-settings |
| `policy_edit` | critical | Edit this policy | confirm_staff (approvers: admin) [self-approval allowed] | - | PUT /api/v1/admin/policy |

## Write routes that are not gated, and why

| Route | Reason |
| --- | --- |
| POST `/api/v1/admin/knowledge` | adds a new shared document; changes nothing existing, audited |
| POST `/api/v1/admin/knowledge/upload` | adds a new shared document from a file; audited |
| POST `/api/v1/auth/register` | creates a customer account; role is never client-supplied |
| POST `/api/v1/auth/login` | authentication |
| POST `/api/v1/notifications/read` | marks the caller's own notifications as read |
| POST `/api/v1/auth/dev/session` | development sign-in, refused in production |
| POST `/api/v1/conversations` | own conversation CRUD |
| PATCH `/api/v1/conversations/{conversation_id}` | own conversation CRUD |
| DELETE `/api/v1/conversations/{conversation_id}` | own conversation CRUD |
| POST `/api/v1/conversations/{conversation_id}/runs` | sends a chat message; tools are gated in the dispatcher |
| POST `/api/v1/runs/{run_id}/cancel` | own run control |
| POST `/api/v1/runs/{run_id}/resume` | own run control |
| POST `/api/v1/knowledge/documents` | own private file CRUD |
| POST `/api/v1/knowledge/upload` | own private file CRUD |
| POST `/api/v1/knowledge/search` | read-only search |
| DELETE `/api/v1/knowledge/documents/{document_id}` | own private file only (allow_shared is false); shared documents have no delete route |
| POST `/api/v1/tools/execute` | legacy MCP demo tools for the internal_member role, which is not assignable; it keeps its own approval engine |
| POST `/api/v1/approvals` | creates a pending approval for a human to decide |
| POST `/api/v1/approvals/{approval_id}/approve` | approval decision |
| POST `/api/v1/approvals/{approval_id}/decline` | approval decision |
| POST `/api/v1/approvals/{approval_id}/cancel` | own approval cancel |

### Round 4: customer and staff features (gated through `run_tool`)

New actions: `exchange_request` (customer confirms), `quote_update`, `quote_send`, `ticket_triage`,
`shipment_exception_resolve` (defined in `app/policy/defaults_features.py`). These REST routes are
allowlisted because each one calls a registered chat tool through `run_tool`, so the same gate and
policy apply. A gated call answers 202 with the approval.

| Route | Reason |
| --- | --- |
| POST  | calls chat tool save_address through run_tool, so the approval gate applies (own_data_write) |
| PATCH  | calls chat tool save_address through run_tool, so the approval gate applies (own_data_write) |
| DELETE  | calls chat tool delete_address through run_tool, so the approval gate applies (own_data_write) |
| PUT  | calls chat tool set_preferences through run_tool, so the approval gate applies (own_data_write) |
| POST  | calls chat tool request_return or request_exchange through run_tool, so the approval gate applies (return_request, exchange_request) |
| POST  | calls chat tool create_quote through run_tool, so the approval gate applies (quote_update) |
| POST  | calls chat tool send_quote through run_tool, so the approval gate applies (quote_send) |
| POST  | calls chat tool set_quote_outcome through run_tool, so the approval gate applies (quote_update) |
| POST  | calls chat tool triage_ticket through run_tool, so the approval gate applies (ticket_triage) |
| POST  | calls chat tool update_issue_status through run_tool, so the approval gate applies (issue_update, issue_close) |
| POST  | calls chat tool resolve_shipment_exception through run_tool, so the approval gate applies (shipment_exception_resolve) |
| POST  | calls chat tool update_shipment_status through run_tool, so the approval gate applies (shipment_update, shipment_exception) |
| POST  | calls chat tool decide_refund through run_tool, so the approval gate applies (refund_decision) |

## Known limits

- Only the default policy text above is in English; approval messages are English for Arabic users.
- Notifications: `GET /api/v1/notifications` derives the in-app list from approvals the user can see or requested; the web bell polls it every 30 seconds. There is no push. The optional email notice is a stub: it writes `notification.email_stub` to the audit log and sends nothing.
- An approved REST action runs with the stored path and body parameters; file uploads are not
  replayable, so admin knowledge upload and add are allowlisted (additive, audited).
