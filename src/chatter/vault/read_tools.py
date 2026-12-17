from __future__ import annotations

from pathlib import Path

from chatter.vault.context import ToolContext

MAX_SEARCH_RESULTS = 20

# Directories under the vault root that hold configuration rather than notes.
# `.git/config` is the important one: the vault repo is cloned with the PAT in
# the remote URL, so it stores the token verbatim. `.obsidian/plugins/*/data.json`
# commonly holds plugin API keys.
FORBIDDEN_PARTS = {".obsidian", ".trash", "Templates", "copilot", ".git"}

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
    """List every markdown note in the vault as a relative path.

    Recurses the vault root and skips editor/metadata directories. Takes no
    arguments. Returns `{"notes": [...]}`.
    """
    from chatter.vault.index import SKIP_DIRS

    notes = []
    root = ctx.repo.root.resolve()
    for p in sorted(root.rglob("*.md")):
        parts = p.relative_to(root).parts
        # Same skip set the index uses: `Chats` holds conversation transcripts,
        # not notes, and `node_modules` can be huge; listing either as "notes"
        # exposed them to the note browser.
        if any(part in SKIP_DIRS for part in parts):
            continue
        # `rglob` follows symlinks; a link pointing outside the vault must not be
        # listed (and would otherwise be indexed too — see VaultIndex.build).
        try:
            resolved = p.resolve()
            resolved.relative_to(root)
        except (ValueError, OSError):
            continue
        notes.append(str(resolved.relative_to(root)))
    return {"notes": notes}


def _resolve_note(ctx: ToolContext, path: str) -> Path | str:
    """Resolve `path` inside the vault, or return an error message.

    Two things a bare `startswith` on the resolved path does not do:

    - it has no separator boundary, so a sibling directory whose name extends
      the root's name passes (`/tmp/vault` accepts `/tmp/vault-private/...`);
    - it says nothing about *which* file inside the vault is being read, so
      `.git/config` — where the clone URL with the vault token lives — reads
      back like any note.

    `relative_to` establishes real containment and `FORBIDDEN_PARTS` mirrors the
    rule the write tools already apply.
    """
    raw = str(path).strip()
    if not raw:
        return "path is required"

    root = ctx.repo.root.resolve()
    target = (ctx.repo.root / raw).resolve()

    try:
        relative = target.relative_to(root)
    except ValueError:
        return "path escapes the vault"

    if any(part in FORBIDDEN_PARTS for part in relative.parts):
        return f"refusing to read from {relative.parts[0]}"

    return target


def execute_read_note(args: dict, ctx: ToolContext) -> dict:
    """Read the full content of one note by relative path.

    `args["path"]` is resolved against the vault root and rejected if it escapes
    or lands in a configuration directory. Returns `{"path", "content"}`, or
    `{"error": ...}` if the path is unsafe or the note is missing.
    """
    path = str(args.get("path", "")).strip()
    target = _resolve_note(ctx, path)
    if isinstance(target, str):
        return {"error": target}
    if not target.is_file():
        return {"error": f"note not found: {path}"}
    try:
        return {"path": path, "content": target.read_text(encoding="utf-8")}
    except UnicodeDecodeError:
        # A file under the vault that is not UTF-8 (an image, a binary) would
        # raise through the route as a 500. It is simply not a readable note.
        return {"error": f"note is not valid UTF-8 text: {path}"}


def execute_search_vault(args: dict, ctx: ToolContext) -> dict:
    """Hybrid semantic + keyword search over the vault index.

    `args["query"]` is the free-text query; optional `args["k"]` bounds the result
    count and is clamped to `MAX_SEARCH_RESULTS`. Returns `{"results": [...]}`.
    """
    query = str(args.get("query", "")).strip()
    # Clamp both ends. An upper bound alone let `k=-1` through, and Python reads
    # a negative slice as "all but the last n", so one call could return nearly
    # the whole vault — with up to 1600 chars of note text per result.
    try:
        requested = int(args.get("k", 5))
    except (TypeError, ValueError):
        requested = 5
    k = max(1, min(requested, MAX_SEARCH_RESULTS))
    return {"results": ctx.index.search(query, k)}
