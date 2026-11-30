# Admin features (round 4)

## Agent settings contract (for the agents worker)

Table `agent_settings` (migration `0016_admin_settings`), one row per organization and agent role.
Read it only through the service:

```python
from app.admin_settings.service import get_agent_setting
s = get_agent_setting(db, principal.organization_id, "writer")  # AgentSetting | None
# s.model_id     registry id (app.llm.registry) or "" = automatic routing
# s.enabled      False = skip the agent or use its rule-based fallback (the guard cannot be disabled)
# s.temperature  float 0..2 or None (agent default)
# s.max_tokens   int 16..32768 or None
```

No row means no override. Roles shipped in the UI: guard, analyzer, data, knowledge, writer. Other roles
(`^[a-z][a-z0-9_]{1,59}$`) are stored and listed too, so new agent roles need no schema change. Only free models
(`paid=False` in the registry) are accepted.

## Routes

- `GET /api/v1/admin/agent-settings` (admin): agents, free model list, email stub flag.
- `PUT /api/v1/admin/agent-settings` (admin): policy action `admin_settings_edit` (confirm). Invalid input is
  rejected with 422 before an approval is created. Audited as `agent_settings.updated`.
- `GET /api/v1/notifications`, `POST /api/v1/notifications/read` (any signed-in user).
- `GET /api/v1/admin/users?q=&role=&is_active=` adds `summary`, `created_at`, `locked`.
- `GET /api/v1/admin/audit` adds `q`, `actor`, `offset`, `total`.
- `GET /api/v1/admin/usage` adds `by_agent` and `daily`.
