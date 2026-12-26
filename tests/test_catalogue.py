import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.database import connect, dishes, restaurants
from backend.main import create_app
from backend.seed import seed, read_catalogue, ARCHIVE


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("catalogue") / "test.db"
    engine = connect(os.getenv("TEST_DATABASE_URL", f"sqlite:///{path}"))
    seed(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def client(db):
    with TestClient(create_app(db)) as api:
        yield api


def test_seed_repeatable(db):
    assert seed(db) == {"restaurants": 120, "dishes": 3000}


def test_exact_roundtrip(db):
    stores, items = read_catalogue(ARCHIVE)
    with db.connect() as conn:
        for table, source in ((restaurants, stores), (dishes, items)):
            actual = conn.execute(select(table).order_by(table.c.id)).mappings()
            assert list(actual) == sorted(source, key=lambda x: x["id"])
    assert any(d["spice_level"] == 0 for d in items)


def test_tampered_zip(db, tmp_path):
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"invalid")
    with pytest.raises(ValueError, match="original"):
        seed(db, bad)


def test_unseeded_health(tmp_path):
    with TestClient(create_app(connect(f"sqlite:///{tmp_path}/empty.db"))) as api:
        assert api.get("/health").status_code == 503


def test_health(client, monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "a" * 40)
    assert client.get("/health").headers["X-Twiggy-Revision"] == "a" * 40
    monkeypatch.setenv("RENDER_GIT_COMMIT", "bad revision")
    assert "X-Twiggy-Revision" not in client.get("/health").headers
    assert client.get("/health").json() == {"status": "ok", "restaurants": 120, "dishes": 3000}


def test_closed_and_untrusted(client):
    all_rows = client.get("/api/restaurants?open_only=false").json()
    assert len(all_rows) == 120
    assert all("description" not in r for r in all_rows)
    opened = client.get("/api/restaurants").json()
    assert len(opened) == 111 and all(r["is_open"] for r in opened)


def test_city_and_cuisine(client):
    rows = client.get("/api/restaurants?city=bengaluru&cuisine=south+indian").json()
    assert rows and all(r["city"] == "Bengaluru" and r["cuisine"] == "South Indian" for r in rows)


def test_menu(client):
    items = client.get("/api/restaurants/R001/menu").json()["items"]
    assert len(items) == 25 and items[0]["id"] == "D0001"
    assert all(item["restaurant_id"] == "R001" for item in items)
    assert client.get("/api/restaurants/R999/menu").status_code == 404
