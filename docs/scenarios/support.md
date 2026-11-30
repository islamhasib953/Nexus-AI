# Scenario: support agent

Role: `support`. Shared state: issue status lives in `order_issues.status`; notes, refund requests and decisions are audit rows (`audit_logs`), so every write is audited and no schema change is needed.

## Audit: what support needs and what was missing
Had: list open issues, order search, customer profile, shipments overview.
Missing (added): issue detail with timeline, status updates, internal vs customer-visible notes, escalation, refund request to finance, finance decision, cancel on behalf, delayed-shipment report.

## Statuses
open, in_progress, waiting_customer, escalated, refund_pending, refunded, refund_rejected, resolved, closed. Support sets open/in_progress/waiting_customer/resolved/closed; refund states are set only by the refund flow.

## Steps
| # | Support does | Tool | Effect | Test |
| - | --- | --- | --- | --- |
| 1 | Opens the queue | `list_issues` | Open issues with customer, category, status | `test_support_handles_issue_end_to_end_with_customer_visibility` |
| 2 | Takes the issue | `update_issue_status` in_progress | Customer sees the new status | same |
| 3 | Writes internal and public notes | `add_issue_note` | Internal notes never reach the customer | same |
| 4 | Resolves with a message | `update_issue_status` resolved | Leaves the open queue; reopen possible | same |
| 5 | Escalates a late parcel | `escalate_issue` to logistics | Logistics sees it; reason stays internal | `test_support_escalates_late_parcel_to_logistics_who_resolve_it` |
| 6 | Requests a refund | `request_refund` | refund_pending, amount capped by the refundable balance, fast track up to 100 USD | `test_support_refund_flow_with_finance_decision` |
| 7 | Finance decides | `decide_refund` (finance, admin) | refunded or refund_rejected, reason shown to the customer | same, `test_finance_must_give_reason_to_reject_and_support_refund_by_order` |
| 8 | Cancels for a customer | `cancel_order` | Same rules as the customer flow | `test_support_cancels_on_behalf_and_staff_role_limits` |

## Negative
Invalid or closed status changes, ambiguous or short ids, zero or oversized refunds, double refund requests, support deciding its own refund, logistics or finance reaching issues outside their categories: `test_support_status_rules`, `test_support_refund_flow_with_finance_decision`, `test_support_cancels_on_behalf_and_staff_role_limits`.
Logistics sees delay and damage issues; finance sees refund and return issues; each also sees issues escalated to it.
