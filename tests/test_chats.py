from __future__ import annotations

from pathlib import Path

import pytest

from chatter.models import ChatMessage, Role
from chatter.vault.chats import ChatStore
from chatter.vault.repo import VaultRepo


@pytest.fixture
def store(tmp_path: Path) -> ChatStore:
    repo = VaultRepo("", "", "main", str(tmp_path))
    return ChatStore(repo)


def test_create_writes_file(store: ChatStore, tmp_path: Path):
    c = store.create("My chat")
    assert c["id"]
    assert c["title"] == "My chat"
    chats_dir = tmp_path / "Chats"
    assert chats_dir.exists()
    files = list(chats_dir.glob("*.md"))
    assert len(files) == 1
    content = files[0].read_text(encoding="utf-8")
    assert content.startswith("---")
    assert "type: chat" in content


def test_list_round_trip(store: ChatStore):
    store.create("A")
    store.create("B")
    items = store.list()
    assert len(items) == 2
    for item in items:
        assert item["id"]
        assert item["title"]
        assert set(item) == {"id", "title", "created", "updated"}


def test_append_and_get_messages(store: ChatStore):
    c = store.create("T")
    store.append_message(c["id"], ChatMessage(role=Role.user, content="hello there"))
    store.append_message(c["id"], ChatMessage(role=Role.assistant, content="hi, with\nnewlines"))
    g = store.get(c["id"])
    assert len(g["messages"]) == 2
    assert g["messages"][0].role == Role.user
    assert g["messages"][1].role == Role.assistant
    assert g["messages"][1].content == "hi, with\nnewlines"


def test_delete(store: ChatStore):
    c = store.create("D")
    store.delete(c["id"])
    assert store.list() == []
    assert not (store.root / f"{c['id']}.md").exists()


def test_get_missing_raises(store: ChatStore):
    with pytest.raises(FileNotFoundError):
        store.get("does-not-exist")


def test_a_malformed_chat_frontmatter_does_not_break_listing(tmp_path):
    from chatter.vault.chats import ChatStore
    from chatter.vault.repo import VaultRepo

    vault = tmp_path / "v"
    (vault / "Chats").mkdir(parents=True)
    (vault / "Chats" / "good.md").write_text(
        "---\ntype: chat\ntitle: Good\ncreated: '2026-01-01'\nupdated: '2026-01-02'\n---\n\n# Good\n",
        encoding="utf-8",
    )
    (vault / "Chats" / "broken.md").write_text("---\n: : not yaml [\n---\n\n# x\n", encoding="utf-8")

    store = ChatStore(VaultRepo("", "", "main", str(vault)))

    chats = store.list()  # must not raise
    assert any(c["id"] == "good" for c in chats)


def test_a_message_containing_a_block_marker_round_trips(store: ChatStore):
    """A message body that quotes the transcript markers used to be split into
    extra messages on read."""
    c = store.create("markers")
    body = "here is format:\n\n**user**: hi\n\n**assistant**: hello"
    store.append_message(c["id"], ChatMessage(role=Role.assistant, content=body))

    messages = store.get(c["id"])["messages"]
    assert len(messages) == 1
    assert messages[0].content == body
