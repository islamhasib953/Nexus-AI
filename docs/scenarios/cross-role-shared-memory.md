# Cross-role scenario: one order, every role, shared state, private memory

Automated in `apps/api/tests/scenarios/test_cross_role.py` (SQLite in CI) and run on real
PostgreSQL by `scripts/pg_smoke.sh`. Unit-level rules are in `test_shared_memory.py`.

## Memory model

| Kind | Where it lives | Who sees it |
| --- | --- | --- |
| Shared business state: orders, issues, shipments, invoices | SQL tables | Every role, through its own tools. Same rows, role-specific fields (for example only finance and admin see unit cost). |
| Order case timeline (`order_case_notes`) | SQL | Staff see every entry. The customer who owns the order sees only `customer` entries. Unknown visibility values are stored as staff-only. |
| Personal memory (`user_memories`) | SQL, one row per user | Only that user (`my_memory`, `forget_my_memory`). Built only from the user's own messages. Secrets are redacted. Never used for anyone else. |
| Private uploads | Vector store scope `private:<user_id>` | Only the uploader, never staff or admin. |

## Web search (`web_search`)

- Roles: sales, support, logistics, admin. Not customers, not finance.
- Free source, no key: Wikipedia's public search API. Results must be https on an allowlisted host (`WEB_SEARCH_ALLOWED_DOMAINS` overrides).
- Query guard: no secrets, no injection phrases, no emails, order or invoice numbers, long digit strings, or customer names.
- Result guard: HTML stripped, secrets redacted, results with injection phrases or off-allowlist hosts dropped.
- Rate limits from the database: `WEB_SEARCH_PER_USER_HOUR` (default 10), `WEB_SEARCH_PER_ORG_DAY` (default 200). `WEB_SEARCH_ENABLED=0` turns it off.
- Every attempt (ok, blocked, rate limited, error, disabled) writes `web_search_log` and an audit row `web_search`.

## Steps

1. Ana (customer) uploads a private file, then chats that order NX-xxxxx arrived damaged. An issue is opened and a customer-safe timeline entry is written.
2. Support sees the open issue and the timeline, adds a staff-only note and a customer-visible note.
3. Logistics sets the shipment to `delayed` with an event. Support cannot (denied).
4. Finance opens the order view: invoices, paid amounts, refund review flag. Finance cannot web search.
5. Sales sees Ana's profile and the same order, and runs a public web search.
6. Admin audits: `case_note.add`, `shipment.update` and `web_search` are in the audit log.

## Checked

- Support, logistics, finance, sales, admin and Ana read the same order status and shipment status.
- Ana's timeline contains the replacement note and shipment event, not the staff-only note or the refund note.
- Omar cannot read Ana's order or timeline.
- No other role's `my_memory` contains Ana's message or her private file text; Ana's memory does not contain staff notes.
- Asking staff or admin about text from Ana's private file returns nothing from it.

## Not covered

Real language models (the test uses the rule-based pipeline), a production identity provider, and a live Wikipedia call (the fetcher is replaced in tests; the default backend is tested against a mocked HTTP transport).
