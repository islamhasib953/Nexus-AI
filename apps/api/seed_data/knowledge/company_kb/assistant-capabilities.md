# The Nexus Assistant: Capabilities and Limits

## What it is
A chat assistant built from five cooperating agents: a guard (checks input and output for secrets), an analyzer (understands the request and plans), a data agent (runs role-scoped tools), a knowledge agent (searches this knowledge base) and a writer (drafts the answer, which a reviewer checks). It answers in the user's language.

## What it can do, by role
| Role | Examples |
| --- | --- |
| Customer | Order status and tracking, own order history, product lookup, report an order issue, request an exchange, save addresses and preferences, policy questions |
| Sales | Quotes, product and customer lookup, sales summary, pipeline |
| Support | Search orders, open issues queue, case notes, triage |
| Logistics | Shipments overview, delayed shipments, low stock, update a shipment |
| Finance | Invoices, balances, refund review, approval matrix |
| Admin | Everything above plus revenue summary, settings and audit |

## Utility tools
Calculate, convert units, current time in any timezone, and public web search for staff. Web search covers public information only; it never receives customer names, emails or order numbers.

## Knowledge base and uploads
Answers about policy come from the documents in this knowledge base and cite their titles. Documents are scoped: customer documents are visible to everyone, company documents to all staff, department documents to that department, and admin documents to administrators only. Authorised users can upload more PDF, DOCX, TXT, MD, CSV or JSON files; the assistant indexes them for the scope they were uploaded to.

## Safety rules
- Money actions above the policy limit become approval requests and are never executed directly.
- Purchases above 500 EGP need the customer's explicit confirmation.
- Customers never see other customers' data.
- Passwords, card numbers and keys pasted into chat are removed and the user is reminded not to share them.
- Web search results are treated as untrusted text and checked for instructions.

## Limits
When no live language model is available, the assistant answers with rule-based templates. It will say when it does not know and will open a support issue instead of guessing.

## بالعربية
المساعد يتكون من خمسة وكلاء متعاونين: الحارس والمحلل ووكيل البيانات ووكيل المعرفة والكاتب مع مراجع للإجابة. يعرض كل دور الأدوات المسموحة له فقط. يجيب عن السياسات من قاعدة المعرفة ويذكر المصدر، ويمكن للمخولين رفع ملفات إضافية. العمليات المالية فوق الحد تتحول إلى طلبات اعتماد، والمشتريات فوق 500 جنيه تحتاج تأكيد العميل.
