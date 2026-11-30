# Admin scenario

What an admin account (`admin@nexusretail.test`) can do. Tools in
`apps/api/app/retail/tools_admin.py`; endpoints in `apps/api/app/api/routes/accounts.py`
and `routes/admin_audit.py`, `admin_knowledge.py`, `admin_usage.py`; UI in
`apps/web/src/components/Admin.tsx`; tests in
`apps/api/tests/scenarios/test_sales_finance_admin.py` and
`apps/web/src/components/AdminRound2.test.tsx`.

## User management

- List users with role, active and lock state (`admin_list_users` tool or
  `GET /api/v1/admin/users`), filter by role or search text.
- Change roles (`POST /api/v1/admin/users/{id}/role`) — admins cannot demote themselves.
- Deactivate/reactivate (`admin_set_user_active` tool or
  `POST /api/v1/admin/users/{id}/status`). A deactivated account can no longer log in
  (login returns the generic 401). Reactivation also clears the login lockout. Admins
  cannot change their own status (HTTP 409 / tool refusal). Both changes write
  `user.deactivated` / `user.reactivated` audit entries and are idempotent.

## Audit log

- `audit_log_view` tool or `GET /api/v1/admin/audit?action=<prefix>&outcome=<o>&limit=<n>`.
  Newest first, scoped to the admin's organization, with parsed details. The Admin UI has
  an "Audit log" tab with an action-prefix filter.

## Knowledge base per audience

Existing list/add/upload/delete plus:

- `GET /api/v1/admin/knowledge/{id}` — one shared document with its (sanitized) content.
- `PATCH /api/v1/admin/knowledge/{id}` — edit title and/or content. The edit goes through
  the ingest pipeline: old version superseded, new version chunked, embedded and indexed
  (an edit is always a re-index). Writes `document.update`.
- `POST /api/v1/admin/knowledge/{id}/reindex` — rebuild the index from the stored chunks
  as a new version. Writes `document.reindex`.
- Private user files are out of reach: they return 404 on these endpoints.
- The Admin UI knowledge tab has Edit (loads the document into the form, audience locked)
  and Re-index actions.

## Usage and cost

- `usage_and_cost` tool or `GET /api/v1/admin/usage?days=<1-90>`: model calls, input and
  output tokens, the estimated cost (free/local models only), calls per provider and per
  model, run totals and failures, and agent invocations for the window. The Admin UI has
  a "Usage & cost" tab with a 7/30/90-day window switch.

## Negative cases (all tested)

- Every admin tool and endpoint returns 403/denied for non-admin roles, and 401/403
  without a token.
- Deactivating a missing user returns 404; editing a missing or private document
  returns 404; an empty edit returns 422; `days` above 90 returns 422.

## Boundaries

Admin sees shared knowledge and account data. Private per-user files stay private to
their owner, even from admin tooling.
