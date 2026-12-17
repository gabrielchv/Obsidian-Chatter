from __future__ import annotations

import json

from chatter.models import NoteChange
from chatter.vault.repo import VaultRepo


class ChangeLog:
    """JSONL record of every vault change the agent makes.

    Stored beside the working copy (never inside the repo) so history is not
    polluted; undo rides on git revert of the chatter commit.
    """

    def __init__(self, repo: VaultRepo):
        self.repo = repo
        self.path = repo.root.with_name(f"{repo.root.name}.changes.jsonl")

    def record(self, change: NoteChange) -> None:
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(change.model_dump(), ensure_ascii=False) + "\n")

    def list(self) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.append(json.loads(line))
        return out

    def undo_last(self) -> dict:
        """Revert the most recent note change, not whatever commit is on top.

        Every assistant message commits to the vault too (`chatter: chat ...`),
        so HEAD is frequently a chat commit; reverting HEAD would undo the
        conversation transcript rather than the note the user is undoing.
        The change log records the commit sha for each note change, so revert
        that one; fall back to the latest chatter commit if the log is empty.
        """
        for change in reversed(self.list()):
            sha = change.get("commit")
            if sha:
                head = self.repo.revert_commit(sha)
                return {"ok": True, "head": head}
        head = self.repo.revert_last()
        return {"ok": True, "head": head}
