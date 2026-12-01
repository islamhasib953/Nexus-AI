"""A2A: public agent-card discovery plus the JSON-RPC task endpoint.

Discovery (cards) describes the five cooperating pipeline agents. The JSON-RPC
endpoint (tasks/send, tasks/get, tasks/cancel) is served by app/a2a over the
legacy orchestrator and is authenticated.
"""

import logging
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.a2a.contracts import JSONRPCError, JSONRPCResponse
from app.a2a.server import A2AServer
from app.agents.pipeline import AnalyzerAgent, DataAgent, GuardAgent, KnowledgeAgent, WriterAgent
from app.core.auth import Principal, require_principal
from app.persistence.database import Database

router = APIRouter(prefix="/api/v1/a2a", tags=["a2a"])
logger = logging.getLogger(__name__)
rpc_router = APIRouter(tags=["a2a"])

_AGENTS = (GuardAgent, AnalyzerAgent, DataAgent, KnowledgeAgent, WriterAgent)


@router.get("/agents")
async def list_agent_cards() -> dict[str, object]:
    items = [{**asdict(cls.card), "skills": list(cls.card.skills)} for cls in _AGENTS]
    return {"protocol": "a2a-lite", "flow": [c["agent_id"] for c in items], "items": items}


def get_db(request: Request):
    database: Database = request.app.state.database
    yield from database.sessions()


def get_a2a_server(request: Request) -> A2AServer:
    if not hasattr(request.app.state, "a2a_server"):
        request.app.state.a2a_server = A2AServer(
            orchestrator=request.app.state.orchestrator,
            pipeline=(
                None
                if request.app.state.settings.chat_engine == "legacy"
                else request.app.state.pipeline
            ),
        )
    return request.app.state.a2a_server


@rpc_router.get("/.well-known/agent.json")
def get_well_known_agent_card(
    request: Request,
    server: A2AServer = Depends(get_a2a_server),
) -> dict[str, Any]:
    return server.get_agent_card("orchestrator").model_dump()


@rpc_router.get("/api/v1/a2a/{agent_id}/.well-known/agent.json")
def get_specific_agent_card(
    agent_id: str,
    server: A2AServer = Depends(get_a2a_server),
) -> dict[str, Any]:
    try:
        return server.get_agent_card(agent_id).model_dump()
    except KeyError as err:
        raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found.") from err


@rpc_router.post("/api/v1/a2a")
def handle_a2a_rpc(
    payload: dict[str, Any],
    principal: Principal = Depends(require_principal),
    server: A2AServer = Depends(get_a2a_server),
    db: Session = Depends(get_db),
) -> JSONResponse:
    req_id = payload.get("id")
    method = payload.get("method")
    params = payload.get("params") or {}

    if not method:
        return JSONResponse(
            status_code=400,
            content=JSONRPCResponse(
                id=req_id,
                error=JSONRPCError(code=-32600, message="Invalid Request: method is required"),
            ).model_dump(),
        )

    try:
        if method == "tasks/send":
            task = server.send_task(db, principal, params)
            return JSONResponse(
                content=JSONRPCResponse(id=req_id, result=task.model_dump()).model_dump()
            )

        elif method == "tasks/get":
            task_id = params.get("id")
            if not task_id:
                return JSONResponse(
                    status_code=400,
                    content=JSONRPCResponse(
                        id=req_id,
                        error=JSONRPCError(code=-32602, message="Invalid params: 'id' is required"),
                    ).model_dump(),
                )
            task = server.get_task(db, principal, task_id)
            if not task:
                return JSONResponse(
                    status_code=404,
                    content=JSONRPCResponse(
                        id=req_id,
                        error=JSONRPCError(code=-32004, message="Task not found"),
                    ).model_dump(),
                )
            return JSONResponse(
                content=JSONRPCResponse(id=req_id, result=task.model_dump()).model_dump()
            )

        elif method == "tasks/cancel":
            task_id = params.get("id")
            if not task_id:
                return JSONResponse(
                    status_code=400,
                    content=JSONRPCResponse(
                        id=req_id,
                        error=JSONRPCError(code=-32602, message="Invalid params: 'id' is required"),
                    ).model_dump(),
                )
            task = server.cancel_task(db, principal, task_id)
            if not task:
                return JSONResponse(
                    status_code=404,
                    content=JSONRPCResponse(
                        id=req_id,
                        error=JSONRPCError(code=-32004, message="Task not found"),
                    ).model_dump(),
                )
            return JSONResponse(
                content=JSONRPCResponse(id=req_id, result=task.model_dump()).model_dump()
            )

        elif method == "tasks/sendSubscribe":
            task = server.send_task(db, principal, params)
            return JSONResponse(
                content=JSONRPCResponse(id=req_id, result=task.model_dump()).model_dump()
            )

        else:
            return JSONResponse(
                status_code=404,
                content=JSONRPCResponse(
                    id=req_id,
                    error=JSONRPCError(code=-32601, message=f"Method '{method}' not found"),
                ).model_dump(),
            )

    except ValueError as e:
        return JSONResponse(
            status_code=400,
            content=JSONRPCResponse(
                id=req_id,
                error=JSONRPCError(code=-32602, message=str(e)),
            ).model_dump(),
        )
    except Exception:
        logger.exception("A2A request failed")
        return JSONResponse(
            status_code=500,
            content=JSONRPCResponse(
                id=req_id,
                error=JSONRPCError(code=-32603, message="Internal error"),
            ).model_dump(),
        )
