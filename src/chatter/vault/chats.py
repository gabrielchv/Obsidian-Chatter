from __future__ import annotations

import re
import secrets
from contextlib import suppress
from datetime import datetime
from pathlib import Path

import yaml

from chatter.models import ChatMessage, Role

_FM_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_BLOCK_SPLIT_RE = re.compile(r"\n\n(?=\*\*user\*\*:|\*\*assistant\*\*:)", re.DOTALL)
_BLOCK_RE = re.compile(r"^\*\*(user|assistant)\*\*: (.*)$", re.DOTALL)


class ChatStore:
    def __init__(self, repo):
        self.repo = repo
        self.root = repo.root / "Chats"

    def _safe(self, name: str) -> Path:
        name = str(name).strip()
        if "/" in name or ".." in name:
            raise ValueError("invalid chat id")
        return self.root / f"{name}.md"

    def create(self, title: str | None = None) -> dict:
        title = (title or "chat").strip()
        base = re.sub(r"[^a-z0-9-]+", "-", title.lower())
        chat_id = f"{base[:48]}-{secrets.token_hex(3)}"
        now = datetime.now().isoformat(timespec="seconds")
        fm = {"type": "chat", "title": title, "created": now, "updated": now}
        self.root.mkdir(parents=True, exist_ok=True)
        self._write(self._safe(chat_id), fm, f"# {title}\n")
        self.repo.commit_and_push(f"chatter: chat {chat_id}")
        return {"id": chat_id, "title": title, "created": now, "updated": now}

    def append_message(self, chat_id: str, message: ChatMessage) -> dict:
        path = self._safe(chat_id)
        if not path.exists():
            raise FileNotFoundError(chat_id)
        fm, body = self._read(path)
        fm["updated"] = datetime.now().isoformat(timespec="seconds")
        # Escape block markers inside the content. A message that quotes
        # "\n\n**user**:" (e.g. an assistant replying about this format, or a
        # pasted chat) would otherwise be split into extra messages on read.
        safe = message.content.replace("\n\n**user**:", "\n\n\\**user**:").replace(
            "\n\n**assistant**:", "\n\n\\**assistant**:"
        )
        body = f"{body.rstrip()}\n\n**{message.role}**: {safe}\n"
        self._write(path, fm, body)
        self.repo.commit_and_push(f"chatter: chat {chat_id}")
        return self.get(chat_id)

    def list(self) -> list[dict]:
        chats = []
        for path in sorted(self.root.glob("*.md")):
            fm, _ = self._read(path)
            if fm.get("type") != "chat":
                continue
            chats.append(
                {
                    "id": path.stem,
                    "title": fm.get("title"),
                    "created": fm.get("created"),
                    "updated": fm.get("updated"),
                }
            )
        return sorted(chats, key=lambda c: c["updated"] or "", reverse=True)

    def get(self, chat_id: str) -> dict:
        path = self._safe(chat_id)
        if not path.exists():
            raise FileNotFoundError(chat_id)
        fm, body = self._read(path)
        messages = []
        for block in _BLOCK_SPLIT_RE.split(body):
            m = _BLOCK_RE.match(block)
            if not m:
                continue
            text = m.group(2).rstrip().replace("\n\n\\**user**:", "\n\n**user**:").replace(
                "\n\n\\**assistant**:", "\n\n**assistant**:"
            )
            messages.append(ChatMessage(role=Role(m.group(1)), content=text))
        return {"id": chat_id, "title": fm.get("title"), "messages": messages}

    def delete(self, chat_id: str) -> None:
        path = self._safe(chat_id)
        with suppress(FileNotFoundError):
            path.unlink()
        self.repo.commit_and_push(f"chatter: delete chat {chat_id}")

    def _read(self, path: Path) -> tuple[dict, str]:
        text = path.read_text(encoding="utf-8")
        m = _FM_RE.match(text)
        if not m:
            return {}, text
        try:
            fm = yaml.safe_load(m.group(1)) or {}
        except yaml.YAMLError:
            # One malformed chat file must not take down `list()` (and the whole
            # conversations endpoint) for every other conversation.
            fm = {}
        if not isinstance(fm, dict):
            fm = {}
        return fm, text[m.end():]

    def _write(self, path: Path, fm: dict, body: str) -> None:
        fm_yaml = yaml.safe_dump(fm, sort_keys=False, allow_unicode=True).strip()
        path.write_text(f"---\n{fm_yaml}\n---\n\n{body}", encoding="utf-8")
