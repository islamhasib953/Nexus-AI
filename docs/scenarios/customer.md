# Scenario: customer (English and Arabic)

Role: `customer`. Tools are scoped to the signed-in account; another customer's order or issue answers "not found". Automated: `apps/api/tests/scenarios/test_customer_support_logistics.py`.

## Audit: what a customer needs and what was missing
Had: order status, my orders, product lookup, report issue, policy RAG, private uploads.
Missing (added): browse by category, tracking history, cancel, return request, own issue list with public updates, reply to support, link a receipt to an order.

## Steps
| # | Customer does | Tool / source | Visible result | Test |
| - | --- | --- | --- | --- |
| 1 | Browses categories and a budget | `browse_products` | Price and in_stock only; no cost or stock count | `test_customer_browse_and_policy_in_both_languages` |
| 2 | Asks a policy question (EN or AR) | customer KB (RAG) | Answer cites Returns, Shipping or the Arabic policies | same |
| 3 | Tracks an order, before and after dispatch | `track_shipment` | Carrier, status, ETA, overdue flag, event history, Arabic message | `test_customer_track_order_with_history_and_arabic_message`, `test_chat_tracking_after_logistics_update_in_english_and_arabic` |
| 4 | Cancels a processing order | `cancel_order` | Cancelled; unpaid invoice voided; paid amount becomes a refund request to finance | `test_customer_cancel_unpaid_order_voids_invoice`, `test_customer_cancel_paid_order_sends_refund_to_finance` |
| 5 | Tries to cancel after shipping | `cancel_order` | Refused with guidance to use returns | `test_customer_cannot_cancel_after_shipping` |
| 6 | Requests a return | `request_return` | Issue opened, 30-day (unopened) / 14-day (opened) window, restocking fee and shipping cost stated | `test_customer_return_flow_and_rules`, `test_return_negative_cases` |
| 7 | Reports a problem | `report_order_issue` | Issue id; audited | `test_customer_reports_problem_follows_up_and_attaches_receipt` |
| 8 | Reads updates, answers support | `my_issues`, `issue_detail`, `add_issue_comment` | Only public notes; a reply moves waiting_customer to in_progress | same |
| 9 | Uploads a receipt, links it | `/knowledge/upload`, `attach_receipt` | Only own private uploads can be linked; note on the issue | same, `test_receipt_negative_cases` |

## Negative
- Another customer's order, issue or upload: `test_customer_cannot_touch_other_customers_data`, `test_receipt_negative_cases`.
- Staff tools denied server-side: `test_customer_denied_staff_tools`, `tests/security/test_adversarial.py`.
- Card numbers typed into a note are redacted before storage: `test_secrets_in_notes_are_redacted`.

## Languages
Tool confirmations for cancel, return and tracking carry `message` and `message_ar`. Arabic policy text is in `seed_data/knowledge/customer_kb/policies-arabic.md`.
