"""Shared commerce rules. Call from an authenticated transaction."""
from math import asin, ceil, cos, radians, sin, sqrt

from fastapi import HTTPException
from sqlalchemy import select

from .auth import CENTRES, change
from .database import dishes, restaurants


def travel_minutes(profile, store):
    lat, lng = CENTRES[profile["city"]]
    if profile.get("lat") is not None:
        lat, lng = profile["lat"], profile["lng"]
    a = sin(radians(store.lat - lat) / 2) ** 2
    a += cos(radians(lat)) * cos(radians(store.lat)) * sin(radians(store.lng - lng) / 2) ** 2
    distance_km = 12742 * asin(sqrt(min(a, 1)))
    return ceil(distance_km * 60 / 25)


def suitable(dish, diet, allergens):
    allowed = {
        "jain": dish.jain_friendly and dish.veg_type == "veg",
        "veg": dish.veg_type == "veg",
        "eggetarian": dish.veg_type in ("veg", "egg"),
        "nonveg": True,
    }
    return allowed[diet] and not set(allergens).intersection(dish.allergens)


def search(conn, profile, cuisine=None, diet=None, max_price=None, min_rating=0,
           max_eta=None, min_spice=0, exclude=(), query=None):
    stmt = select(restaurants).where(
        restaurants.c.city == profile["city"], restaurants.c.is_open.is_(True),
        restaurants.c.rating >= min_rating)
    if cuisine:
        stmt = stmt.where(restaurants.c.cuisine == cuisine.strip().title())
    stores = {r.id: r for r in conn.execute(stmt)}
    results = {}
    needle = query.strip().lower() if query and query.strip() else None
    ceiling = min(profile["budget"], max_price or profile["budget"])
    stmt = select(dishes).where(dishes.c.restaurant_id.in_(stores),
                                dishes.c.price <= ceiling, dishes.c.spice_level >= min_spice)
    for d in conn.execute(stmt.order_by(dishes.c.id)):
        if not suitable(d, profile["diet"], profile["allergens"]):
            continue
        if not suitable(d, diet or profile["diet"], exclude):
            continue
        store = stores[d.restaurant_id]
        if needle and needle not in f"{d.name} {store.name} {store.cuisine}".lower():
            continue
        eta = travel_minutes(profile, store) + d.prep_minutes
        if max_eta is not None and eta > max_eta:
            continue
        result = results.setdefault(store.id, {
            "id": store.id, "name": store.name, "rating": store.rating,
            "cuisine": store.cuisine, "items": []})
        result["items"].append({**d._mapping, "eta_minutes": eta})
    return sorted(results.values(), key=lambda row: (-row["rating"], row["id"]))


def summary(conn, user, cart):
    result = {"items": [], "total": 0, "eta_minutes": 0, "restaurant_id": None}
    if not cart:
        return result
    profile = user.profile
    rows = conn.execute(select(dishes).where(
        dishes.c.id.in_(cart)).order_by(dishes.c.id).with_for_update(read=True)).all()
    if len(rows) != len(cart):
        raise HTTPException(404, "Unknown dish")
    if len({d.restaurant_id for d in rows}) != 1:
        raise HTTPException(409, "Use one restaurant per cart")
    store = conn.execute(select(restaurants).where(
        restaurants.c.id == rows[0].restaurant_id).with_for_update(read=True)).one()
    if not store.is_open or store.city != profile["city"]:
        raise HTTPException(409, "Restaurant closed or outside delivery city")
    result["restaurant_id"] = store.id
    for d in rows:
        if not suitable(d, profile["diet"], profile["allergens"]):
            raise HTTPException(409, "Dish conflicts with diet or allergens")
        qty = cart[d.id]
        if not 1 <= qty <= 99:
            raise HTTPException(422, "Quantity must be between 1 and 99")
        result["items"].append({"dish_id": d.id, "name": d.name, "quantity": qty,
                                "price": d.price, "allergens": d.allergens})
        result["total"] += d.price * qty
    if result["total"] > profile["budget"]:
        raise HTTPException(409, "Cart exceeds the saved budget")
    result["eta_minutes"] = max(d.prep_minutes for d in rows) + travel_minutes(profile, store)
    result["address"] = profile["address"]
    result["city"] = profile["city"]
    return result


def edit(conn, user, dish_id=None, quantity=0, increment=False):
    cart = user.cart.copy()
    if dish_id is None:
        cart.clear()
    elif quantity == 0:
        cart.pop(dish_id, None)
    else:
        cart[dish_id] = quantity + (cart.get(dish_id, 0) if increment else 0)
    updated = summary(conn, user, cart)
    change(conn, user, cart=cart)
    return updated


def menu(conn, user, restaurant_id):
    store = conn.execute(select(restaurants).where(
        restaurants.c.id == restaurant_id,
        restaurants.c.city == user.profile["city"])).first()
    if not store:
        raise HTTPException(404, "Restaurant unavailable in delivery city")
    if not store.is_open:
        return dict(restaurant_id=restaurant_id, name=store.name,
                    is_open=False, items=[])
    minutes = travel_minutes(user.profile, store)
    rows = conn.execute(select(dishes).where(
        dishes.c.restaurant_id == restaurant_id).order_by(dishes.c.id))
    items = [{**dish._mapping, "eta_minutes": minutes + dish.prep_minutes}
             for dish in rows if suitable(
                 dish, user.profile["diet"], user.profile["allergens"])
             and dish.price <= user.profile["budget"]]
    return dict(restaurant_id=restaurant_id, name=store.name,
                is_open=store.is_open, items=items)
