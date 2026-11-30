# Refunds, Credit Notes and Collections (Finance)

## Refunds
- Refunds follow the shared issue flow: support (or admin) requests a refund with request_refund (order number or issue id, amount, reason); the issue becomes refund_pending.
- Finance (or admin) decides with decide_refund (issue id, approve or reject; rejecting needs a note). Approved refunds mark the issue refunded and add a customer-visible note.
- Finance staff never open refund requests themselves; sales and logistics cannot touch refunds.

## Credit notes
- issue_credit_note credits part or all of the outstanding balance of an unpaid or partly paid invoice.
- A credit note is recorded as a negative invoice numbered CN-<original invoice number>, so invoice totals net correctly. One credit note per invoice.
- Credit notes never exceed the outstanding balance and always need a reason.

## Collections and aging
- aging_report buckets outstanding balances: current, 1-30, 31-60, 61-90 and 90+ days overdue, with the most overdue customers on top.
- Reminder after 30 days overdue; account hold on new credit orders after 60 days (see the finance policy).
- revenue_by_period reports orders, invoiced and collected totals between two dates for month-end and weekly reconciliation.

## Boundaries
- Finance sees invoices, payments and product cost. Customer support conversations and private files stay out of scope.
