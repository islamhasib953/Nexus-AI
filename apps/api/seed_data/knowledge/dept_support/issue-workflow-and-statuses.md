# Issue workflow for support agents

## Statuses (what each means and who sets it)
- open: new, unassigned. Set by the system or the customer. First response within 1 hour.
- in_progress: you are working it. Set it when you take it.
- waiting_customer: you asked the customer something. The customer reply moves it back to in_progress.
- escalated: handed to logistics, finance or security with a reason (use escalate_issue).
- refund_pending / refunded / refund_rejected: set by the refund request and by finance. Support cannot set them by hand.
- resolved: the customer's problem is fixed. closed: nothing more to do. Either can be reopened (set open).

## Handling steps
1. Read the issue and the order: issue_detail, order_status, track_shipment.
2. Set in_progress and add an internal note on what you checked.
3. Decide the path:
   - Late or delayed parcel: check track_shipment. If the carrier is 2 or more business days past the ETA, escalate to logistics.
   - Damaged, wrong or missing item: arrange the return or re-ship, notify logistics with a note, ask for a photo description if needed.
   - Refund wanted: use request_refund. Support never pays refunds.
4. Tell the customer what happens next with a customer-visible message. Never put card data, passwords or internal reasoning in it.
5. Resolve or close when done and add the final note.

## Notes
Notes are internal by default. Mark a note visible to the customer only when it is written for them. Everything you write is audited.
