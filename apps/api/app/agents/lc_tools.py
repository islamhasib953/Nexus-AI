"""LangChain view of the role-scoped tools.

Each business or MCP-backed tool is wrapped as a LangChain `StructuredTool`. The wrapper calls the
same `run_tool` dispatcher (role check, approval policy, scrubbing, audit), so nothing about
authorization changes; it only makes every tool call a LangChain run that LangSmith can trace.
"""

from typing import Any

from langchain_core.tools import StructuredTool
from pydantic import create_model
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.memory.tools import all_tools, run_tool, tools_for


def build_langchain_tool(db: Session, principal: Principal, name: str) -> StructuredTool:
    spec = all_tools()[name]
    fields: dict[str, Any] = {key: (Any, None) for key in spec.params}
    schema = create_model(f"{name}_args", **fields)  # type: ignore[call-overload]

    def _call(**kwargs: Any) -> dict:
        return run_tool(db, principal, name, {k: v for k, v in kwargs.items() if v is not None})

    return StructuredTool.from_function(
        func=_call,
        name=name,
        description=spec.description,
        args_schema=schema,
    )


def langchain_tools_for(db: Session, principal: Principal) -> list[StructuredTool]:
    return [build_langchain_tool(db, principal, t.name) for t in tools_for(principal.role)]
