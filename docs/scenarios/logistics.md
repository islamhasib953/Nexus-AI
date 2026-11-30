# Scenario: logistics employee

Role: `logistics` (admin can do the same). Shipment and order changes show at once to customers (`track_shipment`, `order_status`) and support (`shipments_overview`, issue notes).

## Audit: what logistics needs and what was missing
Had: shipments overview, low stock, open issues.
Missing (added): dispatch, status/delay/exception updates with history, delayed-shipment report, stock check against reorder points, adjustment and reorder requests with approval, goods receipt.

## Steps
| # | Logistics does | Tool | Effect | Test |
| - | --- | --- | --- | --- |
| 1 | Dispatches an order | `create_shipment` | Tracking number, stock deducted, order shipped; refused when stock is short | `test_logistics_dispatch_updates_and_customer_sees_each_step`, `test_dispatch_refused_when_stock_is_short` |
| 2 | Updates the shipment | `update_shipment_status` | Customer sees status and event history; order status follows delivered or returned | same |
| 3 | Reports a delay or exception | same, with reason (and new ETA for delays) | Open issues get a note; delay notes are visible to the customer | `test_support_escalates_late_parcel_to_logistics_who_resolve_it` |
| 4 | Daily check | `delayed_shipments` | Late or delayed shipments, flag at 2+ days | `test_delayed_shipments_report` |
| 5 | Checks stock | `stock_check` | Stock vs reorder point (15 fast movers, 5 slow) | `test_stock_adjust_reorder_flow_and_limits` |
| 6 | Requests an adjustment | `request_stock_adjustment` | Pending until an admin approves; stock never below zero | same |
| 7 | Requests a reorder | `request_reorder` | Admin or finance approves | same |
| 8 | Books received goods | `receive_reorder` | Partial or full, up to the ordered quantity | same |

Requests are rows in the `approvals` table (`stock.adjust`, `stock.reorder`); every request, decision and receipt is also written to the audit log.

## Negative
Bad carrier, ETA or status; moving a delivered parcel back; past ETA; missing reason; support, finance, sales and customers denied: `test_logistics_negative_cases`, `test_stock_request_validation_and_denials`.

## Cross-role story
`test_full_cross_role_story_one_order_three_roles`: customer order, dispatch, delay, customer complaint, escalation, refund request, finance approval, all visible on one order.
