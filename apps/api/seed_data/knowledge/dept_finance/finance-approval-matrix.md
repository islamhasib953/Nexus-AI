# Finance Approval Matrix and Discount Authority

All limits are in Egyptian pounds (EGP). Limits are configurable by admin; the values below are the defaults.

## 1. Customer purchases through the assistant
| Purchase amount | Rule |
| --- | --- |
| Up to and including 500 EGP | The assistant proceeds after the customer states the item and quantity |
| Above 500 EGP | The assistant must ask the customer to confirm item, quantity, total and address. Nothing is charged until the customer confirms. Enforced by the server. |
Staff cannot waive the 500 EGP assistant confirmation rule.

## 2. Refunds
| Amount | Requested by | Decided by | Time |
| --- | --- | --- | --- |
| Up to 1,500 EGP (fast track) | Support or admin | Finance | Same business day |
| 1,500 to 5,000 EGP | Support or admin | Finance | 2 business days |
| Over 5,000 EGP | Support or admin | Finance or admin must approve before it runs (policy rule: refund above 5,000 EGP) | 2 business days |
| Approving a pending refund above 5,000 EGP | Finance | A second person: admin | 2 business days |

## 3. Discount authority
| Discount | Who approves |
| --- | --- |
| Up to 15% | Sales representative, enforced by the quote tool (standard customers 10%, premium 15%, business 20% are the maximum the quote tool accepts) |
| Above 15% | Admin approves, requested with request_discount_approval (policy rule: discount above 15 pct) |
| Any discount that takes margin below 10% | Admin only |
Never promise a discount before it is approved.

## 4. Other approvals
| Item | Limit | Approver |
| --- | --- | --- |
| Stock adjustment | up to 1,000 units either way; above 25 units the requester confirms first | Admin |
| Stock reorder | up to 5,000 units; above 100 units the requester confirms first | Admin or finance |
| Vendor purchase order | up to 250,000 EGP: finance analyst; above: finance manager and admin | |
| Staff expense | up to 1,000 EGP: manager; above: manager and finance | |
| Credit note | up to the outstanding balance, with a reason | Finance |
| New business credit limit | 150,000 EGP | Finance manager |

## Segregation of duties
The person who requests cannot approve. Finance staff never open refund requests themselves.
