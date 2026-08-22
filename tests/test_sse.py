from __future__ import annotations

import pytest

from chatter.api.sse import (
    event_done,
    event_error,
    event_reasoning_delta,
    event_sources,
    event_start,
    event_text_delta,
    event_tool_result,
    event_tool_start,
    sse,
)
from chatter.config import (
    DEFAULT_EFFORT,
    EFFORTS,
    MODEL_ALIASES,
    resolve_model,
    validate_effort,
)


def test_sse_framing():
    assert sse({"type": "done"}) == 'data: {"type": "done"}\n\n'
    assert "olá" in sse(event_text_delta("olá"))


def test_event_factories():
    assert event_start() == {"type": "start"}
    assert event_reasoning_delta("x") == {"type": "reasoning", "content": "x"}
    assert event_text_delta("x") == {"type": "text", "content": "x"}
    assert event_tool_start("read_note", {"path": "a.md"}) == {
        "type": "tool_start",
        "tool": "read_note",
        "arguments": {"path": "a.md"},
    }
    assert event_tool_result("read_note", "ok", {"path": "a.md"}) == {
        "type": "tool_result",
        "tool": "read_note",
        "summary": "ok",
        "result": {"path": "a.md"},
    }
    assert event_sources([{"url": "u", "title": "t"}]) == {
        "type": "sources",
        "items": [{"url": "u", "title": "t"}],
    }
    assert event_error("boom") == {"type": "error", "content": "boom"}
    assert event_done() == {"type": "done"}


def test_resolve_model():
    assert resolve_model(None, "deepseek-v4-flash") == "deepseek-v4-flash"
    assert resolve_model("flash", "x") == "deepseek-v4-flash"
    assert resolve_model("pro", "x") == "deepseek-v4-pro"
    assert resolve_model("deepseek-v4-pro", "x") == "deepseek-v4-pro"
    assert resolve_model("", "d") == "d"


def test_validate_effort():
    assert validate_effort("high") == "high"
    assert validate_effort(None) == DEFAULT_EFFORT
    assert validate_effort("") == DEFAULT_EFFORT
    with pytest.raises(ValueError, match="invalid effort"):
        validate_effort("extreme")


def test_constants():
    assert "flash" in MODEL_ALIASES
    assert MODEL_ALIASES["flash"] == "deepseek-v4-flash"
    assert "pro" in MODEL_ALIASES
    assert set(EFFORTS) == {"low", "high", "max"}
    assert DEFAULT_EFFORT == "low"
