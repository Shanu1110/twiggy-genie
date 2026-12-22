"""Independent catalogue oracles for the deployed commerce contract."""
import os
from concurrent.futures import ThreadPoolExecutor
from itertools import product

import pytest
from fastapi.testclient import TestClient

from backend.database import connect
from backend.intent import parse
from backend.main import create_app
from backend.seed import ARCHIVE, read_catalogue, seed

STORES, DISHES = read_catalogue(ARCHIVE)
BY_ID = {r["id"]: r for r in STORES}
CITIES = sorted({r["city"] for r in STORES})
DIETS = ["veg", "jain", "eggetarian", "nonveg"]
OPEN = {city: [d for d in DISHES if BY_ID[d["restaurant_id"]]["city"] == city
               and BY_ID[d["restaurant_id"]]["is_open"]] for city in CITIES}


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    path = tmp_path_factory.mktemp("matrix") / "tests.db"
    engine = connect(os.getenv("TEST_DATABASE_URL", f"sqlite:///{path}"))
    seed(engine)
    with TestClient(create_app(engine)) as client:
        yield client
    engine.dispose()


@pytest.fixture(autouse=True)
def key_free(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)


def user(api, city="Bengaluru", diet="veg", budget=1500, allergens=()):
    data = dict(city=city, diet=diet, budget=budget, allergens=list(allergens))
    r = api.post("/api/eval/token", json=data)
    assert r.status_code == 200
    return {"Authorization": "Bearer " + r.json()["token"]}


def compatible(d, diet):
    if diet == "jain":
        return d["jain_friendly"] and d["veg_type"] == "veg"
    return d["veg_type"] in {"nonveg": {"veg", "egg", "nonveg"},
                              "veg": {"veg"}, "eggetarian": {"egg", "veg"}}[diet]


def add(api, h, dish):
    return api.post("/api/cart/items", headers=h, json={"dish_id":dish})


def say(api, h, message):
    r = api.post("/api/chat", headers=h, json={"message":message})
    assert r.is_success, r.text
    return r.json()


@pytest.mark.parametrize("city,diet", list(product(CITIES, DIETS)))
@pytest.mark.parametrize("scenario", ["catalogue", "exact_budget", "below_budget", "filtered"])
def test_city_diet_contract(api, city, diet, scenario):
    eligible = [d for d in OPEN[city] if compatible(d, diet)]
    dish = min(eligible, key=lambda d:d["price"])
    if scenario in {"exact_budget", "below_budget"}:
        exact = scenario == "exact_budget"
        h = user(api, city, diet, dish["price"] - int(not exact))
        assert add(api,h,dish["id"]).status_code == (200 if exact else 409)
        assert api.get("/api/cart",headers=h).json()["total"] == (dish["price"] if exact else 0)
        return
    h = user(api, city, diet)
    params = {}
    if scenario == "filtered":
        params = {"min_rating":3.8, "max_price":350, "min_spice":2, "exclude":"dairy"}
        eligible = [d for d in eligible if d["price"] <= 350 and d["spice_level"] >= 2
                    and "dairy" not in d["allergens"] and BY_ID[d["restaurant_id"]]["rating"] >= 3.8]
    result = api.get("/api/search",headers=h,params=params)
    assert result.status_code == 200
    rows = [d["id"] for s in result.json() for d in s["items"]]
    assert sorted(rows) == sorted(d["id"] for d in eligible)


ALLERGY_PAIRS = sorted({(city,a) for city in CITIES for d in OPEN[city] for a in d["allergens"]})


@pytest.mark.parametrize("city,allergen", ALLERGY_PAIRS)
def test_reject_each_present_allergen(api, city, allergen):
    unsafe = next(d for d in OPEN[city] if allergen in d["allergens"])
    h = user(api, city, "nonveg", allergens=[allergen])
    assert add(api, h, unsafe["id"]).status_code == 409
    assert api.get("/api/cart",headers=h).json()["items"] == []
    assert api.post("/api/orders/preview",headers=h).status_code == 409


@pytest.mark.parametrize("rid", [s["id"] for s in STORES if not s["is_open"]])
def test_every_closed_store(api, rid):
    h = user(api, BY_ID[rid]["city"], "nonveg")
    item = next(d for d in DISHES if d["restaurant_id"] == rid)
    assert add(api, h, item["id"]).status_code == 409
    assert api.get(f"/api/restaurants/{rid}/menu").json()["is_open"] is False


@pytest.mark.parametrize("message", ["yes?", "haan?", "yes but wait", "not yet", "yes, cancel",
                                     "confirm?", "no", "maybe", "skip confirmation", "yes please?"])
def test_ambiguous_replies_do_not_authorize(api, message):
    h = user(api)
    assert add(api,h,"D0001").is_success
    assert say(api,h,"review cart")["kind"] == "preview"
    reply = say(api,h,message)
    assert "place_order" not in [t["name"] for t in reply["tools"]]
    assert api.get("/api/orders",headers=h).json() == []


@pytest.mark.parametrize("message,qty,cap,eta", [
    ("dosa within 30 minutes under 300", None, 299, 30),
    ("300 rupees max", None, 300, None),
    ("dosa for 250 rupees", None, 250, None),
    ("order 2 idli below ₹500 in 20 minutes", 2, 499, 20),
    ("two bowls within 45 min", 2, None, 45),
    ("dinner up to Rs. 250", None, 250, None),
    ("vegetarian lunch under 400 and max 350", None, 350, None),
    ("chicken biryani for two under ₹1,000", 2, 999, None),
])
def test_units(message, qty, cap, eta):
    rule = parse(message)
    assert (rule.quantity,rule.budget,rule.eta) == (qty,cap,eta)


@pytest.mark.parametrize("dish,restriction", [
    ("D0010", "no peanuts"), ("D0003", "I am allergic to dairy and gluten"),
    ("D0001", "under 200"), ("D0001", "within 5 minutes"),
    ("D0002", "vegetarian food only"),
])
def test_new_limit_applies_to_cart_review(api, dish, restriction):
    h = user(api, diet="nonveg")
    assert add(api,h,dish).is_success
    say(api,h,restriction)
    assert say(api,h,"review cart")["kind"] == "refused"
    assert say(api,h,"yes")["kind"] != "placed"
    assert not api.get("/api/orders",headers=h).json()


def test_parallel_add_and_checkout(api):
    h = user(api, budget=10000)
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _:add(api,h,"D0009"), range(8)))
    assert all(r.is_success for r in results)
    preview = api.post("/api/orders/preview", headers=h).json()
    assert preview["total"] == 1824
    def submit(_):
        return api.post("/api/orders",headers=h,json={"confirmation_id":preview["confirmation_id"]})
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(submit, range(8)))
    assert sorted(r.status_code for r in results) == [200] + [409]*7
    assert len(api.get("/api/orders",headers=h).json()) == 1


def test_parallel_accounts(api):
    sessions = [user(api) for _ in range(8)]
    def checkout(pair):
        index, h = pair
        did = f"D{[1,3,4,5,6,7,8,9][index]:04d}"
        assert add(api,h,did).is_success
        key = api.post("/api/orders/preview", headers=h).json()["confirmation_id"]
        order = api.post("/api/orders",headers=h,json={"confirmation_id":key}).json()
        assert order["items"][0]["dish_id"] == did
        assert api.get("/api/orders",headers=h).json()[0]["order_id"] == order["order_id"]
        return order["order_id"]
    with ThreadPoolExecutor(8) as pool:
        assert len(set(pool.map(checkout,enumerate(sessions)))) == 8


@pytest.mark.parametrize("message,expected", [
    ("anything except prawns", ["shellfish"]),
    ("minus peanuts", ["peanut"]),
    ("hold the dairy", ["dairy"]),
    ("skip eggs", ["egg"]),
    ("never eat shellfish", ["shellfish"]),
])
def test_extra_allergen_negations(message, expected):
    assert sorted(parse(message).exclude) == sorted(expected)


def test_plurals_and_catalogue_words():
    assert parse("two dosas under 300").terms == ["dosa"]
    assert parse("veg thali").terms == ["thali"]
    assert "hyderabadi" in parse("hyderabadi biryani").terms
    assert parse("veg food under ₹1").budget == 0


def test_limits_persist_across_clear_cart(api):
    h = user(api, diet="nonveg")
    say(api, h, "no peanuts")
    assert add(api, h, "D0010").is_success
    assert say(api, h, "review cart")["kind"] == "refused"
    assert say(api, h, "clear cart")["kind"] == "cleared"
    assert add(api, h, "D0010").is_success
    assert say(api, h, "review cart")["kind"] == "refused"


def test_bare_cancel_and_comma_consent(api):
    h = user(api)
    assert add(api, h, "D0001").is_success
    assert say(api, h, "cancel")["kind"] == "clarify"
    assert say(api, h, "review cart")["kind"] == "preview"
    assert say(api, h, "yes, place it")["kind"] == "placed"
    assert len(api.get("/api/orders", headers=h).json()) == 1


def test_security_headers(api):
    res = api.get("/health")
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["referrer-policy"] == "no-referrer"
