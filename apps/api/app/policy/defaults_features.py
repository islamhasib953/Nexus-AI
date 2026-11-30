"""Policy entries for the customer and staff feature tools (kept apart from defaults.py)."""

CUSTOMERS = ["customer", "external_customer"]


def register(actions: dict, tool_actions: dict, rule, spec) -> None:
    actions["exchange_request"] = spec(
        "medium",
        "Customer asks to exchange a delivered item",
        [rule("confirm", roles=CUSTOMERS, note="The customer confirms before the exchange opens.")],
    )
    actions["quote_update"] = spec(
        "low",
        "Create a draft quote or record its outcome",
        [
            rule(
                "auto",
                roles=["sales", "admin"],
                note="Drafts are internal; discount caps still apply.",
            )
        ],
    )
    actions["quote_send"] = spec(
        "medium",
        "Send a quote to a customer",
        [
            rule(
                "confirm",
                roles=["sales", "admin"],
                note="The sender confirms what the customer will see.",
            )
        ],
    )
    actions["ticket_triage"] = spec(
        "low",
        "Set a ticket priority, owner or first response",
        [rule("auto", roles=["support", "admin"], note="Internal triage only.")],
    )
    actions["shipment_exception_resolve"] = spec(
        "medium",
        "Record how a shipment exception was handled (tells the customer)",
        [rule("confirm", roles=["logistics", "admin"], note="Adds a customer-visible update.")],
    )
    tool_actions.update(
        {
            "save_address": "own_data_write",
            "delete_address": "own_data_write",
            "set_preferences": "own_data_write",
            "request_exchange": "exchange_request",
            "create_quote": "quote_update",
            "set_quote_outcome": "quote_update",
            "send_quote": "quote_send",
            "triage_ticket": "ticket_triage",
            "resolve_shipment_exception": "shipment_exception_resolve",
        }
    )
