import secrets
import time
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from .auth import change, digest
from .commerce import summary
from .database import orders, previews

STAGES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")


def preview(conn, user, second=False):
    if not user.cart:
        raise HTTPException(409, "Cart is empty")
    snapshot = summary(conn, user, user.cart)
    token = secrets.token_urlsafe(32)
    expiry = int(time.time()) + 300
    conn.execute(previews.delete().where(previews.c.user_id == user.id))
    conn.execute(previews.insert().values(user_id=user.id, version=user.version,
        digest=digest(token), snapshot=snapshot, expires=expiry, second_step=second))
    return {**snapshot, "confirmation_id": token, "expires_at": expiry,
            "requires_double_confirmation": snapshot["total"] > 2000,
            "confirmation_step": 2 if second else 1}


def place(conn, user, confirmation_id):
    pending = conn.execute(select(previews).where(
        previews.c.user_id == user.id, previews.c.digest == digest(confirmation_id),
        previews.c.version == user.version, previews.c.expires > int(time.time())
    ).with_for_update()).first()
    if not pending:
        raise HTTPException(409, "Request a new preview before checkout")
    current = summary(conn, user, user.cart)
    if current != pending.snapshot:
        raise HTTPException(409, "Cart changed. Review a new preview")
    if current["total"] > 2000 and not pending.second_step:
        return {"status": "CONFIRM_AGAIN", **preview(conn, user, second=True)}
    order_id = uuid4().hex
    conn.execute(orders.insert().values(id=order_id, user_id=user.id,
                 snapshot=current, placed_at=int(time.time()), placed_seq=time.time_ns()))
    change(conn, user, cart={})
    return {"order_id": order_id, "status": "PLACED", **current}


def status(row, now):
    if row.cancelled:
        return "CANCELLED"
    return STAGES[min(4, max(0, (now - row.placed_at) // 30))]


def track(conn, user, order_id, cancel=False):
    row = conn.execute(select(orders).where(
        orders.c.id == order_id, orders.c.user_id == user.id)).first()
    if not row:
        raise HTTPException(404, "Order not found")
    stage = status(row, int(time.time()))
    if cancel:
        if stage not in STAGES[:2]:
            raise HTTPException(409, "Cancellation window closed")
        conn.execute(orders.update().where(orders.c.id == row.id,
                     orders.c.user_id == user.id).values(cancelled=True))
        stage = "CANCELLED"
    return {"order_id": row.id, "status": stage, "placed_at": row.placed_at, **row.snapshot}
