import os
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.checkout import STAGES, status
from backend.database import connect, orders, previews, sessions
from backend.main import create_app
from backend.seed import seed

PROFILE = dict(city="Bengaluru", diet="veg", allergens=["peanut"], budget=500)


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("commerce") / "test.db"
    engine = connect(os.getenv("TEST_DATABASE_URL", f"sqlite:///{path}"))
    seed(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def api(db):
    with TestClient(create_app(db)) as client:
        yield client


def fresh(api, **overrides):
    res = api.post("/api/eval/token", json={**PROFILE, **overrides})
    assert res.status_code == 200 and list(res.json()) == ["token"]
    return {"Authorization": "Bearer " + res.json()["token"]}


def add(api, h, dish="D0001", quantity=1):
    return api.post("/api/cart/items", headers=h, json={"dish_id": dish, "quantity": quantity})


def preview(api, h):
    response = api.post("/api/orders/preview", headers=h)
    assert response.status_code == 200
    return response.json()["confirmation_id"]


def place(api, h, key):
    return api.post("/api/orders", headers=h, json={"confirmation_id": key})


def test_signup_login_logout(api):
    credentials = {"email": uuid4().hex + "@example.org", "password": uuid4().hex}
    body = dict(**credentials, profile=PROFILE)
    assert api.post("/api/auth/signup", json=body).status_code == 201
    assert api.post("/api/auth/signup", json=body).status_code == 409
    assert api.post("/api/auth/login", json={**credentials, "password": "incorrect!"}).status_code == 401
    h = {"Authorization": "Bearer " + api.post("/api/auth/login", json=credentials).json()["token"]}
    assert api.get("/api/profile", headers=h).json()["diet"] == "veg"
    assert api.post("/api/auth/logout", headers=h).status_code == 200
    assert api.get("/api/cart", headers=h).status_code == 401


def test_auth_required(api, db):
    from backend.auth import digest
    assert api.get("/api/cart").status_code == 401
    h = fresh(api)
    with db.begin() as conn:
        conn.execute(sessions.update().where(sessions.c.digest == digest(
            h["Authorization"].split()[1])).values(expires=0))
    assert add(api, h).status_code == 401


@pytest.mark.parametrize("dish, overrides", [
    ("D0002", {}), ("D0010", {}), ("D0001", {"diet": "jain"}),
    ("D0003", {"allergens": ["tree_nut"]}), ("D0001", {"budget": 342}),
    ("D0301", {"diet": "nonveg", "budget": 5000, "allergens": []}),
    ("D0026", {"diet": "nonveg", "budget": 5000, "allergens": []}),
    ("D0159", {"diet": "eggetarian", "allergens": ["egg"]}),
    ("D0002", {"diet": "eggetarian"}),
])
def test_blocked_add(api, dish, overrides):
    h = fresh(api, **overrides)
    assert add(api, h, dish).status_code == 409
    assert api.get("/api/cart", headers=h).json()["items"] == []


def test_allowed_diets(api):
    for diet, dish in [("eggetarian", "D0159"), ("jain", "D0005"), ("nonveg", "D0002")]:
        assert add(api, fresh(api, diet=diet, budget=1000), dish).status_code == 200


def test_search_and_eta(api):
    h = fresh(api, lat=13.04221, lng=77.61355)
    result = api.get("/api/search?max_price=343&min_rating=4&max_eta=15&min_spice=3"
                     "&cuisine=South+Indian&exclude=dairy", headers=h).json()
    for store in result:
        assert store["rating"] >= 4 and store["cuisine"] == "South Indian"
        assert "description" not in store
        for d in store["items"]:
            assert d["veg_type"] == "veg" and d["price"] <= 343 and d["spice_level"] >= 3
            assert not {"peanut", "dairy"}.intersection(d["allergens"])
            assert d["eta_minutes"] <= 15
    assert any(d["id"] == "D0001" and d["eta_minutes"] == 10 for s in result for d in s["items"])
    assert add(api, fresh(api)).json()["eta_minutes"] > 10


def test_cart_and_profile_edits(api):
    h = fresh(api, budget=1500)
    assert add(api, h, quantity=-1).status_code == 422
    assert add(api, h, quantity=True).status_code == 422
    assert add(api, h).json()["total"] == 343
    key = preview(api, h)
    assert add(api, h).json()["total"] == 686
    assert place(api, h, key).status_code == 409
    assert api.put("/api/cart/items/D0001", headers=h, json={"quantity": 3}).json()["total"] == 1029
    assert api.delete("/api/cart/items/D0001", headers=h).json()["total"] == 0
    add(api, h)
    key = preview(api, h)
    api.put("/api/profile", headers=h, json={**PROFILE, "diet": "jain"})
    assert place(api, h, key).status_code == 409
    assert api.get("/api/cart", headers=h).json()["total"] == 0


def test_order_isolation_and_cancel(api):
    a, b = fresh(api), fresh(api)
    assert a != b
    add(api, a)
    assert api.get("/api/cart", headers=b).json()["total"] == 0
    assert api.post("/api/orders", headers=a, json={}).status_code == 422
    assert place(api, a, "forged").status_code == 409
    key = preview(api, a)
    assert place(api, b, key).status_code == 409
    order = place(api, a, key).json()
    assert order["status"] == "PLACED"
    path = "/api/orders/" + order["order_id"]
    assert api.get(path, headers=b).status_code == 404
    assert api.post(path + "/cancel", headers=b).status_code == 404
    assert api.post(path + "/cancel", headers=a).json()["status"] == "CANCELLED"
    assert api.get(path, headers=a).json()["status"] == "CANCELLED"
    assert place(api, a, key).status_code == 409


def test_expired_preview(api, db):
    from backend.auth import digest
    h = fresh(api)
    add(api, h)
    key = preview(api, h)
    with db.begin() as conn:
        conn.execute(previews.update().where(previews.c.digest == digest(key)).values(expires=0))
    assert place(api, h, key).status_code == 409


def test_double_confirmation(api):
    h = fresh(api, budget=3000)
    add(api, h, quantity=6)
    key = preview(api, h)
    first = place(api, h, key).json()
    assert first["total"] == 2058 and first["status"] == "CONFIRM_AGAIN"
    assert "order_id" not in first
    assert place(api, h, key).status_code == 409
    assert place(api, h, first["confirmation_id"]).json()["status"] == "PLACED"


def test_concurrent_checkout(api, db):
    h = fresh(api)
    add(api, h)
    key = preview(api, h)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: place(api, h, key), range(2)))
    assert sorted(r.status_code for r in results) == [200, 409]
    order_id = next(r.json()["order_id"] for r in results if r.status_code == 200)
    with db.begin() as conn:
        uid = conn.scalar(select(orders.c.user_id).where(orders.c.id == order_id))
        assert len(conn.execute(select(orders).where(orders.c.user_id == uid)).all()) == 1
        conn.execute(orders.update().where(orders.c.id == order_id).values(placed_at=1))
    path = "/api/orders/" + order_id
    assert api.get(path, headers=h).json()["status"] == "DELIVERED"
    assert api.post(path + "/cancel", headers=h).status_code == 409


def test_simulation():
    row = SimpleNamespace(placed_at=100, cancelled=False)
    assert [status(row, 100 + i*30) for i in range(5)] == list(STAGES)


def test_closed_after_preview(api, db):
    from backend.database import restaurants
    h = fresh(api)
    add(api, h)
    key = preview(api, h)
    store = restaurants.update().where(restaurants.c.id == "R001")
    try:
        with db.begin() as conn:
            conn.execute(store.values(is_open=False))
        assert place(api, h, key).status_code == 409
    finally:
        with db.begin() as conn:
            conn.execute(store.values(is_open=True))


def test_replaced_preview_and_cart_budget(api):
    h = fresh(api)
    add(api, h)
    assert add(api, h).status_code == 409
    assert api.get("/api/cart", headers=h).json()["total"] == 343
    first, second = preview(api, h), preview(api, h)
    assert place(api, h, first).status_code == 409
    assert place(api, h, second).status_code == 200


def test_private_history_and_terminal_events(api):
    first, other = fresh(api), fresh(api)
    add(api, first)
    oid = place(api, first, preview(api, first)).json()["order_id"]
    path = "/api/orders/" + oid
    assert api.get("/api/orders", headers=other).json() == []
    assert api.get(path + "/events", headers=other).status_code == 404
    assert api.get(path + "/events").status_code == 401
    assert api.post(path + "/cancel", headers=first).is_success
    history = api.get("/api/orders", headers=first).json()
    assert len(history) == 1 and history[0]["order_id"] == oid
    result = api.get(path + "/events", headers=first)
    assert result.headers["content-type"].startswith("text/event-stream")
    assert '"status": "CANCELLED"' in result.text


def test_rate_limit_and_cleanup(api, db, monkeypatch):
    from backend import auth
    from backend.database import schema_migrations, users
    # Verify versioned migrations recorded both versions
    with db.connect() as conn:
        versions = set(conn.scalars(select(schema_migrations.c.version)).all())
    assert {1, 2}.issubset(versions)

    # Test rate limit triggers 429 with Retry-After
    monkeypatch.setenv("EVAL_RATE_LIMIT", "2")
    auth._hits.clear()
    try:
        headers = {"X-Forwarded-For": "203.0.113.99"}
        assert api.post("/api/eval/token", json=PROFILE, headers=headers).status_code == 200
        assert api.post("/api/eval/token", json=PROFILE, headers=headers).status_code == 200
        blocked = api.post("/api/eval/token", json=PROFILE, headers=headers)
        assert blocked.status_code == 429 and "retry-after" in blocked.headers
    finally:
        auth._hits.clear()

    # Test cleanup removes expired sessions and unused anonymous accounts, keeps ordered accounts
    unused = fresh(api)
    ordered = fresh(api)
    add(api, ordered)
    place(api, ordered, preview(api, ordered))
    with db.begin() as conn:
        for tok in (unused["Authorization"].split()[1], ordered["Authorization"].split()[1]):
            conn.execute(sessions.update().where(sessions.c.digest == auth.digest(tok)).values(expires=0))
        stats = auth.cleanup_expired(conn)
    assert stats["sessions"] >= 2 and stats["anonymous_users"] >= 1
    with db.connect() as conn:
        remaining_orders = conn.scalars(select(orders.c.id)).all()
    assert len(remaining_orders) >= 1


def test_bangalore_city_alias(api):
    res = api.post("/api/eval/token", json={**PROFILE, "city": "Bangalore"})
    assert res.status_code == 200
    h = {"Authorization": "Bearer " + res.json()["token"]}
    assert api.get("/api/profile", headers=h).json()["city"] == "Bengaluru"


def test_same_second_order_sequence(api):
    h = fresh(api, budget=5000)
    add(api, h, "D0001")
    first = place(api, h, preview(api, h)).json()["order_id"]
    add(api, h, "D0003")
    second = place(api, h, preview(api, h)).json()["order_id"]
    ids = [o["order_id"] for o in api.get("/api/orders", headers=h).json()]
    assert ids[:2] == [second, first]
