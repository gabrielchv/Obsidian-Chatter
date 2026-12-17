from __future__ import annotations

import json
import logging
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

from chatter.agents.registry import AGENTS
from chatter.config import Settings
from chatter.llm.deepseek import DeepSeekClient
from chatter.models import ChatMessage
from chatter.skills.registry import load_skills, select_skills
from chatter.vault.context import ToolContext
from chatter.vault.read_tools import (
    LIST_NOTES_SPEC,
    READ_NOTE_SPEC,
    SEARCH_VAULT_SPEC,
    execute_list_notes,
    execute_read_note,
    execute_search_vault,
)
from chatter.vault.write_tools import (
    APPEND_NOTE_SPEC,
    CREATE_NOTE_SPEC,
    EDIT_NOTE_SPEC,
    execute_append_note,
    execute_create_note,
    execute_edit_note,
)
from chatter.web.academic import (
    FETCH_PAPER_SPEC,
    SEARCH_PAPERS_SPEC,
    execute_fetch_paper,
    execute_search_papers,
)
from chatter.web.fetch import FETCH_PAGE_SPEC, execute_fetch_page

logger = logging.getLogger(__name__)

HISTORY_WINDOW = 20
SUMMARY_MAX_CHARS = 200

_ALL_SPECS = [
    LIST_NOTES_SPEC,
    READ_NOTE_SPEC,
    SEARCH_VAULT_SPEC,
    CREATE_NOTE_SPEC,
    APPEND_NOTE_SPEC,
    EDIT_NOTE_SPEC,
    FETCH_PAGE_SPEC,
    SEARCH_PAPERS_SPEC,
    FETCH_PAPER_SPEC,
]
SPECS_BY_NAME = {s["name"]: s for s in _ALL_SPECS}

WRITE_TOOLS = {"create_note", "append_note", "edit_note"}

_EXECUTORS = {
    "list_notes": execute_list_notes,
    "read_note": execute_read_note,
    "search_vault": execute_search_vault,
    "create_note": execute_create_note,
    "append_note": execute_append_note,
    "edit_note": execute_edit_note,
    "fetch_page": execute_fetch_page,
    "search_papers": execute_search_papers,
    "fetch_paper": execute_fetch_paper,
}


def _summary_search_vault(result: dict) -> str:
    n = len(result.get("results", []))
    return f"{n} vault result(s)"


def _summary_read_note(result: dict) -> str:
    return f"note {result.get('path')} ({len(result.get('content', ''))} chars)"


def _summary_list_notes(result: dict) -> str:
    return f"{len(result.get('notes', []))} notes"


def _summary_fetch_page(result: dict) -> str:
    title = result.get("title") or result.get("url", "")
    return f"page {title} ({len(result.get('text', ''))} chars)"


def _summary_write(result: dict) -> str:
    if result.get("error"):
        return f"write failed: {result['error']}"
    return (
        f"{result['kind']} {result['path']} ({result.get('diff', '')}) "
        f"commit {result.get('commit')}"
    )


_SUMMARIZERS = {
    "search_vault": _summary_search_vault,
    "read_note": _summary_read_note,
    "list_notes": _summary_list_notes,
    "fetch_page": _summary_fetch_page,
    **dict.fromkeys(WRITE_TOOLS, _summary_write),
}


def _summarize_result(result: dict, tool: str) -> str:
    fn = _SUMMARIZERS.get(tool)
    if fn is not None:
        return fn(result)
    return json.dumps(result, ensure_ascii=False)[:SUMMARY_MAX_CHARS]


async def execute_tool(name: str, args: dict, ctx: ToolContext, settings: Settings) -> dict:
    """Run one named tool with its parsed arguments.

    Web tools (`fetch_page`, `search_papers`, `fetch_paper`) are called with
    `settings`; all other tools are vault tools called with `ctx`. Returns the
    tool's result dict, or `{"error": ...}` if the name is unknown or it raises.
    """
    fn = _EXECUTORS.get(name)
    if fn is None:
        return {"error": f"unknown tool: {name}"}
    try:
        if name in {"fetch_page", "search_papers", "fetch_paper"}:
            return fn(args, settings)
        return fn(args, ctx)
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


def _collect_source(
    name: str, result: dict, sources: list[dict], seen: set[str]
) -> list[dict]:
    if result.get("error"):
        return sources
    if name == "search_papers":
        for p in result.get("papers", []):
            url = p.get("url", "")
            if url and url not in seen:
                seen.add(url)
                sources.append({"url": url, "title": p.get("title", "")})
    elif name == "fetch_paper":
        url = result.get("url", "")
        if url and url not in seen:
            seen.add(url)
            sources.append({"url": url, "title": result.get("title", "")})
    elif name == "fetch_page":
        url = result.get("url", "")
        if url and url not in seen:
            seen.add(url)
            sources.append({"url": url, "title": result.get("title", "") or url})
    return sources


async def run_turn(
    message: str,
    history: list[ChatMessage],
    client: DeepSeekClient,
    ctx: ToolContext,
    settings: Settings,
    skills_dir: str | Path,
    *,
    model: str | None = None,
    effort: str | None = None,
    agent: str | None = None,
) -> AsyncGenerator[dict[str, Any], None]:
    """Run a single agent turn, streaming events until the model stops.

    Builds the prompt from `message`, the last `HISTORY_WINDOW` history items, the
    resolved `agent` spec and its selected skills, then loops up to
    `spec.max_turns`, executing each function call via `execute_tool` and
    collecting citations with `_collect_source`.

    Yields `text`, `reasoning`, `tool_start`, `tool_result`, `sources`, `error`
    and `done` events; the generator ends on `done`.
    """
    spec = AGENTS.get(agent or "chat", AGENTS["chat"])
    model = model or spec.model
    effort = effort or spec.effort
    skills = (
        select_skills(load_skills(skills_dir), message) if spec.name == "chat" else []
    )
    system = spec.system_prompt(skills)
    sources: list[dict] = []
    _seen: set[str] = set()

    input_items: list[dict] = [{"role": "system", "content": system}]
    window = history[-HISTORY_WINDOW:]
    # Some clients put the current message at the end of `history` as well as in
    # `message` (the bundled UI used to). Sending it twice gives the model two
    # consecutive identical user turns, so drop a trailing copy.
    if window and window[-1].role.value == "user" and window[-1].content == message:
        window = window[:-1]
    for h in window:
        input_items.append({"role": h.role.value, "content": h.content})
    input_items.append({"role": "user", "content": message})

    tools = [SPECS_BY_NAME[n] for n in spec.tools if n in SPECS_BY_NAME]
    if spec.web_search and settings.web_search:
        tools.append({"type": "web_search"})

    for _ in range(spec.max_turns):
        streamed = False
        emitted_text = False
        try:
            async with client.stream(input_items, tools, model=model, effort=effort) as stream:
                async for ev in DeepSeekClient.stream_events(stream):
                    if ev["type"] == "text" and ev.get("content"):
                        emitted_text = True
                    yield {"type": ev["type"], "content": ev["content"]}
                resp = await stream.get_final_response()
                streamed = True
        except Exception:
            # The fallback only helps when nothing has been shown yet. If deltas
            # were already yielded, the non-streaming answer would be appended to
            # them — the client accumulates `text` events (and the server
            # accumulates `final_text`), so the user saw "PARTIAL " followed by
            # the full answer, and the transcript saved both. Stop with an error
            # so the partial text is marked incomplete instead of duplicated.
            if emitted_text:
                logger.exception("DeepSeek stream failed after partial text")
                yield {"type": "error", "content": "stream interrupted before the answer completed"}
                yield {"type": "done"}
                return
            logger.exception("DeepSeek streaming failed; falling back to non-streaming")
            try:
                resp = await client.create(input_items, tools, model=model, effort=effort)
            except Exception as e2:
                logger.exception("DeepSeek request failed")
                yield {"type": "error", "content": f"DeepSeek request failed: {e2!r}"}
                yield {"type": "done"}
                return

        output = list(getattr(resp, "output", []) or [])
        function_calls = [o for o in output if getattr(o, "type", "") == "function_call"]

        if function_calls:
            # Extend, do not replace. The Responses API is stateless on this
            # client (llm/deepseek.py sends no `previous_response_id`), so the
            # whole conversation has to travel in `input` on every request.
            # `input_items = output` sent back only the model's own function
            # calls and their results: the system prompt, the prior turns and
            # the user's question were absent from the second request onward,
            # so any multi-tool turn ran without its instructions or context.
            input_items = [*input_items, *output]
            for fc in function_calls:
                name = getattr(fc, "name", "unknown")
                args = client.parse_arguments(getattr(fc, "arguments", "{}"))
                yield {"type": "tool_start", "tool": name, "arguments": args}
                if name not in spec.tools:
                    # The tool list handed to the model is a hint, not an
                    # enforcement point: a `function_call` for a tool the agent
                    # does not have still resolved through the global executor
                    # registry. A prompt injection on a fetched page could make
                    # the read-only `paper` agent call `create_note`/`edit_note`,
                    # which commit and push to the vault.
                    result = {"error": f"tool {name!r} is not available to this agent"}
                else:
                    result = await execute_tool(name, args, ctx, settings)
                yield {
                    "type": "tool_result",
                    "tool": name,
                    "summary": _summarize_result(result, name),
                    "result": result,
                }
                sources = _collect_source(name, result, sources, _seen)
                if name in WRITE_TOOLS and (not result.get("error") or result.get("written")):
                    ctx.index.build(ctx.repo.root)
                input_items.append(
                    {
                        "type": "function_call_output",
                        "call_id": getattr(fc, "call_id", "") or getattr(fc, "id", ""),
                        "output": json.dumps(result, ensure_ascii=False),
                    }
                )
            continue

        text = client.assistant_text(output)
        if text.strip() and not streamed:
            yield {"type": "text", "content": text}
        if sources:
            yield {"type": "sources", "items": sources}
        yield {"type": "done"}
        return

    yield {"type": "error", "content": f"stopped after {spec.max_turns} turns"}
    yield {"type": "done"}
