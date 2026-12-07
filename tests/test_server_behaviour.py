"""Server and client behaviour that changed in a2a-sdk 1.2 to 1.4, against a real server."""

import asyncio
import contextlib
import json
import logging
import uuid

import httpx
import pytest
from a2a.client.errors import AgentCardResolutionError
from a2a.server.agent_execution.agent_executor import AgentExecutor
from a2a.types.a2a_pb2 import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentSkill,
    Task,
    TaskState,
    TaskStatus,
)
from a2a.utils.constants import TransportProtocol

from kynomesh import server as kynomesh_server
from kynomesh.client import _topology
from kynomesh.client import client as kynomesh_client


class _SilentExecutor(AgentExecutor):
    async def execute(self, context, event_queue) -> None:
        del context, event_queue

    async def cancel(self, context, event_queue) -> None:
        del context, event_queue


def _card(http_url: str, *, compliant: bool = False) -> AgentCard:
    extra = {}
    version = ""
    if compliant:
        version = "1.0"
        extra = {
            "capabilities": AgentCapabilities(),
            "skills": [AgentSkill(id="probe", name="Probe", description="Probes", tags=["t"])],
        }
    return AgentCard(
        name="probe",
        description="behaviour probe",
        version="0.0.1",
        supported_interfaces=[
            AgentInterface(
                url=f"{http_url}/a2a/jsonrpc",
                protocol_binding=TransportProtocol.JSONRPC.value,
                protocol_version=version,
            ),
            AgentInterface(
                url=f"{http_url}/a2a/rest",
                protocol_binding=TransportProtocol.HTTP_JSON.value,
                protocol_version=version,
            ),
        ],
        default_input_modes=["text"],
        default_output_modes=["text"],
        **extra,
    )


@contextlib.asynccontextmanager
async def _serve(executor, unused_tcp_port_factory, *, compliant=False):
    http_port = unused_tcp_port_factory()
    http_url = f"http://127.0.0.1:{http_port}"
    task = asyncio.ensure_future(
        kynomesh_server.start(
            executor,
            _card(http_url, compliant=compliant),
            kynomesh_server.with_http_address(f"127.0.0.1:{http_port}"),
            kynomesh_server.with_grpc_address(f"127.0.0.1:{unused_tcp_port_factory()}"),
        )
    )
    async with httpx.AsyncClient(base_url=http_url, headers={"A2A-Version": "1.0"}) as http:
        for _ in range(100):
            try:
                await http.get("/healthz")
                break
            except httpx.TransportError:
                await asyncio.sleep(0.05)
        else:
            task.cancel()
            pytest.fail("server never became reachable")
        try:
            yield http
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


def _send(text="ping", **message):
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "SendMessage",
        "params": {
            "message": {
                "messageId": str(uuid.uuid4()),
                "role": "ROLE_USER",
                "parts": [{"text": text}],
                **message,
            }
        },
    }


class _TaskExecutor(AgentExecutor):
    """Completes the task it is given."""

    async def execute(self, context, event_queue) -> None:
        status = TaskStatus(state=TaskState.TASK_STATE_COMPLETED)
        task = Task(id=context.task_id, context_id=context.context_id, status=status)
        await event_queue.enqueue_event(task)

    async def cancel(self, context, event_queue) -> None:
        del context, event_queue


def _error(response: httpx.Response) -> dict:
    return response.json()["error"]


async def test_executor_without_events_fails_fast(unused_tcp_port_factory):
    async with _serve(_SilentExecutor(), unused_tcp_port_factory) as http:
        response = await asyncio.wait_for(http.post("/a2a/jsonrpc", json=_send()), 5)

    assert _error(response)["message"] == "Agent execution produced no events"


async def test_unknown_request_fields_are_ignored(unused_tcp_port_factory):
    body = _send()
    body["params"]["unknownField"] = 1
    async with _serve(_TaskExecutor(), unused_tcp_port_factory) as http:
        response = await http.post("/a2a/jsonrpc", json=body)

    assert response.json()["result"]["task"]["status"]["state"] == "TASK_STATE_COMPLETED"


async def test_terminal_task_rejects_cancel_and_follow_up(unused_tcp_port_factory):
    async with _serve(_TaskExecutor(), unused_tcp_port_factory) as http:
        task = (await http.post("/a2a/jsonrpc", json=_send())).json()["result"]["task"]
        cancel = {"jsonrpc": "2.0", "id": 2, "method": "CancelTask", "params": {"id": task["id"]}}
        cancelled = await http.post("/a2a/jsonrpc", json=cancel)
        follow_up = await http.post("/a2a/jsonrpc", json=_send(taskId=task["id"]))

    assert _error(cancelled)["data"][0]["reason"] == "TASK_NOT_CANCELABLE"
    assert _error(follow_up)["data"][0]["reason"] == "UNSUPPORTED_OPERATION"
    assert "TASK_STATE_COMPLETED" in _error(follow_up)["message"]


async def test_context_id_must_match_the_task(unused_tcp_port_factory):
    async with _serve(_TaskExecutor(), unused_tcp_port_factory) as http:
        task = (await http.post("/a2a/jsonrpc", json=_send())).json()["result"]["task"]
        mismatch = _send(taskId=task["id"], contextId="other")
        response = await http.post("/a2a/jsonrpc", json=mismatch)

    assert _error(response)["data"][0]["reason"] == "INVALID_PARAMS"
    assert "does not match" in _error(response)["message"]


async def test_rest_errors_use_a2a_json_content_type(unused_tcp_port_factory):
    async with _serve(_TaskExecutor(), unused_tcp_port_factory) as http:
        response = await http.get("/a2a/rest/tasks/missing")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/a2a+json")


async def test_incomplete_agent_card_logs_a_warning(unused_tcp_port_factory, caplog):
    caplog.set_level(logging.WARNING)
    async with _serve(_TaskExecutor(), unused_tcp_port_factory):
        pass

    assert "not spec-compliant" in caplog.text


async def test_complete_agent_card_logs_no_warning(unused_tcp_port_factory, caplog):
    caplog.set_level(logging.WARNING)
    async with _serve(_TaskExecutor(), unused_tcp_port_factory, compliant=True):
        pass

    assert "not spec-compliant" not in caplog.text


async def test_resolve_agent_card_raises_for_an_undecodable_card(tmp_path, monkeypatch):
    path = tmp_path / "topology.json"
    peers = [{"name": "probe", "kind": "External", "url": "https://probe.example"}]
    path.write_text(json.dumps({"peers": peers}))
    monkeypatch.setattr(_topology, "_topology_path", str(path))
    _topology._reset_topology_cache()
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=b"\xff\xfe"))
    monkeypatch.setattr(
        kynomesh_client, "default_httpx_client", httpx.AsyncClient(transport=transport)
    )

    with pytest.raises(AgentCardResolutionError):
        await kynomesh_client.resolve_agent_card("probe")
