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

    def _write_all(self, entries: list[dict]) -> None:
        self.path.write_text(
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries),
            encoding="utf-8",
        )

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
        entries = self.list()
        for index in range(len(entries) - 1, -1, -1):
            sha = entries[index].get("commit")
            if sha:
                head = self.repo.revert_commit(sha)
                # The change is undone; dropping its entry makes a second undo
                # revert the previous change instead of trying to revert the
                # same commit twice (which fails in git). Drop the entry that
                # was actually reverted, not merely the last one.
                entries.pop(index)
                self._write_all(entries)
                return {"ok": True, "head": head}
        head = self.repo.revert_last()
        return {"ok": True, "head": head}
