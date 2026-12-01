"""REST API for the customer and staff features. Reads call the service directly. Every write goes
through `run_tool` so the approval policy decides: 202 with an approval, 403 when blocked."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.orm import Session

from app.core.auth import Principal, require_principal
from app.features import service as svc
from app.memory.tools import run_tool
from app.retail.tools import CUSTOMER_ROLES, ToolDenied, ToolError
from app.retail.tools_support import get_issue

router = APIRouter(prefix="/api/v1", tags=["features"])


def get_db(request: Request):
    yield from request.app.state.database.sessions()


def roles(*allowed: str):
    def dep(principal: Principal = Depends(require_principal)) -> Principal:
        if principal.role not in allowed:
            raise HTTPException(status_code=403, detail="Your role cannot use this page.")
        return principal

    return dep


customer = roles(*CUSTOMER_ROLES)
sales = roles("sales", "admin")
support = roles("support", "admin")
logistics = roles("logistics", "admin")
finance = roles("finance", "admin")


def call(db: Session, principal: Principal, tool: str, args: dict):
    """Run a tool as the caller. Answers 202 when the policy asks for an approval."""
    try:
        out = run_tool(db, principal, tool, args)
        db.commit()
    except ToolDenied as exc:
        db.commit()
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ToolError as exc:
        db.commit()
        text = str(exc)
        status = (
            403
            if text.startswith("Blocked by policy")
            else 404
            if "not found" in text.lower()
            else 422
        )
        raise HTTPException(status_code=status, detail=str(exc)) from exc
    if isinstance(out, dict) and out.get("status") == "approval_required":
        return JSONResponse(status_code=202, content=out)
    return out


def read(fn, *a):
    try:
        return fn(*a)
    except ToolError as exc:
        raise HTTPException(
            status_code=404
            if ("not found" in str(exc).lower() or "unknown" in str(exc).lower())
            else 422,
            detail=str(exc),
        ) from exc


# ---- customer ------------------------------------------------------------------------------------


@router.get("/me/orders")
def my_orders(p: Principal = Depends(customer), db: Session = Depends(get_db)):
    return {"orders": read(svc.my_orders, db, p)}


@router.get("/me/orders/{order_number}/tracking")
def tracking(order_number: str, p: Principal = Depends(customer), db: Session = Depends(get_db)):
    return read(svc.order_tracking, db, p, order_number)


@router.get("/me/addresses")
def addresses(p: Principal = Depends(customer), db: Session = Depends(get_db)):
    return {"addresses": read(svc.list_addresses, db, p)}


class AddressBody(BaseModel):
    label: str = Field(min_length=1, max_length=40)
    recipient: str = Field(min_length=1, max_length=160)
    line1: str = Field(min_length=1, max_length=200)
    line2: str = Field(default="", max_length=200)
    city: str = Field(min_length=1, max_length=80)
    governorate: str = Field(default="", max_length=80)
    postal_code: str = Field(default="", max_length=20)
    phone: str = Field(default="", max_length=40)
    is_default: bool = False


class AddressPatch(BaseModel):
    label: str | None = Field(default=None, max_length=40)
    recipient: str | None = Field(default=None, max_length=160)
    line1: str | None = Field(default=None, max_length=200)
    line2: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=80)
    governorate: str | None = Field(default=None, max_length=80)
    postal_code: str | None = Field(default=None, max_length=20)
    phone: str | None = Field(default=None, max_length=40)
    is_default: bool | None = None


@router.post("/me/addresses")
def add_address(body: AddressBody, p: Principal = Depends(customer), db: Session = Depends(get_db)):
    return call(db, p, "save_address", body.model_dump())


@router.patch("/me/addresses/{address_id}")
def edit_address(
    address_id: str,
    body: AddressPatch,
    p: Principal = Depends(customer),
    db: Session = Depends(get_db),
):
    return call(db, p, "save_address", {"id": address_id, **body.model_dump(exclude_none=True)})


@router.delete("/me/addresses/{address_id}")
def remove_address(
    address_id: str, p: Principal = Depends(customer), db: Session = Depends(get_db)
):
    return call(db, p, "delete_address", {"id": address_id})


@router.get("/me/preferences")
def preferences(p: Principal = Depends(customer), db: Session = Depends(get_db)):
    return {"preferences": read(svc.get_preferences, db, p)}


class PreferenceBody(BaseModel):
    language: str | None = None
    currency: str | None = None
    contact_channel: str | None = None
    delivery_window: str | None = None
    notify_orders: bool | None = None
    marketing: bool | None = None


@router.put("/me/preferences")
def put_preferences(
    body: PreferenceBody, p: Principal = Depends(customer), db: Session = Depends(get_db)
):
    return call(db, p, "set_preferences", body.model_dump(exclude_none=True))


@router.get("/me/returns")
def returns(p: Principal = Depends(customer), db: Session = Depends(get_db)):
    return {"cases": read(svc.my_cases, db, p)}


class ReturnBody(BaseModel):
    order_number: str = Field(min_length=3, max_length=32)
    kind: str = Field(default="return", pattern="^(return|exchange)$")
    reason: str = Field(min_length=1, max_length=500)
    condition: str = "unopened"
    sku: str = ""
    exchange_sku: str = ""


@router.post("/me/returns")
def open_return(body: ReturnBody, p: Principal = Depends(customer), db: Session = Depends(get_db)):
    args = body.model_dump(exclude={"kind"})
    if body.kind == "exchange":
        read(svc.check_exchange, db, args)
        return call(db, p, "request_exchange", args)
    args.pop("exchange_sku")
    return call(db, p, "request_return", args)


# ---- products (any signed-in role) ---------------------------------------------------------------


@router.get("/products")
def products(q: str = "", _: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    return {"products": svc.list_products(db, q)}


@router.get("/products/compare")
def compare(
    skus: str = Query(min_length=3),
    _: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    return read(svc.compare_products, db, skus.split(","))


# ---- sales ---------------------------------------------------------------------------------------


@router.get("/staff/quotes")
def quotes(p: Principal = Depends(sales), db: Session = Depends(get_db)):
    return svc.quote_pipeline(db)


class QuoteBody(BaseModel):
    customer: str = Field(min_length=2, max_length=160)
    items: list[dict] = Field(min_length=1, max_length=30)
    discount_pct: float = Field(default=0, ge=0, le=100)
    notes: str = Field(default="", max_length=400)


@router.post("/staff/quotes")
def new_quote(body: QuoteBody, p: Principal = Depends(sales), db: Session = Depends(get_db)):
    return call(db, p, "create_quote", body.model_dump())


@router.post("/staff/quotes/{number}/send")
def quote_send(number: str, p: Principal = Depends(sales), db: Session = Depends(get_db)):
    return call(db, p, "send_quote", {"number": number})


class OutcomeBody(BaseModel):
    outcome: str = Field(pattern="^(accepted|declined)$")


@router.post("/staff/quotes/{number}/outcome")
def quote_outcome(
    number: str, body: OutcomeBody, p: Principal = Depends(sales), db: Session = Depends(get_db)
):
    return call(db, p, "set_quote_outcome", {"number": number, "outcome": body.outcome})


# ---- support -------------------------------------------------------------------------------------


@router.get("/staff/support/queue")
def queue(p: Principal = Depends(support), db: Session = Depends(get_db)):
    return svc.support_queue(db, p)


class TriageBody(BaseModel):
    priority: str | None = Field(default=None, pattern="^P[1-4]$")
    assign_to_me: bool = False
    first_response: bool = False


@router.post("/staff/support/tickets/{issue_id}/triage")
def triage(
    issue_id: str, body: TriageBody, p: Principal = Depends(support), db: Session = Depends(get_db)
):
    return call(
        db, p, "triage_ticket", {"issue_id": issue_id, **body.model_dump(exclude_none=True)}
    )


class StatusBody(BaseModel):
    status: str = Field(min_length=3, max_length=24)
    customer_message: str = Field(default="", max_length=1000)
    note: str = Field(default="", max_length=1000)


@router.post("/staff/support/tickets/{issue_id}/status")
def ticket_status(
    issue_id: str, body: StatusBody, p: Principal = Depends(support), db: Session = Depends(get_db)
):
    try:  # an unknown ticket is a plain 404, never an approval request
        get_issue(db, p, issue_id)
    except ToolDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ToolError as exc:
        raise HTTPException(status_code=404, detail="Issue not found.") from exc
    return call(db, p, "update_issue_status", {"issue_id": issue_id, **body.model_dump()})


# ---- logistics -----------------------------------------------------------------------------------


@router.get("/staff/logistics/exceptions")
def exceptions(p: Principal = Depends(logistics), db: Session = Depends(get_db)):
    return svc.shipment_exceptions(db)


class ResolveBody(BaseModel):
    resolution: str = Field(pattern="^(reship|hold_at_hub|contact_customer|claim_carrier)$")
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


@router.post("/staff/logistics/exceptions/{order_number}/resolve")
def resolve(
    order_number: str,
    body: ResolveBody,
    p: Principal = Depends(logistics),
    db: Session = Depends(get_db),
):
    return call(
        db, p, "resolve_shipment_exception", {"order_number": order_number, **body.model_dump()}
    )


class ShipStatusBody(BaseModel):
    status: str
    reason: str = Field(default="", max_length=300)
    new_eta: str = ""


@router.post("/staff/logistics/exceptions/{order_number}/status")
def ship_status(
    order_number: str,
    body: ShipStatusBody,
    p: Principal = Depends(logistics),
    db: Session = Depends(get_db),
):
    args = {k: v for k, v in body.model_dump().items() if v}
    return call(db, p, "update_shipment_status", {"order_number": order_number, **args})


# ---- finance -------------------------------------------------------------------------------------


@router.get("/staff/finance/queue")
def fin_queue(p: Principal = Depends(finance), db: Session = Depends(get_db)):
    return svc.finance_queue(db)


class DecisionBody(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    note: str = Field(default="", max_length=500)


@router.post("/staff/finance/refunds/{issue_id}/decision")
def refund_decision(
    issue_id: str,
    body: DecisionBody,
    p: Principal = Depends(finance),
    db: Session = Depends(get_db),
):
    return call(db, p, "decide_refund", {"issue_id": issue_id, **body.model_dump()})
