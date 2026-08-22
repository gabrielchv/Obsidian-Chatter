# Chatter

Private chat with skills, connected to your Obsidian vault and the live web, powered by the
DeepSeek API.

- **Vault context**: hybrid local search (e5 embeddings + BM25) over your notes, updated
  automatically after every write.
- **Vault write-back**: the assistant saves new knowledge as proper PARA notes
  (wikilinks, frontmatter) and every change is a git commit you can undo.
- **Web research**: DeepSeek's server-side `web_search` plus a full-page fetch tool, with
  required source citations.
- **Skills**: `SKILL.md` skills (same format as Claude Code / opencode) loaded on demand.

See `deploy.md` for the Cloud Run deployment. Quick local start:

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
cp .env.example .env   # fill in keys
# dev: point VAULT_DIR at your vault folder (no git needed) for a local test:
#   VAULT_DIR=/home/gazerah/Documents/ObsidianVault/main
.venv/bin/uvicorn chatter.api.main:app --reload --port 8080
```

Then open http://localhost:8080 and enter `APP_TOKEN` in the top-right field.

## Layout

```
src/chatter/
  api/main.py          FastAPI + bearer auth + SSE + static UI
  agent/loop.py        tool-use loop (system prompt + skills + tools)
  llm/deepseek.py      DeepSeek Responses API (web_search + functions)
  skills/registry.py   SKILL.md loader
  vault/               repo (git bridge), index (hybrid RAG), read/write tools, change log
  web/fetch.py         full-page fetch + text extraction
web/                   chat UI (vanilla JS)
skills/                seed skills
```

## Tests

```bash
pytest -q && ruff check .
```
