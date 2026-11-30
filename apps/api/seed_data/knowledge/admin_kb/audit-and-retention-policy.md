# Audit and Retention Policy (Admin only)

## What is audited
Sign-ins and lockouts, role changes, knowledge uploads and deletions, refund requests and decisions, discount requests and decisions, stock requests and approvals, tool calls with their outcome, and denied access attempts. Each record has the actor, the action, the time and the target.

## Who can read the audit log
Admin only. Nobody can edit or delete audit records through the application.

## Retention
| Data | Retention |
| --- | --- |
| Audit log | 24 months online, then archived for 5 years |
| Order, invoice and payment records | at least 5 years (tax) |
| Chat conversations and run events | 24 months |
| Closed support issues | 24 months |
| Customer private uploads | until the customer deletes them or closes the account, then 30 days |
| Model usage and cost records | 13 months |
| Backups | 35 days |

## Deletion requests
A customer asks to delete personal data. Admin removes what is not needed for tax or legal reasons within 30 days and records the request in the audit log.

## Review
Admin reviews the audit log weekly for denied access spikes and unusual refund or discount activity, and reviews this policy every year.
