"""Streaming fallback must not duplicate text already sent to the client."""
from __future__ import annotations

import asyncio
import types

from chatter.agent.loop import run_turn
from chatter.config import get_settings
from chatter.vault.context import ToolContext


class _Event:
    def __init__(self, type: str, delta: str = "") -> None:
        self.type = type
        self.delta = delta


class _BrokenStream:
    """Yields one delta and then raises mid-stream."""

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc) -> bool:
        return False

    async def get_final_response(self):
        raise AssertionError("should not be reached")

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        yield _Event("response.output_text.delta", "PARTIAL ")
        raise RuntimeError("connection reset")


class _Response:
    def __init__(self, output):
        self.output = output


class _Client:
    def __init__(self):
        self.create_calls = 0

    def stream(self, input_items, tools, *, model=None, effort=None):
        return _BrokenStream()

    async def create(self, input_items, tools, *, model=None, effort=None):
        self.create_calls += 1
        return _Response([types.SimpleNamespace(type="message", content="FULL ANSWER")])

    @staticmethod
    def parse_arguments(raw: str) -> dict:
        return {}

    @staticmethod
    def assistant_text(output):
        for item in output:
            if getattr(item, "type", "") == "message":
                return "FULL ANSWER"
        return ""


def test_stream_failure_after_partial_text_does_not_duplicate():
    client = _Client()
    ctx = ToolContext(index=None, repo=types.SimpleNamespace(root="."), change_log=None)

    async def collect():
        events = []
        async for ev in run_turn(
            "q", [], client, ctx, get_settings(), "/tmp/skills", agent="chat"
        ):
            events.append(ev)
        return events

    events = asyncio.run(collect())
    texts = [e["content"] for e in events if e["type"] == "text"]

    # The partial text was shown once; the fallback must not append a second copy.
    assert texts == ["PARTIAL "]
    assert client.create_calls == 0
    assert any(e["type"] == "error" for e in events)
    assert events[-1]["type"] == "done"
