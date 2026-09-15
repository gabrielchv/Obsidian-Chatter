from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel


class Role(StrEnum):
    user = "user"
    assistant = "assistant"


class ChatMessage(BaseModel):
    role: Role
    content: str


class NoteChange(BaseModel):
    path: str
    kind: str  # created | appended | edited
    before: str = ""
    after: str = ""
    commit: str = ""
