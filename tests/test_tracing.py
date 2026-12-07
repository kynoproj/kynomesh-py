from a2a.server.agent_execution.agent_executor import AgentExecutor
from a2a.types.a2a_pb2 import AgentCard
from opentelemetry.sdk.trace import TracerProvider

from kynomesh.server import server


class _NoopExecutor(AgentExecutor):
    async def execute(self, context, event_queue) -> None: ...

    async def cancel(self, context, event_queue) -> None: ...


def _opts(*options: server.Option) -> server._Options:
    opts = server._Options()
    for option in options:
        option.apply(opts)
    return opts


def test_tracing_is_off_by_default():
    assert server._build_plugins(_opts()) is None


def test_with_tracing_builds_otel_plugin():
    manager = server._build_plugins(_opts(server.with_tracing(TracerProvider())))
    assert manager is not None


def test_with_tracing_uses_given_tracer_provider():
    provider = TracerProvider()
    opts = _opts(server.with_tracing(provider))
    assert opts.tracing
    assert opts.tracer_provider is provider


def test_with_tracing_defaults_to_global_provider():
    opts = _opts(server.with_tracing())
    assert opts.tracing
    assert opts.tracer_provider is None


def test_handler_receives_plugins():
    from a2a.server.request_handlers.default_request_handler_v2 import (
        DefaultRequestHandlerV2,
    )
    from a2a.server.tasks.inmemory_task_store import InMemoryTaskStore

    manager = server._build_plugins(_opts(server.with_tracing(TracerProvider())))
    handler = DefaultRequestHandlerV2(
        agent_executor=_NoopExecutor(),
        task_store=InMemoryTaskStore(),
        agent_card=AgentCard(name="t", version="0"),
        plugins=manager,
    )
    assert handler is not None
