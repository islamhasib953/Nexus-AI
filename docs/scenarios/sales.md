# Sales department scenario

What a sales account (`sales@nexusretail.test`) can do, and where the boundaries are.
Tools live in `apps/api/app/retail/tools_sales.py`; tests in
`apps/api/tests/scenarios/test_sales_finance_admin.py`.

## Pipeline overview

Ask: "What does the order pipeline look like?"

- `sales_pipeline` returns order counts per stage (`processing`, `shipped`, `delivered`,
  `cancelled`), the number of open order issues, and orders stuck in `processing` for more
  than 7 days.
- Order values are shown to admin only; sales sees counts, matching the existing
  order-visibility boundary (sales never sees payment balances or invoice amounts).

## Top customers

Ask: "Who are my top customers?"

- `top_customers` ranks customers by non-cancelled order count (`limit` up to 20) with
  segment and city. Total spend appears for admin only.

## Drafting a quote

Ask: "Draft a quote for Ahmed Hassan: NX-PH-001 x1 at 5% discount"

- `draft_quote` prices the items at list price, applies the discount and returns line
  totals, subtotal, discount amount and total. It is a draft: no order is placed and no
  stock is reserved (valid 14 days).
- Discount caps are enforced per customer segment: standard 10%, premium 15%, business
  20%. Above the cap the tool refuses and points to `request_discount_approval`.
- Unknown SKUs, unknown customers and bad quantities are rejected with clear errors.

## Discount approval

Ask for more than the cap and use `request_discount_approval` with a reason:

- Creates a pending approval (`sales.discount`, 24 h expiry) for a finance or admin
  approver and writes a `sales.discount_requested` audit entry.

## Negative cases (all tested)

- Finance, support, logistics and customer roles are denied every sales tool.
- A discount above the segment cap is refused.
- Approval requests without a reason, or with a 0% discount, are refused.

## Boundaries

Invoice balances, payments and product cost stay with finance; customer support issues
stay with support. The knowledge base for sales is `dept:sales` plus `company_kb`.
