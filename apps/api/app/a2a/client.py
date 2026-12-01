import uuid
from typing import Any
from urllib.parse import urlparse

import httpx

from app.a2a.contracts import (
    A2ATask,
    AgentCard,
    JSONRPCRequest,
    JSONRPCResponse,
)


class A2AClientError(RuntimeError):
    """Raised when an A2A remote client call fails."""


class A2AClientGateway:
    def __init__(
        self,
        allowed_endpoints: frozenset[str] = frozenset(),
        timeout_seconds: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.allowed_endpoints = allowed_endpoints
        self.timeout_seconds = timeout_seconds
        self._client = client

    def _validate_endpoint(self, endpoint: str) -> None:
        parsed = urlparse(endpoint)
        if parsed.scheme not in ("http", "https"):
            raise A2AClientError("Invalid endpoint URL scheme.")
        if self.allowed_endpoints and parsed.netloc not in self.allowed_endpoints:
            raise A2AClientError(
                f"Endpoint {parsed.netloc} is not in the allowed A2A endpoints list."
            )

    def fetch_agent_card(self, base_url: str) -> AgentCard:
        url = f"{base_url.rstrip('/')}/.well-known/agent.json"
        self._validate_endpoint(url)
        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=self.timeout_seconds)
        try:
            resp = client.get(url)
            resp.raise_for_status()
            data = resp.json()
            return AgentCard(**data)
        except Exception as e:
            raise A2AClientError(f"Failed to fetch Agent Card from {url}: {e}") from e
        finally:
            if owns_client:
                client.close()

    def send_task(
        self,
        endpoint: str,
        auth_token: str,
        prompt: str,
        task_id: str | None = None,
        context_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> A2ATask:
        self._validate_endpoint(endpoint)
        task_id = task_id or str(uuid.uuid4())
        context_id = context_id or str(uuid.uuid4())

        payload = JSONRPCRequest(
            id=task_id,
            method="tasks/send",
            params={
                "id": task_id,
                "context_id": context_id,
                "message": {
                    "role": "user",
                    "parts": [{"mode": "text", "content": prompt}],
                },
                "metadata": metadata or {},
            },
        )

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {auth_token}",
        }

        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=self.timeout_seconds)
        try:
            resp = client.post(endpoint, json=payload.model_dump(), headers=headers)
            resp.raise_for_status()
            rpc_resp = JSONRPCResponse(**resp.json())
            if rpc_resp.error:
                raise A2AClientError(f"A2A Remote error: {rpc_resp.error.message}")
            if not rpc_resp.result:
                raise A2AClientError("A2A Remote returned empty result")
            return A2ATask(**rpc_resp.result)
        except Exception as e:
            raise A2AClientError(f"Failed to send A2A task to {endpoint}: {e}") from e
        finally:
            if owns_client:
                client.close()

    def get_task(
        self,
        endpoint: str,
        auth_token: str,
        task_id: str,
    ) -> A2ATask:
        self._validate_endpoint(endpoint)
        payload = JSONRPCRequest(
            id=str(uuid.uuid4()),
            method="tasks/get",
            params={"id": task_id},
        )
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {auth_token}",
        }
        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=self.timeout_seconds)
        try:
            resp = client.post(endpoint, json=payload.model_dump(), headers=headers)
            resp.raise_for_status()
            rpc_resp = JSONRPCResponse(**resp.json())
            if rpc_resp.error:
                raise A2AClientError(f"A2A Remote error: {rpc_resp.error.message}")
            return A2ATask(**rpc_resp.result)
        except Exception as e:
            raise A2AClientError(f"Failed to get A2A task {task_id} from {endpoint}: {e}") from e
        finally:
            if owns_client:
                client.close()

    def cancel_task(
        self,
        endpoint: str,
        auth_token: str,
        task_id: str,
    ) -> A2ATask:
        self._validate_endpoint(endpoint)
        payload = JSONRPCRequest(
            id=str(uuid.uuid4()),
            method="tasks/cancel",
            params={"id": task_id},
        )
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {auth_token}",
        }
        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=self.timeout_seconds)
        try:
            resp = client.post(endpoint, json=payload.model_dump(), headers=headers)
            resp.raise_for_status()
            rpc_resp = JSONRPCResponse(**resp.json())
            if rpc_resp.error:
                raise A2AClientError(f"A2A Remote error: {rpc_resp.error.message}")
            return A2ATask(**rpc_resp.result)
        except Exception as e:
            raise A2AClientError(f"Failed to cancel A2A task {task_id} from {endpoint}: {e}") from e
        finally:
            if owns_client:
                client.close()
