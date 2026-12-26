"""Add-only group links and optional city-level weather data."""
import math
import os
import secrets
import time

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from . import auth, commerce
from .database import dishes, invitations, restaurants, users

router = APIRouter(prefix="/api")
HOST = Depends(auth.account, scope="function")


@router.get("/group")
def status(ctx=HOST):
    conn, user, _ = ctx
    row = conn.execute(select(invitations).where(
        invitations.c.user_id == user.id, invitations.c.expires > int(time.time())
    )).first()
    if not row:
        return {"active": False, "expires": None, "restaurant_id": None}
    return {"active": True, "expires": row.expires, "restaurant_id": row.restaurant_id}


@router.post("/group")
def invite(ctx=HOST):
    conn, user, _ = ctx
    cart = commerce.summary(conn, user, user.cart)
    if not cart["items"]:
        raise HTTPException(409, "Select a restaurant by adding a dish first")
    code = secrets.token_urlsafe(32)
    expiry = int(time.time()) + 1800
    conn.execute(invitations.delete().where(invitations.c.user_id == user.id))
    conn.execute(invitations.insert().values(user_id=user.id, digest=auth.digest(code),
                 restaurant_id=cart["restaurant_id"], expires=expiry))
    return {"code": code, "expires": expiry}


@router.delete("/group")
def revoke(ctx=HOST):
    conn, user, _ = ctx
    conn.execute(invitations.delete().where(invitations.c.user_id == user.id))
    return {"closed": True}


class Guest(auth.Inputs):
    code: str = Field(min_length=32, max_length=64)
    diet: auth.Diet = "veg"
    allergens: list[auth.Allergen] = Field(default_factory=list, max_length=7)
    dish_id: str | None = Field(None, pattern=r"^D[0-9]{4}$")


@router.post("/group/menu")
def contribute(body: Guest, request: Request):
    """Guest access cannot read host identity, address, order history or approval."""
    auth.check_rate_limit(request, "group_menu", int(os.getenv("GROUP_RATE_LIMIT", "120")))
    with request.app.state.db.begin() as conn:
        if conn.dialect.name == "sqlite":
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        invalid = HTTPException(410, "This invitation is closed or expired")
        lookup = select(invitations).where(invitations.c.digest == auth.digest(body.code))
        uid = conn.scalar(lookup.with_only_columns(invitations.c.user_id))
        if not uid:
            raise invalid
        # Always lock the account first, in the same order as host checkout.
        owner = conn.execute(select(users).where(users.c.id == uid).with_for_update()).first()
        link = conn.execute(lookup.with_for_update()).first()
        if not owner or not link or link.expires <= time.time():
            raise invalid
        cart = commerce.summary(conn, owner, owner.cart)
        if cart["restaurant_id"] != link.restaurant_id:
            raise invalid
        name = conn.scalar(select(restaurants.c.name).where(restaurants.c.id == link.restaurant_id))
        rows = conn.execute(select(dishes).where(
            dishes.c.restaurant_id == link.restaurant_id).order_by(dishes.c.id))
        items = [dict(d._mapping) for d in rows
                 if commerce.suitable(d, body.diet, body.allergens)
                 and commerce.suitable(d, owner.profile["diet"], owner.profile["allergens"])
                 and d.price + cart["total"] <= owner.profile["budget"]]
        if body.dish_id is not None:
            if not any(item["id"] == body.dish_id for item in items):
                raise HTTPException(409, "Dish unavailable within the group limits")
            commerce.edit(conn, owner, body.dish_id, 1, True)
            return {"added": body.dish_id}
        return {"restaurant": name, "items": items}


_weather = {}


@router.get("/weather/{city}")
async def weather(city: str):
    if city not in auth.CENTRES:
        raise HTTPException(404, "Unsupported city")
    now = time.monotonic()
    if city in _weather and now < _weather[city][0]:
        return _weather[city][1]
    lat, lng = auth.CENTRES[city]
    headers = {"User-Agent": "TwiggyGenie/1.0 (https://github.com/Shanu1110/twiggy-genie)"}
    async with httpx.AsyncClient(timeout=8, headers=headers) as http:
        try:
            response = await http.get("https://api.open-meteo.com/v1/forecast", params={
                "latitude": lat, "longitude": lng, "current": "temperature_2m,precipitation"})
            response.raise_for_status()
            data = response.json()["current"]
            temp, rain = float(data["temperature_2m"]), float(data["precipitation"])
            if not (math.isfinite(temp) and math.isfinite(rain)):
                raise ValueError
            result = {"celsius": temp, "rain_mm": rain}
            _weather[city] = (now + 900, result)
            return result
        except (httpx.HTTPError, KeyError, ValueError, TypeError):
            pass
        # Shared cloud egress IPs can be rate-limited by Open-Meteo; fall back to MET Norway.
        try:
            response = await http.get("https://api.met.no/weatherapi/locationforecast/2.0/compact",
                                      params={"lat": lat, "lon": lng})
            response.raise_for_status()
            entry = response.json()["properties"]["timeseries"][0]["data"]
            temp = float(entry["instant"]["details"]["air_temperature"])
            rain = float(entry.get("next_1_hours", {}).get("details", {}).get("precipitation_amount", 0.0))
            if not (math.isfinite(temp) and math.isfinite(rain)):
                raise ValueError
            result = {"celsius": temp, "rain_mm": rain, "source": "MET Norway"}
            _weather[city] = (now + 900, result)
            return result
        except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError):
            return {"unavailable": True}
