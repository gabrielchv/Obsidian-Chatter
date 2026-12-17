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



# --- read_note containment -------------------------------------------------
#
# A bare `startswith` on the resolved path has two holes: no separator boundary
# (a sibling dir whose name extends the root name passes) and no notion of which
# file inside the vault is being read (`.git/config` holds the clone URL, which
# carries the vault PAT).

def _ctx_with_root(root: Path) -> ToolContext:
    repo = VaultRepo("", "", "main", str(root))
    index = VaultIndex(DummyEmbedder(dim=16))
    return ToolContext(index=index, repo=repo, change_log=ChangeLog(repo))


@pytest.fixture()
def vault_root(tmp_path: Path) -> Path:
    root = tmp_path / "vault"
    (root / "notes").mkdir(parents=True)
    (root / "notes" / "ok.md").write_text("# ok\n", encoding="utf-8")
    (root / ".git").mkdir()
    (root / ".git" / "config").write_text(
        '[remote "origin"]\n\turl = https://pat@github.com/u/v.git\n', encoding="utf-8"
    )
    return root


def test_read_note_reads_a_normal_note(vault_root):
    ctx = _ctx_with_root(vault_root)
    assert execute_read_note({"path": "notes/ok.md"}, ctx) == {
        "path": "notes/ok.md",
        "content": "# ok\n",
    }


def test_read_note_refuses_the_git_config_that_holds_the_token(vault_root):
    ctx = _ctx_with_root(vault_root)
    result = execute_read_note({"path": ".git/config"}, ctx)
    assert "error" in result
    assert "pat@github" not in str(result)


def test_read_note_refuses_a_sibling_directory_sharing_the_root_prefix(tmp_path, vault_root):
    sibling = tmp_path / "vault-private"
    sibling.mkdir()
    (sibling / "secret.md").write_text("SECRET", encoding="utf-8")

    ctx = _ctx_with_root(vault_root)
    result = execute_read_note({"path": "../vault-private/secret.md"}, ctx)
    assert result["error"] == "path escapes the vault"


def test_read_note_refuses_absolute_paths_outside_the_vault(vault_root):
    ctx = _ctx_with_root(vault_root)
    assert execute_read_note({"path": "/etc/passwd"}, ctx)["error"] == "path escapes the vault"


def test_read_note_refuses_an_escape_hidden_after_a_valid_prefix(vault_root):
    ctx = _ctx_with_root(vault_root)
    assert "error" in execute_read_note({"path": "notes/../../outside.md"}, ctx)


def test_read_note_requires_a_path(vault_root):
    ctx = _ctx_with_root(vault_root)
    assert execute_read_note({"path": "   "}, ctx)["error"] == "path is required"


# --- search_vault k clamping ----------------------------------------------

class _RecordingIndex:
    def __init__(self) -> None:
        self.k = None

    def search(self, query: str, k: int):
        self.k = k
        return []


@pytest.mark.parametrize("requested,expected", [(-1, 1), (0, 1), (1, 1), (5, 5), (500, 20)])
def test_search_vault_clamps_k_at_both_ends(requested, expected):
    from chatter.vault.read_tools import execute_search_vault

    index = _RecordingIndex()
    repo = object.__new__(VaultRepo)
    ctx = ToolContext(index=index, repo=repo, change_log=object.__new__(ChangeLog))
    execute_search_vault({"query": "x", "k": requested}, ctx)
    assert index.k == expected


def test_write_tools_work_when_the_vault_root_is_a_symlink(tmp_path):
    """`VAULT_DIR` is often a symlink (e.g. /tmp/vaultlink -> /data/vault, or the
    macOS /tmp -> /private/tmp). Containment compared the resolved target against
    the *unresolved* root and rejected every path."""
    real = tmp_path / "real-vault"
    (real / "notes").mkdir(parents=True)
    link = tmp_path / "vaultlink"
    link.symlink_to(real)

    repo = VaultRepo("", "", "main", str(link))
    ctx = ToolContext(index=None, repo=repo, change_log=ChangeLog(repo))

    result = execute_create_note(
        {"path": "notes/new", "content": "hello", "title": "New"}, ctx
    )

    assert "error" not in result, result
    assert (real / "notes" / "new.md").is_file()


def test_a_failed_commit_still_records_and_flags_the_write(tmp_path, monkeypatch):
    """The file is written before the commit; if the commit raises, the change
    was invisible to `/changes` and the index stayed stale."""
    from chatter.vault.repo import VaultError

    vault = tmp_path / "v"
    vault.mkdir()
    repo = VaultRepo("", "", "main", str(vault))
    monkeypatch.setattr(repo, "commit_and_push", lambda msg: (_ for _ in ()).throw(VaultError("push failed")))
    log = ChangeLog(repo)
    ctx = ToolContext(index=None, repo=repo, change_log=log)

    result = execute_create_note({"path": "notes/a", "content": "hello"}, ctx)

    assert result.get("written") is True
    assert "error" in result
    assert (vault / "notes" / "a.md").is_file()
    assert len(log.list()) == 1


def test_list_notes_skips_chats_and_node_modules(tmp_path):
    from chatter.vault.read_tools import execute_list_notes

    vault = tmp_path / "v"
    (vault / "notes").mkdir(parents=True)
    (vault / "Chats").mkdir()
    (vault / "node_modules" / "pkg").mkdir(parents=True)
    (vault / "notes" / "a.md").write_text("# A", encoding="utf-8")
    (vault / "Chats" / "c1.md").write_text("# chat", encoding="utf-8")
    (vault / "node_modules" / "pkg" / "README.md").write_text("pkg", encoding="utf-8")

    repo = VaultRepo("", "", "main", str(vault))
    ctx = ToolContext(index=None, repo=repo, change_log=None)

    notes = execute_list_notes({}, ctx)["notes"]
    assert notes == ["notes/a.md"]
