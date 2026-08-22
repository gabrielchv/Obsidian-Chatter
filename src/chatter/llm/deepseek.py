from __future__ import annotations

import json
import re
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from openai import AsyncOpenAI

from chatter.config import Settings

BASE_URL = "https://api.deepseek.com"

_ARGS_RE = re.compile(r"\{.*\}", re.DOTALL)


def parse_arguments(raw: str) -> dict[str, Any]:
    """DeepSeek may emit malformed or hallucinated tool arguments; never trust them."""
    raw = (raw or "").strip()
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        pass
    m = _ARGS_RE.search(raw)
    if m:
        try:
            parsed = json.loads(m.group(0))
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            pass
    return {}


def assistant_text_from_output(output: list[Any]) -> str:
    parts: list[str] = []
    for item in output:
        if getattr(item, "type", "") == "message":
            for content in getattr(item, "content", []) or []:
                if getattr(content, "type", "") == "output_text":
                    parts.append(getattr(content, "text", ""))
    return "".join(parts)


class DeepSeekClient:
    """Thin client over the DeepSeek Responses API.

    Supports the server-side `web_search` tool plus OpenAI-style function tools in
    the same call. Prior `output` items (including reasoning) are passed forward on
    tool calls, which is what keeps thinking-mode requests from returning 400.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.client = AsyncOpenAI(
            api_key=settings.deepseek_api_key, base_url=BASE_URL
        )
        self.model = settings.deepseek_model

    def function_tools(self, specs: list[dict]) -> list[dict]:
        tools = list(specs)
        if self.settings.web_search:
            tools.append({"type": "web_search"})
        return tools

    async def create(
        self,
        input_items: list[dict],
        tools: list[dict],
        *,
        model: str | None = None,
        effort: str | None = None,
    ) -> Any:
        kwargs: dict[str, Any] = {
            "model": model or self.model,
            "input": input_items,
            "tools": tools,
        }
        if effort:
            kwargs["reasoning"] = {"effort": effort}
        return await self.client.responses.create(**kwargs)

    @asynccontextmanager
    async def stream(
        self,
        input_items: list[dict],
        tools: list[dict],
        *,
        model: str | None = None,
        effort: str | None = None,
    ):
        kwargs: dict[str, Any] = {
            "model": model or self.model,
            "input": input_items,
            "tools": tools,
        }
        if effort:
            kwargs["reasoning"] = {"effort": effort}
        async with self.client.responses.stream(**kwargs) as stream:
            yield stream

    @staticmethod
    async def stream_events(stream) -> AsyncGenerator[dict, None]:
        async for event in stream:
            t = getattr(event, "type", "")
            if t == "response.reasoning_text.delta":
                yield {"type": "reasoning", "content": getattr(event, "delta", "")}
            elif t == "response.output_text.delta":
                yield {"type": "text", "content": getattr(event, "delta", "")}

    @staticmethod
    def parse_arguments(raw: str) -> dict[str, Any]:
        return parse_arguments(raw)

    @staticmethod
    def assistant_text(output: list[Any]) -> str:
        return assistant_text_from_output(output)
