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
