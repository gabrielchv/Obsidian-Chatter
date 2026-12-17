"""The per-agent tool list is enforced, not just advertised to the model."""
from __future__ import annotations

import asyncio
import types

from chatter.agent import loop as loop_mod
from chatter.agent.loop import run_turn
from chatter.config import get_settings
from chatter.vault.context import ToolContext


class _Item:
    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


class _Stream:
    def __init__(self, response):
        self._response = response

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get_final_response(self):
        return self._response

    def __aiter__(self):
        return self
    async def __anext__(self):
        raise StopAsyncIteration


class _Client:
    def __init__(self, responses):
        self._responses = list(responses)

    def stream(self, input_items, tools, *, model=None, effort=None):
        return _Stream(self._responses.pop(0))

    async def create(self, input_items, tools, *, model=None, effort=None):
        return self._responses.pop(0)

    @staticmethod
    def parse_arguments(raw: str) -> dict:
        return {}

    @staticmethod
    def assistant_text(output):
        for item in output:
            if getattr(item, "type", "") == "message":
                return "ok"
        return ""


def test_read_only_agent_cannot_call_a_write_tool(monkeypatch):
    """The `paper` agent's tool list has no write tools. A `function_call` for
    `create_note` must be refused rather than resolved through the global
    executor registry (a prompt injection on a fetched page could emit it)."""
    executed = []

    async def fake_execute(name, args, ctx, settings):
        executed.append(name)
        return {"ok": True}

    monkeypatch.setattr(loop_mod, "execute_tool", fake_execute)

    client = _Client([
        types.SimpleNamespace(output=[_Item(type="function_call", name="create_note", call_id="c1", arguments="{}")]),
        types.SimpleNamespace(output=[_Item(type="message")]),
    ])
    ctx = ToolContext(index=None, repo=types.SimpleNamespace(root="."), change_log=None)

    async def collect():
        events = []
        async for ev in run_turn("q", [], client, ctx, get_settings(), "/tmp/skills", agent="paper"):
            events.append(ev)
        return events

    events = asyncio.run(collect())
    assert executed == [], f"write tool executed by read-only agent: {executed}"
    results = [e for e in events if e["type"] == "tool_result"]
    assert any("not available" in (r.get("result") or {}).get("error", "") for r in results)
