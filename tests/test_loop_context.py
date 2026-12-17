"""Agent-loop behaviour across a tool continuation.

The loop builds a prompt, sends it, and when the model asks for a tool it sends
the results back and asks again. The second request must still contain the
system prompt, the history and the user's question — the Responses API is
stateless on this client (`llm/deepseek.py` sends no `previous_response_id`), so
anything the loop drops is simply absent from the model's view.

These tests use a fake client and a stubbed `execute_tool`; no network, no vault.
"""

from __future__ import annotations

import asyncio
import types

from chatter.agent import loop as loop_mod
from chatter.agent.loop import run_turn
from chatter.config import get_settings
from chatter.vault.context import ToolContext


class _Item:
    """Stand-in for a Responses API output item."""

    def __init__(self, **kwargs) -> None:
        for key, value in kwargs.items():
            setattr(self, key, value)


class _Response:
    def __init__(self, output: list) -> None:
        self.output = output


class _FakeStream:
    def __init__(self, response: _Response) -> None:
        self._response = response

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc) -> bool:
        return False

    async def get_final_response(self) -> _Response:
        return self._response

    def __aiter__(self):
        # No streamed deltas are needed for these assertions.
        return self

    async def __anext__(self):
        raise StopAsyncIteration


class _FakeClient:
    """Returns queued responses and records the input of every request."""

    def __init__(self, responses: list[_Response]) -> None:
        self._responses = list(responses)
        self.requests: list[list[dict]] = []

    @staticmethod
    def _snapshot(input_items) -> list[dict]:
        """Flatten dict items and object items into plain dicts for assertions."""
        out = []
        for item in input_items:
            if isinstance(item, dict):
                out.append(dict(item))
            else:
                out.append(
                    {
                        key: getattr(item, key)
                        for key in ("type", "role", "content", "call_id", "output", "name")
                        if hasattr(item, key)
                    }
                )
        return out

    def stream(self, input_items, tools, *, model=None, effort=None):
        self.requests.append(self._snapshot(input_items))
        return _FakeStream(self._responses.pop(0))

    async def create(self, input_items, tools, *, model=None, effort=None):
        self.requests.append(self._snapshot(input_items))
        return self._responses.pop(0)

    @staticmethod
    def parse_arguments(raw: str) -> dict:
        return {}

    @staticmethod
    def assistant_text(output: list) -> str:
        for item in output:
            if getattr(item, "type", "") == "message":
                return "resposta final"
        return ""


def _drive(client: _FakeClient, monkeypatch) -> list[dict]:
    """Run one turn to completion and return the emitted events."""

    async def fake_execute(name, args, ctx, settings):
        return {"ok": True, "tool": name}

    monkeypatch.setattr(loop_mod, "execute_tool", fake_execute)

    ctx = ToolContext(index=types.SimpleNamespace(build=lambda _root: None),
                      repo=types.SimpleNamespace(root="."),
                      change_log=types.SimpleNamespace())

    async def collect() -> list[dict]:
        events = []
        async for ev in run_turn(
            "qual o artigo sobre fiança?",
            [],
            client,
            ctx,
            get_settings(),
            "/tmp/skills",
            agent="chat",
        ):
            events.append(ev)
        return events

    return asyncio.run(collect())


def test_second_request_keeps_the_system_prompt_and_user_message(monkeypatch):
    client = _FakeClient(
        [
            _Response([_Item(type="function_call", name="search_vault", call_id="c1", arguments="{}")]),
            _Response([_Item(type="message")]),
        ]
    )

    _drive(client, monkeypatch)

    assert len(client.requests) == 2, "expected a continuation request after the tool call"
    continuation = client.requests[1]

    roles = [item.get("role") for item in continuation if item.get("role")]
    assert "system" in roles, "the system prompt was dropped on the continuation"
    assert "user" in roles, "the user's question was dropped on the continuation"

    contents = " ".join(str(item.get("content", "")) for item in continuation)
    assert "artigo sobre fiança" in contents

    types_present = {item.get("type") for item in continuation}
    assert "function_call" in types_present
    assert "function_call_output" in types_present


def test_tool_output_is_present_and_matched_by_call_id(monkeypatch):
    client = _FakeClient(
        [
            _Response([_Item(type="function_call", name="search_vault", call_id="call_x", arguments="{}")]),
            _Response([_Item(type="message")]),
        ]
    )

    _drive(client, monkeypatch)

    outputs = [i for i in client.requests[1] if i.get("type") == "function_call_output"]
    assert len(outputs) == 1
    assert outputs[0]["call_id"] == "call_x"
    assert "ok" in outputs[0]["output"]


def test_history_from_previous_turns_is_kept(monkeypatch):
    from chatter.models import ChatMessage, Role

    client = _FakeClient(
        [
            _Response([_Item(type="function_call", name="search_vault", call_id="c1", arguments="{}")]),
            _Response([_Item(type="message")]),
        ]
    )

    history = [ChatMessage(role=Role.user, content="pergunta anterior"),
               ChatMessage(role=Role.assistant, content="resposta anterior")]

    async def fake_execute(name, args, ctx, settings):
        return {"ok": True}

    monkeypatch.setattr(loop_mod, "execute_tool", fake_execute)
    ctx = ToolContext(index=types.SimpleNamespace(build=lambda _root: None),
                      repo=types.SimpleNamespace(root="."),
                      change_log=types.SimpleNamespace())

    async def collect():
        async for _ in run_turn("nova pergunta", history, client, ctx,
                                get_settings(), "/tmp/skills", agent="chat"):
            pass

    asyncio.run(collect())

    contents = " ".join(str(i.get("content", "")) for i in client.requests[1])
    assert "pergunta anterior" in contents, "prior history was dropped on the continuation"
    assert "resposta anterior" in contents


def test_current_message_is_not_duplicated_when_history_ends_with_it(monkeypatch):
    """The bundled UI built history from `[...messages, userMsg]` and sent the
    message separately, so the model saw the same user turn twice."""
    from chatter.models import ChatMessage, Role

    history = [
        ChatMessage(role=Role.user, content="earlier"),
        ChatMessage(role=Role.assistant, content="reply"),
        ChatMessage(role=Role.user, content="now"),
    ]
    client = _FakeClient([_Response([_Item(type="message")])])

    async def fake_execute(name, args, ctx, settings):
        return {"ok": True}

    monkeypatch.setattr(loop_mod, "execute_tool", fake_execute)
    ctx = ToolContext(index=types.SimpleNamespace(build=lambda _root: None),
                      repo=types.SimpleNamespace(root="."),
                      change_log=types.SimpleNamespace())

    async def collect():
        async for _ in run_turn("now", history, client, ctx, get_settings(), "/tmp/skills", agent="chat"):
            pass

    asyncio.run(collect())

    user_turns = [i for i in client.requests[0] if i.get("role") == "user"]
    assert [u["content"] for u in user_turns] == ["earlier", "now"]
