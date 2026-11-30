# Nexus Retail company knowledge package

Realistic documents for Nexus Retail, an Egyptian omnichannel electronics and home-appliance retailer
(HQ Cairo, base currency EGP, staff accounts at `@nexusretail.test`). Every document exists as Markdown
(source) and a rendered PDF. `seed_demo` ingests all of them into the knowledge base, scoped by audience.

Location: `apps/api/seed_data/knowledge/<folder>/<name>.md|.pdf`, listed in `apps/api/seed_data/knowledge/manifest.yaml`
(file, source, title, scope, language, version).

## Audience map

| Role | Can retrieve |
| --- | --- |
| customer | `customer_kb` only |
| sales | `company_kb` + `dept_sales` |
| finance | `company_kb` + `dept_finance` |
| support | `company_kb` + `dept_support` |
| logistics | `company_kb` + `dept_logistics` |
| admin | `company_kb` + `admin_kb` (admin only) |

Private uploads are visible only to their owner. Customers never see employee, finance or security documents.

## Documents

### customer_kb (15)

- Company Profile And Mission (en+ar): `customer_kb/company-profile-and-mission.md`
- Exchange Policy (en+ar): `customer_kb/exchange-policy.md`
- Frequently Asked Questions (en+ar): `customer_kb/faqs.md`
- How To Use The Assistant (en+ar): `customer_kb/how-to-use-the-assistant.md`
- Loyalty And Discounts (en+ar): `customer_kb/loyalty-and-discounts.md`
- Order Lifecycle And Statuses (en): `customer_kb/order-lifecycle-and-statuses.md`
- Policies Arabic (ar): `customer_kb/policies-arabic.md`
- Privacy And Data Protection (en+ar): `customer_kb/privacy-and-data-protection.md`
- Product Catalogue And Pricing (en+ar): `customer_kb/product-catalogue-and-pricing.md`
- Product Guide And Care (en): `customer_kb/product-guide-and-care.md`
- Purchase And Payment Policy (en+ar): `customer_kb/purchase-and-payment-policy.md`
- Returns And Refunds (en+ar): `customer_kb/returns-and-refunds.md`
- Shipping And Delivery (en+ar): `customer_kb/shipping-and-delivery.md`
- Terms Of Use (en+ar): `customer_kb/terms-of-use.md`
- Warranty Policy (en+ar): `customer_kb/warranty-policy.md`

### company_kb (7)

- Code Of Conduct (en+ar): `company_kb/code-of-conduct.md`
- Company Overview (en+ar): `company_kb/company-overview.md`
- Employee Handbook (en+ar): `company_kb/employee-handbook.md`
- HR Leave Attendance And Benefits (en+ar): `company_kb/hr-leave-attendance-benefits.md`
- Org Chart And Departments (en+ar): `company_kb/org-chart-and-departments.md`
- Security And Data Handling Policy (en+ar): `company_kb/security-and-data-handling-policy.md`
- Staff Roles And Escalations (en): `company_kb/staff-roles-and-escalations.md`

### dept_sales (2)

- Quote And Discount Guide (en): `dept_sales/quote-and-discount-guide.md`
- Sales Playbook (en): `dept_sales/sales-playbook.md`

### dept_finance (4)

- Finance Approval Matrix And Discount Authority (en): `dept_finance/finance-approval-matrix.md`
- Finance Policy (en): `dept_finance/finance-policy.md`
- Month End Procedures (en+ar): `dept_finance/month-end-procedures.md`
- Refunds And Credit Notes (en): `dept_finance/refunds-and-credit-notes.md`

### dept_support (5)

- Issue Workflow And Statuses (en): `dept_support/issue-workflow-and-statuses.md`
- Refund And Escalation Matrix (en): `dept_support/refund-and-escalation-matrix.md`
- Response Templates (en+ar): `dept_support/response-templates.md`
- Support Handbook (en+ar): `dept_support/support-handbook.md`
- Support SLAs And Templates (en+ar): `dept_support/support-sla-and-templates.md`

### dept_logistics (6)

- Delay And Exception Handling (en): `dept_logistics/delay-and-exception-handling.md`
- Logistics Ops (en): `dept_logistics/logistics-ops.md`
- Logistics SOPs (en+ar): `dept_logistics/logistics-sops.md`
- Returns Inspection Checklist (en): `dept_logistics/returns-inspection-checklist.md`
- Shipment Status Playbook (en): `dept_logistics/shipment-status-playbook.md`
- Stock And Reorder Procedure (en): `dept_logistics/stock-and-reorder-procedure.md`

### admin_kb (4)

- Access Control And Role Policy (en): `admin_kb/access-control-and-role-policy.md`
- Audit And Retention Policy (en): `admin_kb/audit-and-retention-policy.md`
- Incident Response (en+ar): `admin_kb/incident-response.md`
- Vendor List And Contracts Summary (en): `admin_kb/vendor-list-and-contracts.md`

## Policy numbers (EGP, no currency conversion)

Purchase confirmation above 500 EGP. Fast-track refund up to 1,500 EGP. Return shipping 99 EGP. Refunds above 5,000 EGP need finance or admin approval; discounts above 15% need admin approval (see `app/policy/defaults.py`).
Discount caps 10% / 15% / 20% (standard / premium / business). Shipping fees 49 / 69 / 89 / 129 EGP by zone.
`tests/company/test_consistency.py` checks these against the seed data and the policy code, so a change in one place fails the test until the docs follow.

## Rebuild the PDFs

```
pip install pyyaml reportlab pypdf python-bidi   # plus pandoc and google-chrome on PATH
python scripts/build_company_docs.py
```

Markdown is converted to HTML and printed to PDF with headless Chrome (ligatures off so text extracts cleanly).
Arabic is rendered right to left, and an invisible logical-order text layer is added so extraction returns readable Arabic.

## Seed

`python apps/api/scripts/seed_demo.py` (or the demo seed in the app) ingests every manifest entry through the real extract path
(PDF preferred, Markdown fallback). It is idempotent by scope and title. A database seeded earlier keeps its old document
titles; reset it or delete the old documents to pick up renamed ones.

## How an admin adds more documents

1. In the app: Knowledge admin upload (admin API `POST /api/v1/knowledge/...`) with scope `customer_kb`, `company_kb`, `dept:<name>` or `admin_kb`.
2. For the shipped package: add `name.md` under the scope folder, add a manifest entry, run the build script, re-run the seed, and add a retrieval check in `tests/company`.

## Tests

`cd apps/api && uv run pytest tests/company`. Retrieval tests use hash embeddings (the test default); the queries use each document's own words.
