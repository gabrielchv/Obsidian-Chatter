from __future__ import annotations

import json
from typing import Any


def sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


def event_start() -> dict:
    return {"type": "start"}


def event_reasoning_delta(content: str) -> dict:
    return {"type": "reasoning", "content": content}


def event_text_delta(content: str) -> dict:
    return {"type": "text", "content": content}


def event_tool_start(tool: str, arguments: dict) -> dict:
    return {"type": "tool_start", "tool": tool, "arguments": arguments}


def event_tool_result(tool: str, summary: str, result: dict) -> dict:
    return {"type": "tool_result", "tool": tool, "summary": summary, "result": result}


def event_sources(items: list[dict]) -> dict:
    return {"type": "sources", "items": items}


def event_error(content: str) -> dict:
    return {"type": "error", "content": content}


def event_done() -> dict:
    return {"type": "done"}
