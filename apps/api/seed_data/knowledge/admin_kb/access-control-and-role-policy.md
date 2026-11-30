# Access Control and Role Policy (Admin only)

## Principles
Least privilege, separation of duties, everything logged.

## Roles
| Role | Data and tools | Knowledge scopes |
| --- | --- | --- |
| customer | Own orders, issues, invoices, private uploads | customer_kb, own private files |
| sales | Customers, orders, quotes, pipeline | company_kb, dept_sales |
| finance | Invoices, payments, cost, refunds decisions, aging | company_kb, dept_finance |
| support | Orders and issues, refund requests, shipment tracking | company_kb, dept_support |
| logistics | Shipments, stock, returns | company_kb, dept_logistics |
| admin | Users and roles, knowledge base, audit log, usage, approvals | company_kb, admin_kb, and no private files of anyone |

## Rules
1. New sign-ups are customers. Only an admin changes a role. Role changes are logged with who and when.
2. Admins cannot demote or deactivate themselves; a second admin does it.
3. Staff accounts use the company email domain (@nexusretail.test in this demo) and are reviewed every quarter. Remove access within 1 business day of an employee leaving.
4. Login lockout after repeated failures. Admin reactivation clears the lockout.
5. The assistant derives scopes on the server from the signed-in role. A user cannot pass their own scope.
6. Customers' private uploads are never readable by staff or admin.
7. Admin-only documents (this collection) are retrievable by admin only. Adding or editing any shared knowledge is an admin action and creates a new version.
8. Approval limits (500 EGP purchase confirmation, refund and discount limits) are policy values held in configuration. Changing them needs two admins: one proposes, one approves.

## Break-glass
Emergency access is given by a second admin for a maximum of 24 hours, with a written reason, and reviewed afterward.
