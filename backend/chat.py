"""Authenticated chat turns with durable, per-account state and redacted SSE events."""
import asyncio
import json
import os
import time
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import Field
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from . import auth, guardrails, hinglish
from .database import conversations
from .genie import build_graph

router = APIRouter(prefix="/api")


class Message(auth.Inputs):
    message: str = Field(min_length=1, max_length=800, pattern=r"\S")


class Rejected(Exception):
    pass


def reserve(db, key, lease):
    with auth.transaction(db, key, True) as (conn, user, _):
        table = conversations
        row = conn.execute(select(table).where(table.c.user_id == user.id)).first()
        now = int(time.time())
        if row and row.busy_until > now:
            raise HTTPException(409, "Please wait for the previous reply")
        memory = dict(row.memory) if row else {}
        if memory.get("pending") and memory.get("pending_expires", 0) <= now:
            memory.pop("pending", None)
            memory.pop("pending_expires", None)
        stmt = table.update().where(table.c.user_id == user.id) if row else table.insert()
        # Preserve structured memory during the lease so a crashed turn cannot wipe session exclusions.
        conn.execute(stmt.values(user_id=user.id, memory=memory, lease=lease, busy_until=now + 90))
        return user.id, memory


def finish(db, uid, lease, memory):
    with db.begin() as conn:
        conn.execute(conversations.update().where(
            conversations.c.user_id == uid, conversations.c.lease == lease
        ).values(lease="", busy_until=0, memory=memory))


async def respond(request, message, token, emit, stream_mode=False):
    db = request.app.state.db
    lease = uuid4().hex
    uid, memory = await run_in_threadpool(reserve, db, auth.digest(token), lease)
    saved = {}
    trace = []
    streamed_any = False

    def on_delta(chunk):
        nonlocal streamed_any
        if chunk:
            streamed_any = True
            emit("delta", {"text": chunk})

    try:
        async with asyncio.timeout(60), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=request.app),
            headers={"Authorization": "Bearer " + token},
            timeout=15, trust_env=False,
        ) as http, streamable_http_client(
            "http://127.0.0.1/mcp", http_client=http
        ) as (rx, tx, _), ClientSession(rx, tx) as session:
            await session.initialize()

            async def list_tools():
                return (await session.list_tools()).tools

            async def tool(name, **kwargs):
                start = time.perf_counter()
                emit("tool_start", {"name": name})
                result = await session.call_tool(name, kwargs)
                event = {"name": name, "ok": not result.isError,
                         "ms": round(1000 * (time.perf_counter() - start))}
                trace.append(event)
                emit("tool_end", event)
                if result.isError or result.structuredContent is None:
                    raise Rejected(name)
                return result.structuredContent

            try:
                raw_text = guardrails.sanitize(message)
                threat_kind, threat_reply = guardrails.classify_threat(raw_text)
                if threat_kind:
                    turn = {"kind": threat_kind, "reply": threat_reply,
                            "memory": ({"limits": memory["limits"]} if memory.get("limits") else {})}
                else:
                    normalized, hindi = hinglish.normalize(raw_text)
                    use_agent_stream = stream_mode and (not hindi) and bool(os.getenv("GROQ_API_KEY", "").strip()) \
                        and os.getenv("GROQ_AGENT_MODE", "extract").strip().lower() == "agent"
                    turn = await build_graph(
                        tool,
                        list_tools=list_tools,
                        on_delta=on_delta if use_agent_stream else None,
                        user_key=uid,
                    ).ainvoke({"text": normalized, "memory": memory})
                    if hindi:
                        turn["reply"] = hinglish.localize(turn)
            except Rejected as error:
                turn = {"kind": "blocked", "memory": ({"limits": memory["limits"]} if memory.get("limits") else {}),
                        "reply": {
                    "place_order": "That preview is invalid or expired. Review the cart before trying again.",
                    "cancel_order": "The order can no longer be cancelled.",
                }.get(str(error), "I couldn’t complete that change within the current cart and profile limits. "
                       "Please review the cart and budget.")}
            saved = turn.get("memory", {})
            return {**{k: turn[k] for k in ("reply", "kind", "usage", "cart", "order") if k in turn},
                    "tools": trace, "_streamed": streamed_any}
    except Exception as error:
        raise HTTPException(503, "Chat unavailable. Check order status before retrying.") from error
    finally:
        await asyncio.shield(run_in_threadpool(finish, db, uid, lease, saved))


def credential(auth_header=Depends(auth.bearer)):
    if not auth_header:
        raise HTTPException(401, "Sign in first")
    return auth_header.credentials


@router.post("/chat")
async def chat(request: Request, body: Message, token=Depends(credential)):
    auth.check_rate_limit(request, "chat", int(os.getenv("CHAT_RATE_LIMIT", "60")))
    result = await respond(request, body.message, token, lambda *_: None)
    result.pop("_streamed", None)
    return result


@router.post("/chat/stream")
async def stream(request: Request, body: Message, token=Depends(credential)):
    auth.check_rate_limit(request, "chat", int(os.getenv("CHAT_RATE_LIMIT", "60")))
    def validate():
        with auth.transaction(request.app.state.db, auth.digest(token), False):
            pass
    await run_in_threadpool(validate)

    async def events():
        queue = asyncio.Queue()

        def emit(name, data):
            queue.put_nowait((name, data))

        async def run():
            try:
                result = await respond(request, body.message, token, emit, stream_mode=True)
                already_streamed = result.pop("_streamed", False)
                if not already_streamed:
                    for word in result["reply"].split(" "):
                        emit("delta", {"text": word + " "})
                emit("result", result)
            except HTTPException as exc:
                emit("error", {"detail": exc.detail})
            finally:
                queue.put_nowait(None)

        task = asyncio.create_task(run())
        try:
            while (item := await queue.get()) is not None:
                name, data = item
                yield f"event: {name}\ndata: {json.dumps(data)}\n\n"
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
