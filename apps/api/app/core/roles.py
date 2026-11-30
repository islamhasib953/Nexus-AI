"""Role and department model shared by auth, tools, RAG and the admin page."""

CUSTOMER = "customer"
ADMIN = "admin"
DEPARTMENTS = ("sales", "finance", "support", "logistics")
ASSIGNABLE_ROLES = (CUSTOMER, *DEPARTMENTS, ADMIN)
STAFF_ROLES = frozenset({*DEPARTMENTS, ADMIN, "internal_member"})


def workspace_for_role(role: str) -> str:
    return "customer" if role in {CUSTOMER, "external_customer"} else "internal"


def is_department(role: str) -> bool:
    return role in DEPARTMENTS


def knowledge_scopes_for(role: str, user_id: str) -> list[str]:
    """Vector-store scopes a principal may retrieve from (private files are always own-only)."""
    scopes = [f"private:{user_id}"]
    if role in {CUSTOMER, "external_customer"}:
        scopes.append("customer_kb")
    elif role in DEPARTMENTS:
        scopes.append(f"dept:{role}")
        scopes.append("company_kb")
    elif role == ADMIN:
        scopes.append("company_kb")
        scopes.append(
            "admin_kb"
        )  # admin-only collection: access control, incident response, audit, vendors
    return scopes
