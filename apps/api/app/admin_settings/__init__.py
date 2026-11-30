"""Admin-editable agent/model settings and approval notifications.

Contract for the agents worker (read-only use):

    from app.admin_settings.service import get_agent_setting
    s = get_agent_setting(db, organization_id, "writer")   # AgentSetting dataclass or None

`model_id` is a registry id (app.llm.registry) or "" for automatic routing. `enabled=False` means
the agent role should be skipped or answered by its rule-based fallback. `temperature` and
`max_tokens` are optional hints (None = agent default). A missing row means "no override".
"""
