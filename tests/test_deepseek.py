from __future__ import annotations

import asyncio

from chatter.config import get_settings
from chatter.llm.deepseek import DeepSeekClient


class FakeResponses:
    def __init__(self, captured: dict) -> None:
        self.captured = captured

    async def create(self, *args, **kwargs):
        self.captured.update(kwargs)
        return object()


def test_create_passes_model_and_effort():
    c = DeepSeekClient(get_settings())
    captured = {}

    c.client.responses = FakeResponses(captured)
    asyncio.run(c.create([], [], model="deepseek-v4-pro", effort="high"))
    assert captured["model"] == "deepseek-v4-pro"
    assert captured["reasoning"] == {"effort": "high"}


def test_create_no_effort():
    c = DeepSeekClient(get_settings())
    captured = {}

    c.client.responses = FakeResponses(captured)
    asyncio.run(c.create([], [], model="flash"))
    assert "reasoning" not in captured


def test_stream_events_mapping():
    class E:
        def __init__(self, type, delta=""):
            self.type = type
            self.delta = delta

    events = [
        E("response.reasoning_text.delta", "think"),
        E("response.output_text.delta", "answer"),
        E("response.completed"),
    ]

    async def agen():
        for e in events:
            yield e

    async def collect():
        return [ev async for ev in DeepSeekClient.stream_events(agen())]

    out = asyncio.run(collect())
    assert out == [
        {"type": "reasoning", "content": "think"},
        {"type": "text", "content": "answer"},
    ]
