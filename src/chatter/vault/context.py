from __future__ import annotations

from dataclasses import dataclass

from chatter.vault.diff import ChangeLog
from chatter.vault.index import VaultIndex
from chatter.vault.repo import VaultRepo


@dataclass
class ToolContext:
    index: VaultIndex
    repo: VaultRepo
    change_log: ChangeLog
