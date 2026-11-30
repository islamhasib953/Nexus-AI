# Finance department scenario

What a finance account (`finance@nexusretail.test`) can do, and where the boundaries are.
Tools live in `apps/api/app/retail/tools_finance.py`; tests in
`apps/api/tests/scenarios/test_sales_finance_admin.py`.

## Aging report

Ask: "Show me the aging report"

- `aging_report` buckets every outstanding invoice balance: current, 1-30, 31-60, 61-90
  and 90+ days overdue, with per-bucket counts and totals, the overall outstanding total
  and the ten most overdue customers. Credit notes (negative invoices) are excluded from
  aging.

## Revenue by period

Ask: "Revenue between 2026-10-01 and 2026-10-31" (or no dates for the last 30 days)

- `revenue_by_period` reports non-cancelled orders, their value, and the invoiced and
  collected totals for those orders, with per-day detail for ranges up to 62 days.
  Ranges over 366 days or with end before start are rejected.

## Refunds (shared with support)

Refunds use the shared issue-based flow from `tools_support.py` (Worker D); there are
no separate finance refund tools.

- `request_refund` (support or admin) opens a refund request on an order issue:
  order number (or issue id), amount and a written reason. The issue moves to
  `refund_pending` and a `refund.request` audit entry is written.
- `decide_refund` (finance or admin) approves or rejects the pending request by
  issue id; rejecting requires a note. Approved refunds mark the issue `refunded`
  with a customer-visible note. Decisions write `refund.approve` / `refund.reject`
  audit entries.

## Credit notes

- `issue_credit_note` credits part or all of an invoice's outstanding balance. The note
  is stored as a negative invoice `CN-<invoice number>`, so invoice listings and revenue
  totals net correctly. One credit note per invoice; the amount may not exceed the
  outstanding balance; a reason is required. Writes `finance.credit_note_issued`.

## Customer account lookup

- `find_customer_account` returns contact data plus invoice standing (invoiced,
  collected, outstanding) without exposing order-level detail.

## Negative cases (all tested)

- Sales, support, logistics and customer roles are denied every finance tool.
- Finance cannot open refund requests (support/admin open them); sales cannot decide refunds.
- Rejecting a refund without a note is rejected.

## Boundaries

Finance sees invoices, payments and product cost. The knowledge base for finance is
`dept:finance` plus `company_kb`.
