from __future__ import annotations

from pathlib import Path

import pytest

from chatter.vault.context import ToolContext
from chatter.vault.diff import ChangeLog
from chatter.vault.embeddings import DummyEmbedder
from chatter.vault.index import VaultIndex
from chatter.vault.read_tools import execute_read_note
from chatter.vault.repo import VaultRepo
from chatter.vault.write_tools import (
    _render,
    execute_append_note,
    execute_create_note,
    execute_edit_note,
)


def test_render_dedupes_title_h1():
    out = _render(Path("x.md"), "# Foo\n\nbody", title="Foo")
    assert out.count("# Foo") == 1


@pytest.fixture
def ctx(tmp_path: Path) -> ToolContext:
    repo = VaultRepo("", "", "main", str(tmp_path / "vault"))
    repo.root.mkdir(parents=True, exist_ok=True)
    (repo.root / "3_Resources").mkdir()
    index = VaultIndex(DummyEmbedder(dim=16))
    index.build(repo.root)
    return ToolContext(index=index, repo=repo, change_log=ChangeLog(repo))


def test_create_note_roundtrip(ctx: ToolContext):
    res = execute_create_note(
        {"path": "3_Resources/DeepSeek.md", "content": "V4 has a 1M context.", "title": "DeepSeek V4"},
        ctx,
    )
    assert res["ok"], res
    note = ctx.repo.root / "3_Resources" / "DeepSeek.md"
    content = note.read_text(encoding="utf-8")
    assert content.startswith("---")
    assert "type: note" in content
    assert "# DeepSeek V4" in content
    assert "V4 has a 1M context." in content


def test_create_existing_fails(ctx: ToolContext):
    (ctx.repo.root / "3_Resources" / "X.md").write_text("---\ntype: note\n---\n\nbody\n", encoding="utf-8")
    res = execute_create_note({"path": "3_Resources/X.md", "content": "y"}, ctx)
    assert res["error"]


def test_append_note(ctx: ToolContext):
    target = ctx.repo.root / "3_Resources" / "X.md"
    target.write_text("# X\n\nalpha\n", encoding="utf-8")
    res = execute_append_note(
        {"path": "3_Resources/X.md", "text": "beta", "heading": "More"}, ctx
    )
    assert res["ok"]
    content = target.read_text(encoding="utf-8")
    assert "## More" in content
    assert "beta" in content
    assert "alpha" in content


def test_edit_note_requires_exact_text(ctx: ToolContext):
    target = ctx.repo.root / "3_Resources" / "X.md"
    target.write_text("# X\n\nold sentence here\n", encoding="utf-8")
    res = execute_edit_note(
        {"path": "3_Resources/X.md", "old": "old sentence", "new": "new sentence"}, ctx
    )
    assert res["ok"]
    assert "new sentence here" in target.read_text(encoding="utf-8")
    res2 = execute_edit_note(
        {"path": "3_Resources/X.md", "old": "not present", "new": "x"}, ctx
    )
    assert res2["error"]


def test_forbidden_dir_refused(ctx: ToolContext):
    res = execute_create_note({"path": "Templates/bad.md", "content": "x"}, ctx)
    assert res["error"]


def test_path_escape_refused(ctx: ToolContext):
    res = execute_read_note({"path": "../../etc/passwd"}, ctx)
    assert res["error"]

