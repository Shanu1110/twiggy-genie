"""Public MCP output contracts. Keep internal identifiers and session data private."""
from typing import Literal

from pydantic import BaseModel

from .auth import Allergen


class Dish(BaseModel):
    id: str
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    allergens: list[Allergen]
    price: int
    spice_level: int
    prep_minutes: int
    rating: float
    eta_minutes: int


class Restaurant(BaseModel):
    id: str
    name: str
    cuisine: str
    rating: float
    min_price: int
    eta_minutes: int
    min_price_eta_minutes: int | None = None
    fastest_price: int | None = None
    matching_dishes: int
    matches: list[Dish] | None = None


class SearchResults(BaseModel):
    restaurants: list[Restaurant]


class Menu(BaseModel):
    restaurant_id: str
    name: str
    is_open: bool
    items: list[Dish]


class Item(BaseModel):
    dish_id: str
    name: str
    price: int
    quantity: int
    allergens: list[Allergen]


class Cart(BaseModel):
    restaurant_id: str | None
    items: list[Item]
    total: int
    eta_minutes: int
    address: str | None = None
    city: str | None = None


class Preview(Cart):
    confirmation_id: str
    expires_at: int
    requires_double_confirmation: bool
    confirmation_step: Literal[1, 2]


class Placement(Cart):
    status: Literal["PLACED", "CONFIRM_AGAIN"]
    order_id: str | None = None
    confirmation_id: str | None = None
    expires_at: int | None = None
    requires_double_confirmation: bool | None = None
    confirmation_step: int | None = None


class Order(Cart):
    order_id: str
    status: Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY",
                    "DELIVERED", "CANCELLED"]
    placed_at: int

class RecentOrder(BaseModel):
    order: Order | None
