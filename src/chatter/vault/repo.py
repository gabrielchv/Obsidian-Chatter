from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

GIT_ENV = {
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_ASKPASS": "true",
    "GIT_CONFIG_NOSYSTEM": "1",
}


class VaultError(RuntimeError):
    pass


class VaultConflictError(VaultError):
    pass


class VaultRepo:
    """Git bridge to the Obsidian vault.

    The local machine pushes the vault via Obsidian Git to a private remote; this
    class clones/pulls that remote, and commits + pushes every write the agent
    makes. Git history is the review/undo mechanism.
    """

    def __init__(self, url: str, token: str, branch: str, workdir: str, ssh_key: str = ""):
        self.url = url
        self.token = token
        self.branch = branch
        self.root = Path(workdir)
        self.ssh_key = ssh_key.strip()

    @property
    def auth_url(self) -> str:
        if self.token and "://" in self.url:
            scheme, rest = self.url.split("://", 1)
            return f"{scheme}://{self.token}@{rest}"
        return self.url

    # -- lifecycle ---------------------------------------------------------

    def clone_or_pull(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self._setup_ssh()
        if (self.root / ".git").exists():
            self.pull()
            return
        tmp: Path | None = None
        if any(self.root.iterdir()):
            # Non-empty dir with no .git: clone into a sibling then move contents.
            tmp = Path(f"{self.root}.tmpclone")
            if tmp.exists():
                shutil.rmtree(tmp)
        target = tmp or self.root
        self._clone_into(target)
        if tmp is not None:
            for item in tmp.iterdir():
                shutil.move(str(item), str(self.root / item.name))
            shutil.rmtree(tmp)

    def _clone_into(self, target: Path) -> None:
        try:
            self._run(
                [
                    "git", "clone", "--depth", "1",
                    "--branch", self.branch,
                    self.auth_url, str(target),
                ]
            )
        except VaultError:
            # Branch may not exist yet (fresh remote). Clone default, then try checkout.
            self._run(["git", "clone", "--depth", "1", self.auth_url, str(target)])
            self._run(["git", "checkout", self.branch], ok_error=True)

    def pull(self) -> None:
        try:
            self._run(["git", "pull", "--rebase", "--autostash"])
        except VaultError:
            self._run(["git", "rebase", "--abort"], ok_error=True)
            raise VaultConflictError(
                "vault has local edits that conflict with cloud changes; "
                "resolved by keeping cloud state — review the vault for duplicates"
            ) from None

    def commit_and_push(self, message: str) -> str:
        if not self.is_git:
            return "local"
        self._run(["git", "add", "-A"])
        status = self._run(["git", "status", "--porcelain"]).strip()
        if not status:
            return self._head()
        self._run(
            [
                "git", "-c", "user.name=chatter", "-c", "user.email=chatter@local",
                "commit", "-m", message,
            ]
        )
        try:
            self._run(["git", "push"])
        except VaultError:
            self.pull()
            self._run(["git", "push"])
        return self._head()

    def revert_commit(self, commit: str) -> str:
        """Revert one chatter commit and push."""
        if not self.is_git:
            raise VaultError("no git repo to undo")
        # Undo is "revert the last thing chatter did", not "revert HEAD". The
        # vault is a shared repo: a change pulled from another device can be the
        # current HEAD, and reverting that on the user's behalf would undo an
        # edit they made elsewhere. Only a commit whose message is chatter's own
        # (`chatter: ...`) is eligible.
        subject = self._run(["git", "log", "-1", "--format=%s", commit]).strip()
        if not subject.startswith("chatter:"):
            raise VaultError(
                f"the commit is not a chatter commit ({subject!r}); refusing to revert it"
            )
        self._run(["git", "revert", "--no-edit", commit])
        self._run(["git", "push"])
        return self._head()

    def revert_last(self) -> str:
        """Revert the most recent chatter commit and push. No-op if HEAD is root."""
        if not self.is_git:
            raise VaultError("no git repo to undo")
        if self._count_commits() < 2:
            raise VaultError("nothing to revert")
        return self.revert_commit("HEAD")

    def git_log(self, limit: int = 20) -> list[dict]:
        out = self._run(
            [
                "git", "log", "-n", str(limit),
                "--format=%h\x1f%s\x1f%aI",
            ],
            ok_error=True,
        )
        rows = []
        for line in out.splitlines():
            parts = line.split("\x1f")
            if len(parts) >= 2:
                rows.append(
                    {
                        "hash": parts[0],
                        "subject": parts[1],
                        "date": parts[2] if len(parts) > 2 else "",
                    }
                )
        return rows

    # -- helpers -----------------------------------------------------------

    @property
    def is_git(self) -> bool:
        return (self.root / ".git").exists()

    def _setup_ssh(self) -> None:
        """Write the SSH private key and point git at it (Cloud Run has no agent)."""
        if not self.ssh_key:
            return
        ssh_dir = Path.home() / ".ssh"
        ssh_dir.mkdir(parents=True, exist_ok=True)
        key_file = ssh_dir / "id_chatter"
        key_file.write_text(self.ssh_key + "\n")
        key_file.chmod(0o600)
        self._run(
            [
                "git", "config", "--global", "core.sshCommand",
                f"ssh -o IdentitiesOnly=yes -i {key_file} -o StrictHostKeyChecking=accept-new",
            ]
        )

    def _head(self) -> str:
        return self._run(["git", "rev-parse", "--short", "HEAD"]).strip()

    def _count_commits(self) -> int:
        out = self._run(["git", "rev-list", "--count", "HEAD"], ok_error=True).strip()
        try:
            return int(out)
        except ValueError:
            return 0

    def _redact(self, text: str) -> str:
        """Replace the vault token with a placeholder wherever it appears.

        `auth_url` embeds the PAT in the clone URL, and `_run` puts the whole
        argv into the VaultError message on failure — so a failed clone raised
        `git clone https://<PAT>@github.com/... failed`, which uvicorn logs and
        a caller returning `str(e)` would hand to the client.
        """
        if not self.token:
            return text
        return text.replace(self.token, "***")

    def _run(self, args: list[str], ok_error: bool = False, timeout: int = 120) -> str:
        env = {**os.environ, **GIT_ENV}
        proc = subprocess.run(
            args, cwd=self.root, capture_output=True, text=True, env=env, timeout=timeout
        )
        if proc.returncode != 0 and not ok_error:
            raise VaultError(
                self._redact(f"git {' '.join(args)} failed: {proc.stderr.strip()[:400]}")
            )
        return proc.stdout
