from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class Role(StrEnum):
    user = "user"
    assistant = "assistant"


class ChatMessage(BaseModel):
    role: Role
    content: str


class VaultNote(BaseModel):
    path: str
    title: str
    frontmatter: dict[str, Any] = Field(default_factory=dict)
    body: str


class NoteChange(BaseModel):
    path: str
    kind: str  # created | appended | edited
    before: str = ""
    after: str = ""
    commit: str = ""


class SearchResult(BaseModel):
    url: str = ""
    title: str = ""
    snippet: str = ""
    text: str = ""


class ToolCall(BaseModel):
    id: str = ""
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
