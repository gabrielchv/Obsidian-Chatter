from __future__ import annotations

import asyncio
import hmac
import logging
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from chatter.agent.loop import run_turn
from chatter.agents.registry import AGENTS
from chatter.api.sse import event_done, event_error, event_start, sse
from chatter.config import (
    DEFAULT_EFFORT,
    EFFORTS,
    MODEL_ALIASES,
    get_settings,
    resolve_model,
    validate_effort,
)
from chatter.llm.deepseek import DeepSeekClient
from chatter.models import ChatMessage, Role
from chatter.vault.chats import ChatStore
from chatter.vault.context import ToolContext
from chatter.vault.diff import ChangeLog
from chatter.vault.embeddings import make_embedder
from chatter.vault.index import VaultIndex
from chatter.vault.read_tools import execute_list_notes, execute_read_note
from chatter.vault.repo import VaultRepo

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]
SKILLS_DIR = REPO_ROOT / "skills"
WEB_DIR = REPO_ROOT / "web"
CONVERSATION_TITLE_MAX_LEN = 48


class AppState:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self.ready = False
        self.repo: VaultRepo | None = None
        self.index: VaultIndex | None = None
        self.change_log: ChangeLog | None = None
        self.client: DeepSeekClient | None = None
        self.ctx: ToolContext | None = None
        self.chats: ChatStore | None = None


state = AppState()


def require_token(request: Request) -> None:
    settings = get_settings()

    # Fail closed. An unset `APP_TOKEN` used to disable authentication entirely,
    # so a misnamed secret or a blank `.env` exposed the vault: /notes returns
    # note bodies, POST /chat drives the model key and the write tools (which
    # commit and push), POST /undo reverts commits. A missing credential is a
    # configuration error, not permission to proceed.
    if not settings.app_token:
        raise HTTPException(
            status_code=503,
            detail="APP_TOKEN is not configured; refusing to serve unauthenticated",
        )

    presented = request.headers.get("authorization", "")
    expected = f"Bearer {settings.app_token}"
    # Constant-time comparison so a wrong token leaks neither contents nor length.
    if not hmac.compare_digest(presented, expected):
        raise HTTPException(status_code=401, detail="unauthorized")


async def ensure_state() -> None:
    if state.ready:
        return
    async with state._lock:
        if state.ready:
            return
        settings = get_settings()
        state.client = DeepSeekClient(settings)

        vault_root = settings.vault_dir
        if settings.vault_git_url:
            repo = VaultRepo(
                settings.vault_git_url,
                settings.vault_git_token,
                settings.vault_git_branch,
                vault_root,
                ssh_key=settings.git_ssh_key,
            )
            repo.clone_or_pull()
        else:
            # No git remote: use a local folder (create it if absent) so chat,
            # web search, and skills still work without a vault.
            Path(vault_root).mkdir(parents=True, exist_ok=True)
            repo = VaultRepo("", "", "main", vault_root)

        index = VaultIndex(make_embedder(settings.embedding_model))
        index.build(repo.root)
        change_log = ChangeLog(repo)

        state.repo = repo
        state.index = index
        state.change_log = change_log
        state.ctx = ToolContext(index=index, repo=repo, change_log=change_log)
        state.chats = ChatStore(repo)
        state.ready = True


app = FastAPI(title="Chatter", docs_url="/docs")

TokenDep = Annotated[None, Depends(require_token)]


@app.get("/health")
async def health() -> dict:
    return {"ok": True, "ready": state.ready}


@app.get("/config")
async def config(_: TokenDep) -> dict:
    await ensure_state()
    settings = get_settings()
    return {
        "model": settings.deepseek_model,
        "web_search": settings.web_search,
        "vault_git": bool(settings.vault_git_url),
        "vault_dir": settings.vault_dir,
        "index_size": len(state.index.chunks) if state.index else 0,
        "models": dict(MODEL_ALIASES),
        "efforts": list(EFFORTS),
        "default_effort": DEFAULT_EFFORT,
        "agents": list(AGENTS.keys()),
    }


# Caps on the request body: the Pydantic model had none, so a client could send
# an arbitrarily long message or a huge history list to the model (and to the
# vault as the stored transcript).
MAX_MESSAGE_CHARS = 20_000
MAX_HISTORY_ITEMS = 200


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)
    history: list[ChatMessage] = Field(default_factory=list, max_length=MAX_HISTORY_ITEMS)
    model: str | None = None
    effort: str | None = None
    agent: str | None = None
    conversation_id: str | None = None


@app.post("/chat")
async def chat(req: ChatRequest, _: TokenDep) -> StreamingResponse:
    await ensure_state()
    settings = get_settings()
    client = state.client
    ctx = state.ctx
    if client is None or ctx is None:
        raise HTTPException(status_code=500, detail="vault not configured")
    # Validate a supplied conversation id before the response starts. An id
    # containing `..` or `/` raised ValueError from inside the SSE generator,
    # which had already sent `start` and then closed — the client saw a stream
    # that ended with no `done` and no explanation.
    if req.conversation_id:
        try:
            state.chats.get(req.conversation_id)
        except FileNotFoundError:
            pass  # a new conversation is created for this message
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err)) from err

    skills_dir = SKILLS_DIR if SKILLS_DIR.exists() else REPO_ROOT
    model = resolve_model(req.model, "") if req.model else None
    try:
        effort = validate_effort(req.effort) if req.effort else None
    except ValueError as err:
        # An unknown effort is a client error, not a server fault.
        raise HTTPException(status_code=400, detail=str(err)) from err

    async def gen() -> AsyncGenerator[str, None]:
        yield sse(event_start())
        done_sent = False
        try:
            cid = req.conversation_id
            final_text = ""
            if cid and state.chats is not None:
                try:
                    state.chats.get(cid)
                except FileNotFoundError:
                    cid = state.chats.create(req.message[:CONVERSATION_TITLE_MAX_LEN])["id"]

                # Always record the user turn. It used to sit inside the
                # `except FileNotFoundError`, so it was only saved when the
                # conversation was created on that request — every later message
                # in an existing conversation lost the user's side, and the
                # reloaded transcript showed only assistant replies.
                state.chats.append_message(cid, ChatMessage(role=Role.user, content=req.message))
            async for event in run_turn(
                req.message,
                req.history,
                client,
                ctx,
                settings,
                skills_dir,
                model=model,
                effort=effort,
                agent=req.agent,
            ):
                if event.get("type") == "text":
                    final_text += str(event.get("content", ""))
                if event.get("type") == "done":
                    done_sent = True
                yield sse(event)
            if cid and final_text and state.chats is not None:
                state.chats.append_message(
                    cid, ChatMessage(role=Role.assistant, content=final_text)
                )
        except Exception:
            # An unexpected error (vault commit on the user turn, an index rebuild,
            # a bug in a tool) escaped after `start` had been sent, so the stream
            # just closed — the client was left with no `done` and no explanation.
            logger.exception("chat stream failed")
            if not done_sent:
                yield sse(event_error("internal error"))
                yield sse(event_done())

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.get("/changes")
async def changes(_: TokenDep) -> dict:
    await ensure_state()
    if state.change_log is None:
        return {"changes": []}
    return {"changes": state.change_log.list()}


@app.post("/undo")
async def undo(_: TokenDep) -> JSONResponse:
    await ensure_state()
    if state.change_log is None or state.repo is None:
        raise HTTPException(status_code=400, detail="no vault git repo to undo")
    try:
        return JSONResponse(state.change_log.undo_last())
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)


class CreateConversation(BaseModel):
    title: str | None = None


@app.get("/conversations")
async def conversations(_: TokenDep) -> dict:
    await ensure_state()
    return {"conversations": state.chats.list()}


@app.post("/conversations")
async def create_conversation(req: CreateConversation, _: TokenDep) -> JSONResponse:
    await ensure_state()
    return JSONResponse(state.chats.create(req.title))


@app.get("/conversations/{chat_id}")
async def get_conversation(chat_id: str, _: TokenDep) -> dict:
    await ensure_state()
    try:
        chat = state.chats.get(chat_id)
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail="conversation not found") from err
    except ValueError as err:
        # ChatStore rejects an id containing `..` or `/` with ValueError; that is
        # a bad request, not a 500.
        raise HTTPException(status_code=400, detail=str(err)) from err
    return {
        "id": chat["id"],
        "title": chat["title"],
        "messages": [m.model_dump() for m in chat["messages"]],
    }


@app.delete("/conversations/{chat_id}")
async def delete_conversation(chat_id: str, _: TokenDep) -> dict:
    await ensure_state()
    try:
        state.chats.delete(chat_id)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    return {"ok": True}


@app.get("/notes")
async def notes(_: TokenDep) -> dict:
    await ensure_state()
    return {"notes": [{"path": p} for p in execute_list_notes({}, state.ctx)["notes"]]}


@app.get("/notes/{path:path}")
async def note(path: str, _: TokenDep) -> dict:
    await ensure_state()
    result = execute_read_note({"path": path}, state.ctx)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@app.get("/gitlog")
async def gitlog(_: TokenDep, limit: int = 20) -> dict:
    await ensure_state()
    # `git log -n <n>`: a negative or zero limit lists the whole history, so the
    # 20-entry default was not a cap at all. Clamp to [1, 200].
    bounded = max(1, min(limit, 200))
    return {"commits": state.repo.git_log(bounded)}


if WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
