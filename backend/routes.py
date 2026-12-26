import asyncio
import json
import time

from fastapi.responses import StreamingResponse
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from . import auth
from .database import orders

from fastapi import Request, APIRouter, Depends, Query
from pydantic import Field

from . import checkout, commerce
from .auth import Allergen, Diet, Inputs, account

router = APIRouter(prefix="/api")


class Quantity(Inputs):
    quantity: int = Field(ge=1, le=99, strict=True)


class Addition(Quantity):
    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    quantity: int = Field(default=1, ge=1, le=99, strict=True)


class Confirmation(Inputs):
    confirmation_id: str = Field(min_length=1, max_length=128)


@router.get("/search")
def search(cuisine: str | None = None, diet: Diet | None = None,
           max_price: int | None = Query(None, gt=0),
           min_rating: float = Query(0, ge=0, le=5),
           max_eta: int | None = Query(None, gt=0),
           min_spice: int = Query(0, ge=0, le=5),
           query: str | None = Query(None, max_length=80),
           exclude: list[Allergen] = Query(default_factory=list), ctx=Depends(account, scope="function")):
    conn, user, _ = ctx
    return commerce.search(conn, user.profile, cuisine, diet, max_price,
                           min_rating, max_eta, min_spice, exclude, query=query)


@router.get("/cart")
def view(ctx=Depends(account, scope="function")):
    conn, user, _ = ctx
    return commerce.summary(conn, user, user.cart)


@router.post("/cart/items")
def add(body: Addition, ctx=Depends(account, scope="function")):
    return commerce.edit(*ctx[:2], body.dish_id, body.quantity, increment=True)


@router.put("/cart/items/{dish_id}")
def update(dish_id: str, body: Quantity, ctx=Depends(account, scope="function")):
    return commerce.edit(*ctx[:2], dish_id, body.quantity)


@router.delete("/cart/items/{dish_id}")
def remove(dish_id: str, ctx=Depends(account, scope="function")):
    return commerce.edit(*ctx[:2], dish_id)


@router.delete("/cart")
def clear(ctx=Depends(account, scope="function")):
    return commerce.edit(*ctx[:2])


@router.post("/orders/preview")
def preview(ctx=Depends(account, scope="function")):
    return checkout.preview(*ctx[:2])


@router.post("/orders")
def order(body: Confirmation, ctx=Depends(account, scope="function")):
    return checkout.place(*ctx[:2], body.confirmation_id)


@router.get("/orders/{order_id}")
def track(order_id: str, ctx=Depends(account, scope="function")):
    return checkout.track(*ctx[:2], order_id)


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: str, ctx=Depends(account, scope="function")):
    return checkout.track(*ctx[:2], order_id, cancel=True)


@router.get("/orders")
def history(ctx=Depends(account, scope="function")):
    conn, user, _ = ctx
    now = int(time.time())
    rows = conn.execute(select(orders).where(orders.c.user_id == user.id)
                        .order_by(orders.c.placed_at.desc(),
                                  orders.c.placed_seq.desc().nullslast(),
                                  orders.c.id.desc()).limit(30))
    return [{"order_id": row.id, "status": checkout.status(row, now),
             "placed_at": row.placed_at, **row.snapshot} for row in rows.all()]


@router.get("/orders/{order_id}/events")
async def events(order_id: str, request: Request, credentials=Depends(auth.bearer)):
    key = auth.digest(credentials.credentials) if credentials else None

    def read():
        with auth.transaction(request.app.state.db, key, False) as (conn, user, _):
            return checkout.track(conn, user, order_id)

    initial = await run_in_threadpool(read)

    async def changes():
        yield ": ready " + " " * 2048 + "\n\n"
        item, prior = initial, None
        while True:
            if item["status"] != prior:
                prior = item["status"]
                yield f"data: {json.dumps(item)}\n\n"
            else:
                yield "event: heartbeat\ndata: {}\n\n"
            if prior in ("DELIVERED", "CANCELLED"):
                break
            await asyncio.sleep(3)
            try:
                item = await run_in_threadpool(read)
            except HTTPException:
                break

    return StreamingResponse(changes(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
