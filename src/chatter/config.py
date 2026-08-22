from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-v4-flash"

    vault_git_url: str = ""
    vault_git_branch: str = "main"
    vault_git_token: str = ""
    # Optional SSH private key for git remotes (multi-line, e.g. from a secret).
    git_ssh_key: str = ""

    app_token: str = ""
    vault_dir: str = "/tmp/vault"

    max_agent_turns: int = 12
    max_fetch_bytes: int = 512_000
    web_search: bool = True
    embedding_model: str = "intfloat/multilingual-e5-small"


MODEL_ALIASES: dict[str, str] = {
    "flash": "deepseek-v4-flash",
    "pro": "deepseek-v4-pro",
}

EFFORTS: tuple[str, ...] = ("low", "high", "max")
DEFAULT_EFFORT: str = "low"


def resolve_model(alias_or_id: str | None, default: str) -> str:
    if not alias_or_id:
        return default
    if alias_or_id in MODEL_ALIASES:
        return MODEL_ALIASES[alias_or_id]
    return alias_or_id


def validate_effort(effort: str | None, default: str = DEFAULT_EFFORT) -> str:
    if not effort:
        return default
    if effort not in EFFORTS:
        raise ValueError(f"invalid effort: {effort}")
    return effort


@lru_cache
def get_settings() -> Settings:
    return Settings()
