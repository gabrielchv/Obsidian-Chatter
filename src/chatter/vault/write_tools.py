from __future__ import annotations

import difflib
from datetime import date
from pathlib import Path

import yaml

from chatter.models import NoteChange, NoteKind
from chatter.vault.context import ToolContext

FORBIDDEN_PARTS = {".obsidian", ".trash", "Templates", "copilot", ".git"}

CREATE_NOTE_SPEC = {
    "type": "function",
    "name": "create_note",
    "description": "Create a new markdown note in the vault. Place it in the right PARA folder "
    "(1_Projects/, 2_Areas/, 3_Resources/). A frontmatter block with 'type' and 'creation date' "
    "is added automatically. Fails if the note already exists.",
    "parameters": {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Relative path like '3_Resources/Foo.md'"},
            "content": {"type": "string", "description": "Markdown body of the note"},
            "title": {"type": "string", "description": "Optional H1 title"},
        },
        "required": ["path", "content"],
        "additionalProperties": False,
    },
}

APPEND_NOTE_SPEC = {
    "type": "function",
    "name": "append_note",
    "description": (
        "Append a section to an existing note. Use this to update a note with new context."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Relative path like '2_Areas/Body Training.md'",
            },
            "text": {"type": "string", "description": "Markdown to append"},
            "heading": {
                "type": "string",
                "description": "Optional heading level 2 for the section",
            },
        },
        "required": ["path", "text"],
        "additionalProperties": False,
    },
}

EDIT_NOTE_SPEC = {
    "type": "function",
    "name": "edit_note",
    "description": (
        "Replace an exact substring inside a note. Prefer append_note for adding "
        "context; use this only for targeted corrections."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Relative path"},
            "old": {"type": "string", "description": "Exact text to find"},
            "new": {"type": "string", "description": "Replacement text"},
        },
        "required": ["path", "old", "new"],
        "additionalProperties": False,
    },
}


def _safe_path(ctx: ToolContext, path: str) -> Path:
    path = str(path).strip()
    if not path.endswith(".md"):
        path += ".md"
    # Resolve the root too. `target.relative_to(unresolved root)` raises for
    # every path when `VAULT_DIR` is (or contains) a symlink — e.g.
    # /tmp/vaultlink -> /data/vault, or /tmp on macOS — so every write failed
    # with "not in the subpath", while read_note (which resolves the root) worked.
    # The `startswith` check had no separator boundary; `relative_to` is the real
    # containment test.
    root = ctx.repo.root.resolve()
    target = (ctx.repo.root / path).resolve()
    try:
        relative = target.relative_to(root)
    except ValueError:
        raise ValueError("path escapes the vault") from None
    if any(part in FORBIDDEN_PARTS for part in relative.parts):
        raise ValueError(f"refusing to write into {relative.parts[0]}")
    return target


def _relative(ctx: ToolContext, target: Path) -> str:
    """`target` relative to the resolved vault root (the change-log key)."""
    return str(target.resolve().relative_to(ctx.repo.root.resolve()))


def _render(path: Path, content: str, title: str | None, extra_fm: dict | None = None) -> str:
    fm: dict = {"type": "note", "creation date": date.today().isoformat()}
    if extra_fm:
        fm.update({k: v for k, v in extra_fm.items() if v})
    body = content.strip()
    if title and not body.startswith("# "):
        body = f"# {title}\n\n{body}"
    fm_yaml = yaml.safe_dump(fm, sort_keys=False, allow_unicode=True).strip()
    return f"---\n{fm_yaml}\n---\n\n{body}\n"


def _diff_summary(before: str, after: str) -> str:
    diff = list(
        difflib.unified_diff(
            before.splitlines(), after.splitlines(), lineterm="", n=0
        )
    )
    added = sum(1 for line in diff if line.startswith("+") and not line.startswith("+++"))
    removed = sum(1 for line in diff if line.startswith("-") and not line.startswith("---"))
    return f"{added} added, {removed} removed"


def _commit(ctx: ToolContext, change: NoteChange) -> dict:
    try:
        sha = ctx.repo.commit_and_push(f"chatter: {change.kind} {change.path}")
    except Exception as e:
        # The file is already on disk (the write happened before the commit).
        # Raising here used to leave it written but invisible: `change_log`
        # recorded only after a successful commit, and the index was rebuilt only
        # when the tool result had no error — so `/changes` was empty and the
        # note could not be found by search until the next successful write.
        # Record it and flag it written so the index still picks it up.
        ctx.change_log.record(change)
        return {
            "ok": False,
            "written": True,
            "path": change.path,
            "kind": change.kind,
            "error": f"note written but commit failed: {e}",
        }
    change.commit = sha
    ctx.change_log.record(change)
    return {
        "ok": True,
        "path": change.path,
        "kind": change.kind,
        "diff": _diff_summary(change.before, change.after),
        "commit": sha,
    }


def execute_create_note(args: dict, ctx: ToolContext) -> dict:
    try:
        target = _safe_path(ctx, args["path"])
    except ValueError as e:
        return {"error": str(e)}
    if target.exists():
        return {"error": f"note already exists: {args['path']} — use append_note or edit_note"}
    content = str(args.get("content", "")).strip()
    if not content:
        return {"error": "content is empty"}
    rendered = _render(target, content, args.get("title"))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(rendered, encoding="utf-8")
    change = NoteChange(
        path=_relative(ctx, target), kind=NoteKind.created, after=rendered
    )
    return _commit(ctx, change)


def execute_append_note(args: dict, ctx: ToolContext) -> dict:
    try:
        target = _safe_path(ctx, args["path"])
    except ValueError as e:
        return {"error": str(e)}
    if not target.exists():
        return {"error": f"note not found: {args['path']}"}
    before = target.read_text(encoding="utf-8")
    text = str(args.get("text", "")).strip()
    if not text:
        return {"error": "text is empty"}
    heading = args.get("heading")
    section = f"\n\n## {heading}\n\n{text}" if heading else f"\n\n{text}"
    after = before.rstrip() + section + "\n"
    target.write_text(after, encoding="utf-8")
    change = NoteChange(
        path=_relative(ctx, target),
        kind=NoteKind.appended,
        before=before,
        after=after,
    )
    return _commit(ctx, change)


def execute_edit_note(args: dict, ctx: ToolContext) -> dict:
    try:
        target = _safe_path(ctx, args["path"])
    except ValueError as e:
        return {"error": str(e)}
    if not target.exists():
        return {"error": f"note not found: {args['path']}"}
    before = target.read_text(encoding="utf-8")
    old = str(args.get("old", ""))
    new = str(args.get("new", ""))
    if not old:
        return {"error": "old text is empty"}
    count = before.count(old)
    if count == 0:
        return {
            "error": f"text not found in {args['path']}",
            "hint": "copy the exact text from read_note — do not paraphrase",
        }
    if count > 1:
        return {"error": f"text matches {count} times; include more surrounding context"}
    after = before.replace(old, new, 1)
    target.write_text(after, encoding="utf-8")
    change = NoteChange(
        path=_relative(ctx, target),
        kind=NoteKind.edited,
        before=before,
        after=after,
    )
    return _commit(ctx, change)
