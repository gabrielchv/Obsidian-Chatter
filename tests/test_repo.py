from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from chatter.vault.repo import VaultError, VaultRepo

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None, reason="git not installed"
)


@pytest.fixture
def remote(tmp_path: Path) -> Path:
    bare = tmp_path / "remote.git"
    subprocess.run(
        ["git", "init", "--bare", "--initial-branch=main", str(bare)],
        check=True, capture_output=True,
    )
    # Seed an initial commit so the remote has a `main` branch.
    seed = tmp_path / "seed"
    seed.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=seed, check=True, capture_output=True)
    (seed / "README.md").write_text("vault\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=seed, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-m", "init"],
        cwd=seed, check=True, capture_output=True,
    )
    subprocess.run(["git", "remote", "add", "origin", str(bare)], cwd=seed, check=True, capture_output=True)
    subprocess.run(["git", "push", "-u", "origin", "main"], cwd=seed, check=True, capture_output=True)
    return bare


def _clone(url: str, workdir: Path) -> VaultRepo:
    repo = VaultRepo(url, "", "main", str(workdir))
    repo.clone_or_pull()
    return repo


def test_clone_commit_push_roundtrip(tmp_path: Path, remote: Path):
    r1 = _clone(f"file://{remote}", tmp_path / "a")
    assert r1.is_git
    (r1.root / "note.md").write_text("hello\n", encoding="utf-8")
    head = r1.commit_and_push("chatter: test")
    assert len(head) >= 7

    # second clone sees the committed note
    r2 = _clone(f"file://{remote}", tmp_path / "b")
    assert (r2.root / "note.md").exists()


def test_pull_gets_remote_change(tmp_path: Path, remote: Path):
    r1 = _clone(f"file://{remote}", tmp_path / "a")
    r2 = _clone(f"file://{remote}", tmp_path / "b")

    (r1.root / "x.md").write_text("one\n", encoding="utf-8")
    r1.commit_and_push("from a")

    r2.pull()
    assert (r2.root / "x.md").read_text(encoding="utf-8") == "one\n"


def test_revert_last(tmp_path: Path, remote: Path):
    r = _clone(f"file://{remote}", tmp_path / "a")
    (r.root / "y.md").write_text("keep\n", encoding="utf-8")
    r.commit_and_push("base")

    (r.root / "y.md").write_text("change\n", encoding="utf-8")
    r.commit_and_push("chatter: change")

    r.revert_last()
    assert (r.root / "y.md").read_text(encoding="utf-8") == "keep\n"


def test_dev_mode_without_git(tmp_path: Path):
    repo = VaultRepo("", "", "main", str(tmp_path / "vault"))
    repo.root.mkdir(parents=True, exist_ok=True)
    assert not repo.is_git
    assert repo.commit_and_push("x") == "local"
    with pytest.raises(VaultError):
        repo.revert_last()


def test_clone_failure_message_does_not_contain_the_token():
    """`auth_url` embeds the PAT in the argv, and `_run` puts the argv into the
    error message — so a failed clone used to leak the token into logs."""
    import tempfile

    from chatter.vault.repo import VaultError, VaultRepo

    token = "[redacted]"
    with tempfile.TemporaryDirectory() as tmp:
        repo = VaultRepo(
            "https://github.com/nonexistent-xyz-abc/private-vault.git",
            token,
            "main",
            f"{tmp}/vault",
        )
        try:
            repo.clone_or_pull()
        except VaultError as error:
            message = str(error)
        else:
            raise AssertionError("expected the clone to fail")

    assert token not in message
    assert "***" in message


def test_undo_refuses_to_revert_a_commit_chatter_did_not_make(tmp_path: Path, remote: Path):
    """The vault is shared; a commit pulled from another device can be HEAD, and
    undo must not revert someone else's edit."""
    r = _clone(f"file://{remote}", tmp_path / "a")
    (r.root / "theirs.md").write_text("made elsewhere\n", encoding="utf-8")
    # A commit not made by chatter (no `chatter:` prefix).
    r._run(["git", "add", "-A"])
    r._run(["git", "-c", "user.name=other", "-c", "user.email=o@o", "commit", "-m", "edit from laptop"])
    r._run(["git", "push"])

    with pytest.raises(VaultError, match="not a chatter commit"):
        r.revert_last()


def test_undo_reverts_the_last_note_change_not_a_chat_commit(tmp_path: Path, remote: Path):
    """Chat messages create commits too, so HEAD is often a chat commit; undo
    must revert the note change the log recorded, not the transcript."""
    from chatter.models import NoteChange, NoteKind
    from chatter.vault.diff import ChangeLog

    r = _clone(f"file://{remote}", tmp_path / "a")
    (r.root / "note.md").write_text("edited\n", encoding="utf-8")
    note_sha = r.commit_and_push("chatter: note edit")

    log = ChangeLog(r)
    log.record(NoteChange(path="note.md", kind=NoteKind.edited, commit=note_sha))

    # A chat message commits on top.
    (r.root / "Chats").mkdir(exist_ok=True)
    (r.root / "Chats" / "c1.md").write_text("# chat\n", encoding="utf-8")
    r.commit_and_push("chatter: chat c1")

    log.undo_last()

    # The note edit was reverted; the chat file is still present.
    assert not (r.root / "note.md").exists()
    assert (r.root / "Chats" / "c1.md").exists()


def test_a_second_undo_reverts_the_previous_change(tmp_path: Path, remote: Path):
    from chatter.models import NoteChange, NoteKind
    from chatter.vault.diff import ChangeLog

    r = _clone(f"file://{remote}", tmp_path / "a")
    (r.root / "one.md").write_text("one\n", encoding="utf-8")
    sha1 = r.commit_and_push("chatter: note one")
    (r.root / "two.md").write_text("two\n", encoding="utf-8")
    sha2 = r.commit_and_push("chatter: note two")

    log = ChangeLog(r)
    log.record(NoteChange(path="one.md", kind=NoteKind.created, commit=sha1))
    log.record(NoteChange(path="two.md", kind=NoteKind.created, commit=sha2))

    log.undo_last()
    assert not (r.root / "two.md").exists()
    log.undo_last()
    assert not (r.root / "one.md").exists()
