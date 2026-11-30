# Org Chart and Departments

Nexus Retail has about 420 employees (demo figures). Names below are the demo accounts used in this system.

## Structure
- Chief Executive Officer
  - Head of Sales (Samir Sales is the demo sales user)
  - Head of Finance (Farida Finance is the demo finance user)
  - Head of Customer Support (Salma Support is the demo support user)
  - Head of Logistics (Laila Logistics is the demo logistics user)
  - Head of Administration and IT (Nadia Admin is the demo admin user), with HR and Security reporting to this head

## Departments
| Department | Purpose | Typical work | Knowledge scope |
| --- | --- | --- | --- |
| Sales | Grow revenue from customers and business accounts | Quotes, discount requests, pipeline follow-up | dept_sales |
| Finance | Protect cash and accuracy | Invoices, refunds, credit notes, aging, month-end | dept_finance |
| Support | Solve customer problems | Order issues, returns, refund requests, templates | dept_support |
| Logistics | Move and hold stock | Shipments, carriers, stock, returns inspection | dept_logistics |
| Administration and IT | Run the platform and the company | Accounts, roles, knowledge base, audit, vendors, HR | admin_kb |

## Who escalates to whom
- Support escalates delays to Logistics and refunds to Finance.
- Sales asks Finance or Admin to approve a discount above the segment cap.
- Anyone who sees a data leak or suspicious request reports it to Admin immediately.

## ملخص بالعربية
الهيكل: الرئيس التنفيذي ويتبعه رؤساء المبيعات والمالية والدعم والخدمات اللوجستية والإدارة وتقنية المعلومات (وتتبعها الموارد البشرية والأمن). يصعّد الدعم التأخيرات إلى اللوجستيات والاسترداد إلى المالية، وتطلب المبيعات من المالية أو الإدارة اعتماد أي خصم فوق الحد المسموح.
