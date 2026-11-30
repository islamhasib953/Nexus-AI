# Refund and escalation matrix

| Situation | Action | Who decides |
| --- | --- | --- |
| Refund up to 1,500 EGP | request_refund, marked fast track | Finance analyst, same business day |
| Refund over 1,500 EGP up to 5,000 EGP | request_refund with the evidence in the reason | Finance, within 2 business days |
| Refund over 5,000 EGP | request_refund with the evidence in the reason | Finance or admin approval, then a second person (admin) decides, within 2 business days |
| Cancelled order that was paid | Created automatically on cancel | Finance |
| Carrier delay of 2 or more business days past ETA | escalate_issue to logistics | Logistics opens a carrier investigation |
| Carrier delay of more than 5 days | escalate to logistics, tell the customer a refund or re-ship is available | Logistics, then finance |
| Suspected fraud, threats, or a customer sharing card data | escalate to admin (security), do not copy the data anywhere | Security lead |

## Rules
- Support requests refunds and never approves them.
- The refund amount can never exceed what is left on the order after earlier refunds.
- A pending refund blocks other status changes on that issue until finance decides.
- When finance rejects a refund the reason is shown to the customer. Explain it kindly and offer other options (exchange, repair, warranty).
- One refund request per issue at a time.
- Return shipping of 99 EGP and a 10% restocking fee on opened items are deducted unless the return is our error or the item is defective.
