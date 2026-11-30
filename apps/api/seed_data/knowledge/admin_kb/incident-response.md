# Incident Response Plan (Admin only)

## Severity
| Level | Definition | Response | Update cadence |
| --- | --- | --- | --- |
| SEV1 | Confirmed leak of customer data, compromised admin account, payment fraud | Within 15 minutes | Every 1 hour |
| SEV2 | Suspected leak, repeated injection attempts, outage of the assistant | Within 1 hour | Every 4 hours |
| SEV3 | Single policy breach, misrouted ticket | Within 1 business day | Daily |

## Steps
1. Detect and report: anyone reports to admin. Admin opens an incident record.
2. Contain: disable the affected accounts, rotate exposed credentials, pause the affected tool or scope.
3. Assess: use the audit log to see who accessed what and when. Confirm which customers are affected.
4. Notify: inform the Head of Administration and the CEO for SEV1. Notify affected customers and the data protection authority within 72 hours when personal data was exposed.
5. Recover: restore service, re-index the knowledge base if a document was changed.
6. Review: a written post-incident review within 5 business days, with owners and dates for each fix.

## Common cases
- Secret pasted in chat: it is hidden automatically; the owner rotates the secret the same day.
- Prompt injection in an upload or email: treat as untrusted, flag it, do not act on it, report to admin.
- Staff member looking at data they do not need: SEV3, HR notified.

## ملخص بالعربية
مستويات الحوادث: SEV1 (تسريب مؤكد) خلال 15 دقيقة، SEV2 خلال ساعة، SEV3 خلال يوم عمل. الخطوات: بلاغ، احتواء، تقييم عبر سجل التدقيق، إخطار (72 ساعة عند تسريب بيانات شخصية)، تعافٍ، مراجعة خلال 5 أيام عمل.
