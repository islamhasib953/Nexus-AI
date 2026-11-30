"""Write routes of the feature API. Each one calls `run_tool`, so the dispatcher gate applies:
a gated call answers 202 with an approval, the same as a chat tool."""

_P = "/api/v1"
_TOOL = "calls chat tool {} through run_tool, so the approval gate applies ({})"

ROUTE_ALLOWLIST_FEATURES: dict[tuple[str, str], str] = {
    ("POST", f"{_P}/me/addresses"): _TOOL.format("save_address", "own_data_write"),
    ("PATCH", f"{_P}/me/addresses/{{address_id}}"): _TOOL.format("save_address", "own_data_write"),
    ("DELETE", f"{_P}/me/addresses/{{address_id}}"): _TOOL.format(
        "delete_address", "own_data_write"
    ),
    ("PUT", f"{_P}/me/preferences"): _TOOL.format("set_preferences", "own_data_write"),
    ("POST", f"{_P}/me/returns"): _TOOL.format(
        "request_return or request_exchange", "return_request, exchange_request"
    ),
    ("POST", f"{_P}/staff/quotes"): _TOOL.format("create_quote", "quote_update"),
    ("POST", f"{_P}/staff/quotes/{{number}}/send"): _TOOL.format("send_quote", "quote_send"),
    ("POST", f"{_P}/staff/quotes/{{number}}/outcome"): _TOOL.format(
        "set_quote_outcome", "quote_update"
    ),
    ("POST", f"{_P}/staff/support/tickets/{{issue_id}}/triage"): _TOOL.format(
        "triage_ticket", "ticket_triage"
    ),
    ("POST", f"{_P}/staff/support/tickets/{{issue_id}}/status"): _TOOL.format(
        "update_issue_status", "issue_update, issue_close"
    ),
    ("POST", f"{_P}/staff/logistics/exceptions/{{order_number}}/resolve"): _TOOL.format(
        "resolve_shipment_exception", "shipment_exception_resolve"
    ),
    ("POST", f"{_P}/staff/logistics/exceptions/{{order_number}}/status"): _TOOL.format(
        "update_shipment_status", "shipment_update, shipment_exception"
    ),
    ("POST", f"{_P}/staff/finance/refunds/{{issue_id}}/decision"): _TOOL.format(
        "decide_refund", "refund_decision"
    ),
}
