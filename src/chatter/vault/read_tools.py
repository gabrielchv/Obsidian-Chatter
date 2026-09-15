from __future__ import annotations

from chatter.vault.context import ToolContext

MAX_SEARCH_RESULTS = 20

LIST_NOTES_SPEC = {
    "type": "function",
    "name": "list_notes",
    "description": "List all markdown notes in the Obsidian vault as relative paths.",
    "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
}

READ_NOTE_SPEC = {
    "type": "function",
    "name": "read_note",
    "description": "Read the full content of a note in the vault by relative path.",
    "parameters": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Relative path like '3_Resources/Training.md'",
            }
        },
        "required": ["path"],
        "additionalProperties": False,
    },
}

SEARCH_VAULT_SPEC = {
    "type": "function",
    "name": "search_vault",
    "description": (
        "Hybrid semantic + keyword search across the vault. Use this to find "
        "relevant context before answering."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Free-text search query"},
            "k": {"type": "integer", "description": "Number of results (default 5)"},
        },
        "required": ["query"],
        "additionalProperties": False,
    },
}


def execute_list_notes(args: dict, ctx: ToolContext) -> dict:
    notes = []
    root = ctx.repo.root
    for p in sorted(root.rglob("*.md")):
        parts = p.relative_to(root).parts
        if any(part in {".obsidian", ".trash", "Templates", "copilot", ".git"} for part in parts):
            continue
        notes.append(str(p.relative_to(root)))
    return {"notes": notes}


def execute_read_note(args: dict, ctx: ToolContext) -> dict:
    path = str(args.get("path", "")).strip()
    target = (ctx.repo.root / path).resolve()
    if not str(target).startswith(str(ctx.repo.root.resolve())):
        return {"error": "path escapes the vault"}
    if not target.is_file():
        return {"error": f"note not found: {path}"}
    return {"path": path, "content": target.read_text(encoding="utf-8")}


def execute_search_vault(args: dict, ctx: ToolContext) -> dict:
    query = str(args.get("query", "")).strip()
    k = min(int(args.get("k", 5)), MAX_SEARCH_RESULTS)
    return {"results": ctx.index.search(query, k)}
