"""A global a2a-sdk plugin can add headers to every call made through peer_client."""

import json
import uuid

import httpx
import pytest
from a2a import plugins
from a2a.client.client import ClientConfig
from a2a.plugins import ClientPlugin, ClientRequest
from a2a.plugins import manager as plugin_manager
from a2a.types.a2a_pb2 import AgentCard, AgentInterface, Message, Part, Role, SendMessageRequest
from a2a.utils.constants import TransportProtocol
from google.protobuf.json_format import MessageToDict

from kynomesh.client import _topology
from kynomesh.client import client as kynomesh_client
from kynomesh.client.client import _reset_peer_client_cache

PEER_URL = "https://calc.example:8490"


class _AuthPlugin(ClientPlugin):
    name = "auth"

    async def before_client_request(self, request: ClientRequest) -> None:
        request.context.service_parameters = {
            **(request.context.service_parameters or {}),
            "Authorization": "Bearer from-plugin",
        }


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch, tmp_path):
    path = tmp_path / "topology.json"
    peer = {"name": "calc", "kind": "External", "url": PEER_URL}
    path.write_text(json.dumps({"peers": [peer]}))
    _topology._reset_topology_cache()
    _topology._topology_path = str(path)
    _reset_peer_client_cache()
    monkeypatch.setattr(plugin_manager, "_global_manager", plugin_manager.get_global())
    yield
    _topology._reset_topology_cache()
    _topology._topology_path = _topology.DEFAULT_TOPOLOGY_PATH
    _reset_peer_client_cache()


async def test_global_plugin_adds_headers_to_every_peer_call(monkeypatch):
    call_auths: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("agent-card.json"):
            card = AgentCard(
                name="calc",
                supported_interfaces=[
                    AgentInterface(
                        url=f"{PEER_URL}/a2a/jsonrpc",
                        protocol_binding=TransportProtocol.JSONRPC.value,
                    )
                ],
                default_input_modes=["text"],
                default_output_modes=["text"],
            )
            return httpx.Response(200, json=MessageToDict(card))
        call_auths.append(request.headers.get("authorization"))
        reply = {"messageId": "m", "role": "ROLE_AGENT", "parts": [{"text": "pong"}]}
        body = {
            "jsonrpc": "2.0",
            "id": json.loads(request.content)["id"],
            "result": {"message": reply},
        }
        return httpx.Response(200, json=body)

    mock = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(kynomesh_client, "default_httpx_client", mock)
    monkeypatch.setattr(
        kynomesh_client,
        "ClientConfig",
        lambda: ClientConfig(
            streaming=False,
            httpx_client=mock,
            supported_protocol_bindings=[TransportProtocol.JSONRPC],
        ),
    )
    monkeypatch.setattr(kynomesh_client, "record_peer_hash", lambda name, card: None)
    plugins.set_global(plugins.sequential(_AuthPlugin()))

    a2a_client = await kynomesh_client.peer_client("calc")
    request = SendMessageRequest(
        message=Message(
            message_id=str(uuid.uuid4()), role=Role.ROLE_USER, parts=[Part(text="ping")]
        )
    )
    for _ in range(2):
        async for _ in a2a_client.send_message(request):
            pass

    assert call_auths == ["Bearer from-plugin", "Bearer from-plugin"]
