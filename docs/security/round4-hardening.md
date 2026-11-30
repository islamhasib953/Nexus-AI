# Round 4 hardening: HTTP abuse controls, idempotency and the QA pass

Last run: 2026-11-30. Everything below was executed in this workspace (SQLite, mock model,
hash embeddings). Docker and PostgreSQL were not available, so neither was re-tested here.

## What was added

| Concern | Where | Behaviour |
| --- | --- | --- |
| Rate limits | `app/core/http_limits.py` | Token bucket per caller per class. 429 with an error envelope, `Retry-After`, `X-RateLimit-*` headers. |
| Request body cap | `app/core/http_limits.py` | A write with `Content-Length` above `MAX_REQUEST_BYTES` (default 12 MB) is refused with 413 before the body is read. |
| Idempotency | `app/core/idempotency.py` | `Idempotency-Key` on a write: the second identical request replays the stored response (`Idempotent-Replay: true`) instead of running twice. A duplicate that arrives while the first is running answers 409. |
| Bilingual errors | both modules | The new error codes answer in Arabic when `Accept-Language` starts with `ar`, English otherwise. |
| Error envelope safety | `app/main.py` | Validation errors that carry bytes or exception objects are normalised, so a malformed body is a 422 envelope instead of a 500. |
| Gate target check | `app/policy/rest_actions.py` | A gated account or knowledge route refuses a target outside the caller's organization before any approval exists (404). A non-object JSON body is refused with 422 instead of skipping the gate. |
| Cross-org admin reads | `app/api/routes/accounts.py` | `GET /api/v1/admin/users` lists only the admin's organization; role and status changes on another organization's user answer 404. |

### Rate limit classes

| Class | Matches | Setting | Default |
| --- | --- | --- | --- |
| `auth` | `POST /auth/login`, `/auth/register`, `/auth/dev/session` | `RATE_LIMIT_AUTH_PER_MINUTE` | 20 |
| `chat_run` | `POST /conversations/{id}/runs` | `RATE_LIMIT_RUNS_PER_MINUTE` | 60 |
| `upload` | `POST /knowledge/upload`, `POST /admin/knowledge/upload` | `RATE_LIMIT_UPLOADS_PER_MINUTE` | 30 |
| `approval_decision` | `POST /approvals/{id}/approve`, `/decline`, `/confirm` | `RATE_LIMIT_APPROVALS_PER_MINUTE` | 60 |
| `default` | every other path | `RATE_LIMIT_PER_MINUTE` | 600 |

`GET /api/v1/health/*` is never throttled, so a probe keeps working while a caller is being
slowed down. `HTTP_RATE_LIMIT_ENABLED=false` turns the limiter off for a trusted environment.

The caller is identified by a hash of its bearer token, so two people behind one office IP do
not share a bucket, and anonymous requests fall back to the client address.
`X-Forwarded-For` is ignored unless `TRUST_PROXY_HEADERS=true`, so a spoofed header cannot buy
a fresh bucket.

## Idempotency details

- Header format: 8 to 160 characters from `A-Z a-z 0-9 . _ : -`. Anything else is a 400
  `invalid_idempotency_key` and nothing is created.
- The key is scoped to caller + method + path, so the same key on two routes is two requests.
- Only 2xx JSON responses are remembered (15 minutes by default). A failed request is never
  replayed: a client that fixes its payload and retries with the same key gets the new result
  rather than the old error. 204s and non-JSON responses pass through untouched.
- Anonymous writes (login, register) are never replayed.
- `IDEMPOTENCY_ENABLED=false` turns it off.

## Bugs found by this pass and fixed

1. A request whose body was not JSON (`Content-Type: text/plain`, or a malformed body) made the
   validation error handler serialise bytes and raise, so the client saw a 500 instead of a 422.
   `app/main.py` now normalises error details.
2. `GET /api/v1/admin/users` returned every account in the database, including other
   organizations. Now filtered by `organization_id`.
3. An admin could create a role-change or status-change approval for a user in another
   organization (202, then a failed execution). The gate now resolves the target first and
   answers 404, so the route cannot even reveal that the account exists.
4. `enforce_policy` returned early for a non-object JSON body, leaving the route to validate it
   alone. It is now a 422 refusal, so a gated route always sees the same object the gate
   inspected.

## Tests

`apps/api/tests/hardening/` (66 tests, all passing):

| File | Covers |
| --- | --- |
| `test_rate_limit.py` | login and register throttling, per-caller buckets, spoofed `X-Forwarded-For`, health exemption, run throttling before a run row exists, upload bucket, Arabic/English messages, request id on the 429, switch-off |
| `test_idempotency.py` | retried create and double-submitted chat message, per-caller and per-route keys, malformed keys, no replay of failures or 204s, anonymous writes, in-flight 409, store TTL |
| `test_flow_errors.py` | 404/405/413/422 envelopes, malformed JSON, unsupported content type, 500 with no internals, Arabic round-trip (chat and knowledge), bidi override stored as data, request id echo, preflight creates no approval |
| `test_approval_bypass.py` | wrong person decides, cross-org approval, tampered stored payload, client body cannot change what runs, expiry, replay without a second purchase, deny rule, reserved action types, legacy tool route, non-object body, repeated gate calls reuse one approval |
| `test_org_isolation.py` | conversations, runs, private documents, search, admin reads, operations metrics, role changes, approval ids across organizations |
| `test_route_policy_wiring.py` | every gated route stops with 202 and leaves the effect untouched; every write route is gated or allowlisted; roles outside the table entry get 403 with no approval |
| `test_latency.py` | p95 budgets for health, login, conversation list/create, run create and a mock chat turn |

`tests/policy/test_registry.py` is unchanged and still enforced: a write tool or write route
without a policy entry fails the suite.

## Load and latency

`apps/api/scripts/hardening_load.py` runs in-process against a temporary SQLite database with
the mock model:

```
uv run python scripts/hardening_load.py --requests 100 --workers 6
```

Result (600 requests, 6 workers per endpoint, this machine):

| Path | n | p50 | p95 | p99 | max | statuses |
| --- | --- | --- | --- | --- | --- | --- |
| GET /api/v1/health/live | 120 | 54.9 | 66.0 | 139.8 | 141.3 | 200 |
| GET /api/v1/conversations | 120 | 96.2 | 168.6 | 174.5 | 175.7 | 200 |
| POST /api/v1/conversations | 120 | 107.8 | 182.0 | 197.8 | 200.0 | 201 |
| POST /api/v1/conversations/{id}/runs | 120 | 108.4 | 187.3 | 194.2 | 197.1 | 202 |
| GET /api/v1/approvals | 120 | 89.0 | 160.5 | 172.4 | 176.6 | 200 |

No 5xx under load. With the default limits the run endpoint also answered 429 once the bucket
was empty, which is the limiter doing its job; the report runs with high limits so it measures
latency rather than throttling, and `--rate-limit-report` prints the throttling behaviour
separately (login: 401, 401, 429, 429, 429 at 3/min; authenticated reads: five 200s then 429s;
health stays 200; `Retry-After` present).

## Known limits

- The counters and the idempotency store are **per process**. Several workers each keep their
  own, so a shared ceiling needs the same caps at the load balancer, or a Redis-backed store.
  A restart forgets recent keys.
- The limiter keys an authenticated caller by its token, so signing in again gives a new bucket;
  the `auth` class is what bounds that loop.
- The injection detector is still a phrase list. Rate limits and the gate bound abuse; they do
  not make novel wording safe. Tool permissions and scoped retrieval remain the real boundary.
- Latency numbers come from in-process SQLite on this machine. They show the shape of the
  application, not a production Postgres deployment.
- The legacy `/api/v1/tools/execute` route keeps its own approval engine and is reachable only
  for a role that cannot be assigned.
