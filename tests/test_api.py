from __future__ import annotations

import os

os.environ.setdefault("APP_TOKEN", "test-token")
os.environ.setdefault("VAULT_DIR", "/tmp/test-chatter-vault")
os.environ.setdefault("VAULT_GIT_URL", "")

from fastapi.testclient import TestClient

from chatter.api.main import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_config_requires_token():
    r = client.get("/config")
    assert r.status_code == 401


def test_config_rejects_wrong_token():
    r = client.get("/config", headers={"Authorization": "Bearer wrong"})
    assert r.status_code == 401


def test_ui_served_at_root():
    r = client.get("/")
    assert r.status_code == 200
    assert "<!doctype html>" in r.text.lower()


AUTH = {"Authorization": "Bearer test-token"}


def test_config_fields():
    r = client.get("/config", headers=AUTH)
    assert r.status_code == 200
    j = r.json()
    assert "agents" in j and "chat" in j["agents"] and "paper" in j["agents"] and "extensive-search" in j["agents"]
    assert "models" in j and j["models"]["flash"] == "deepseek-v4-flash" and j["models"]["pro"] == "deepseek-v4-pro"
    assert "efforts" in j and "high" in j["efforts"]
    assert j["default_effort"] == "low"


def test_conversations_round_trip():
    r = client.post("/conversations", headers=AUTH, json={"title": "api test"})
    assert r.status_code == 200
    cid = r.json()["id"]
    assert cid
    r = client.get("/conversations", headers=AUTH)
    assert r.status_code == 200
    assert any(c["id"] == cid for c in r.json()["conversations"])
    r = client.get(f"/conversations/{cid}", headers=AUTH)
    assert r.status_code == 200
    assert r.json()["id"] == cid
    r = client.delete(f"/conversations/{cid}", headers=AUTH)
    assert r.status_code == 200


def test_notes_list():
    r = client.get("/notes", headers=AUTH)
    assert r.status_code == 200
    assert "notes" in r.json()
    assert isinstance(r.json()["notes"], list)


def test_gitlog_requires_no_git():
    r = client.get("/gitlog", headers=AUTH)
    assert r.status_code == 200
    assert "commits" in r.json()


def test_chat_persists_user_message_on_existing_conversation(monkeypatch):
    """A message sent into an existing conversation must be stored too.

    The user turn was only appended in the `except FileNotFoundError` branch, so
    it was saved only when the conversation was created on that request. Every
    later message lost the user's side of the transcript.
    """
    from chatter.api import main as api_main

    async def fake_run_turn(*args, **kwargs):
        yield {"type": "text", "content": "answer"}

    monkeypatch.setattr(api_main, "run_turn", fake_run_turn)

    # Initialise state (vault, chats) via a route that calls ensure_state.
    assert client.get("/config", headers=AUTH).status_code == 200

    created = client.post("/conversations", headers=AUTH, json={"title": "persist"})
    cid = created.json()["id"]

    response = client.post(
        "/chat",
        headers=AUTH,
        json={"message": "hello question", "conversation_id": cid},
    )
    assert response.status_code == 200

    messages = client.get(f"/conversations/{cid}", headers=AUTH).json()["messages"]
    roles = [(m["role"], m["content"]) for m in messages]
    assert ("user", "hello question") in roles
    assert ("assistant", "answer") in roles


def test_missing_app_token_fails_closed(monkeypatch):
    """An unset APP_TOKEN used to disable auth entirely, exposing every endpoint
    (vault notes, chat with write tools, undo) to anyone who could reach it."""
    from chatter.api import main as api_main

    monkeypatch.setattr(api_main, "get_settings", lambda: type("S", (), {"app_token": ""})())

    r = client.get("/notes", headers={"Authorization": "Bearer anything"})
    assert r.status_code == 503


def test_unknown_effort_is_400_not_500():
    """`validate_effort` raised ValueError out of the route, which FastAPI turns
    into a 500 — a client error reported as a server fault."""
    r = client.post("/chat", headers=AUTH, json={"message": "hi", "effort": "bogus"})
    assert r.status_code == 400


def test_traversal_conversation_id_is_400_not_500():
    r = client.get("/conversations/%2E%2E", headers=AUTH)
    assert r.status_code == 400


def test_gitlog_limit_is_clamped(monkeypatch):
    from chatter.api import main as api_main

    assert client.get("/config", headers=AUTH).status_code == 200
    captured = {}

    def fake_git_log(limit):
        captured["limit"] = limit
        return []

    monkeypatch.setattr(api_main.state.repo, "git_log", fake_git_log)
    client.get("/gitlog?limit=-1", headers=AUTH)
    assert captured["limit"] == 1
    client.get("/gitlog?limit=1000000", headers=AUTH)
    assert captured["limit"] == 200


def test_chat_with_a_traversal_conversation_id_is_400_before_streaming():
    """`conversation_id` is validated before the SSE response starts; otherwise
    the generator raises after `start` and the client gets a truncated stream."""
    assert client.get("/config", headers=AUTH).status_code == 200
    r = client.post("/chat", headers=AUTH, json={"message": "hi", "conversation_id": ".."})
    assert r.status_code == 400


def test_chat_request_bounds_are_enforced():
    """Unbounded message and history were accepted and forwarded to the model."""
    too_long = "x" * 20_001
    r = client.post("/chat", headers=AUTH, json={"message": too_long})
    assert r.status_code == 422
    assert client.post("/chat", headers=AUTH, json={"message": ""}).status_code == 422


def test_an_unexpected_error_in_the_stream_still_sends_done(monkeypatch):
    """An exception after `start` used to close the SSE stream with no `done`,
    leaving the client streaming forever."""
    from chatter.api import main as api_main

    async def boom(*args, **kwargs):
        raise RuntimeError("unexpected")
        yield  # pragma: no cover

    monkeypatch.setattr(api_main, "run_turn", boom)
    assert client.get("/config", headers=AUTH).status_code == 200

    r = client.post("/chat", headers=AUTH, json={"message": "hi"})
    assert r.status_code == 200
    assert '"type": "error"' in r.text
    assert '"type": "done"' in r.text
