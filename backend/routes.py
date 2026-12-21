from fastapi import APIRouter, Depends, Query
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
           exclude: list[Allergen] = Query(default_factory=list), ctx=Depends(account, scope="function")):
    conn, user, _ = ctx
    return commerce.search(conn, user.profile, cuisine, diet, max_price,
                           min_rating, max_eta, min_spice, exclude)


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
