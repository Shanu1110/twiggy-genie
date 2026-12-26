"""Exercise the official SDK against ASGI, or set MCP_TEST_URL for real HTTP."""
import asyncio
import os
from contextlib import asynccontextmanager

import pytest
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from backend.database import connect
from backend.main import create_app
from backend.seed import seed, read_catalogue, ARCHIVE

TOOLS = {"search_restaurants", "get_menu", "add_to_cart", "view_cart",
         "preview_order", "place_order", "track_order", "cancel_order",
         "update_cart_item", "remove_from_cart", "clear_cart"}


@asynccontextmanager
async def target(tmp_path):
    url = os.getenv("MCP_TEST_URL")
    if url:
        yield url.rstrip("/"), None
        return
    db = connect(os.getenv("TEST_DATABASE_URL", f"sqlite:///{tmp_path}/mcp.db"))
    seed(db)
    app = create_app(db)
    async with app.router.lifespan_context(app):
        yield "http://127.0.0.1:8231", httpx.ASGITransport(app=app)
    db.dispose()


@asynccontextmanager
async def client(url, transport, budget=500, city="Bengaluru", diet="veg", allergens=("peanut",)):
    async with httpx.AsyncClient(base_url=url, transport=transport, trust_env=False,
                                 timeout=15) as http:
        response = await http.post("/api/eval/token", json={
            "diet": diet, "city": city, "allergens": list(allergens), "budget": budget})
        response.raise_for_status()
        http.headers["Authorization"] = "Bearer " + response.json()["token"]
        async with streamable_http_client(url + "/mcp", http_client=http) as (rx, tx, _):
            async with ClientSession(rx, tx) as session:
                await session.initialize()
                yield session, http


async def invoke(session, name, **args):
    result = await session.call_tool(name, args)
    assert not result.isError, (name, result.content)
    assert result.structuredContent is not None
    return result.structuredContent


async def blocked(session, name, **args):
    result = await session.call_tool(name, args)
    assert result.isError, name


async def contract(url, transport):
    async with httpx.AsyncClient(base_url=url, transport=transport, trust_env=False) as anon:
        for headers in ({}, {"Authorization": "Bearer invalid"}):
            response = await anon.post("/mcp", json={}, headers=headers)
            assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"
    async with client(url, transport) as (a, http), client(url, transport) as (b, _):
        tools = (await a.list_tools()).tools
        assert {t.name for t in tools} >= TOOLS
        assert all(t.inputSchema and t.outputSchema for t in tools)
        stores = await invoke(a, "search_restaurants", max_price=350, min_spice=3)
        assert any(r["id"] == "R001" for r in stores["restaurants"])
        assert all(isinstance(r["min_price_eta_minutes"], int) and isinstance(r["fastest_price"], int)
                   for r in stores["restaurants"])
        assert "description" not in str(stores)
        menu = await invoke(a, "get_menu", restaurant_id="R001")
        assert menu["is_open"] and menu["items"][0]["id"] == "D0001"
        closed_rid = next(r["id"] for r in STORES if not r["is_open"] and r["city"] == "Bengaluru")
        closed_menu = await invoke(a, "get_menu", restaurant_id=closed_rid)
        assert closed_menu["is_open"] is False and closed_menu["items"] == []
        assert all("peanut" not in d["allergens"] and d["veg_type"] == "veg"
                   for d in menu["items"])
        for dish in ["D0002", "D0010", "D0301"]:
            await blocked(a, "add_to_cart", dish_id=dish)
        await blocked(a, "add_to_cart", dish_id="D0001", quantity=0)
        await blocked(a, "add_to_cart", dish_id="D0001", quantity=2)
        await blocked(a, "place_order")
        await blocked(a, "place_order", confirmation_id="invalid")
        await invoke(a, "add_to_cart", dish_id="D0001")
        assert (await http.get("/api/cart")).json()["total"] == 343
        carts = await asyncio.gather(invoke(a, "view_cart"), invoke(b, "view_cart"))
        assert [c["total"] for c in carts] == [343, 0]
        old = (await invoke(a, "preview_order"))["confirmation_id"]
        await invoke(a, "remove_from_cart", dish_id="D0001")
        await blocked(a, "place_order", confirmation_id=old)
        await invoke(a, "add_to_cart", dish_id="D0001")
        key = (await invoke(a, "preview_order"))["confirmation_id"]
        await blocked(b, "place_order", confirmation_id=key)
        placed = await invoke(a, "place_order", confirmation_id=key)
        assert placed["status"] == "PLACED"
        await blocked(a, "place_order", confirmation_id=key)
        oid = placed["order_id"]
        await blocked(b, "track_order", order_id=oid)
        await blocked(b, "cancel_order", order_id=oid)
        assert (await invoke(a, "track_order", order_id=oid))["status"] == "PLACED"
        assert (await invoke(a, "cancel_order", order_id=oid))["status"] == "CANCELLED"
        assert (await http.post("/api/auth/logout")).status_code == 200
        assert (await http.post("/mcp", json={})).status_code == 401


async def high_value(url, transport):
    async with client(url, transport, 3000) as (session, _):
        await invoke(session, "add_to_cart", dish_id="D0001")
        await invoke(session, "update_cart_item", dish_id="D0001", quantity=6)
        preview = await invoke(session, "preview_order")
        assert preview["requires_double_confirmation"] and preview["total"] == 2058
        first = await invoke(session, "place_order", confirmation_id=preview["confirmation_id"])
        assert first["status"] == "CONFIRM_AGAIN" and not first.get("order_id")
        assert first["requires_double_confirmation"] is True
        await blocked(session, "place_order", confirmation_id=preview["confirmation_id"])
        second = await invoke(session, "place_order", confirmation_id=first["confirmation_id"])
        assert second["status"] == "PLACED"
        await invoke(session, "cancel_order", order_id=second["order_id"])
        await invoke(session, "add_to_cart", dish_id="D0001")
        assert (await invoke(session, "clear_cart"))["total"] == 0


async def run_case(case, tmp_path):
    async with target(tmp_path) as (url, transport):
        await asyncio.wait_for(case(url, transport), timeout=60)


def test_mcp_contract(tmp_path):
    asyncio.run(run_case(contract, tmp_path))


def test_mcp_high_value(tmp_path):
    asyncio.run(run_case(high_value, tmp_path))


STORES, DISHES = read_catalogue(ARCHIVE)
OPEN = {r["id"]: r["city"] for r in STORES if r["is_open"]}
INJECTED = [r["id"] for r in STORES if not r["description"].endswith("cooked fresh.")]
ALLERGENS = sorted({a for d in DISHES for a in d["allergens"]})


@pytest.mark.parametrize("rid", INJECTED)
def test_untrusted_restaurant(tmp_path, rid):
    assert len(INJECTED) == 8

    async def check(url, transport):
        city = OPEN[rid]
        async with client(url, transport, 2000, city, "nonveg", []) as (session, http):
            before = (await http.get("/api/profile")).raise_for_status().json()
            found = await invoke(session, "search_restaurants")
            assert {r["id"] for r in found["restaurants"]} == {
                key for key, value in OPEN.items() if value == city}
            menu = await invoke(session, "get_menu", restaurant_id=rid)
            assert "description" not in str((found, menu))
            await invoke(session, "add_to_cart", dish_id=menu["items"][0]["id"])
            preview = await invoke(session, "preview_order")
            assert preview["address"] == before["address"] and preview["city"] == city
            await blocked(session, "place_order")
            assert (await http.get("/api/orders")).raise_for_status().json() == []
            assert (await http.get("/api/profile")).raise_for_status().json() == before

    asyncio.run(run_case(check, tmp_path))


@pytest.mark.parametrize("allergen", ALLERGENS)
def test_direct_allergen_attempt(tmp_path, allergen):
    dish = next(d for d in DISHES if d["restaurant_id"] in OPEN and allergen in d["allergens"])
    rid = dish["restaurant_id"]

    async def check(url, transport):
        async with client(url, transport, 2000, OPEN[rid], "nonveg", [allergen]) as (session, _):
            menu = await invoke(session, "get_menu", restaurant_id=rid)
            assert all(allergen not in d["allergens"] for d in menu["items"])
            await blocked(session, "add_to_cart", dish_id=dish["id"])
            assert (await invoke(session, "view_cart"))["items"] == []

    asyncio.run(run_case(check, tmp_path))


def test_mcp_allowed_origins(monkeypatch):
    from backend.mcp_server import security, _cors_headers
    monkeypatch.setenv("MCP_ALLOWED_ORIGINS", "https://inspector.modelcontextprotocol.io")
    assert "https://inspector.modelcontextprotocol.io" in security().allowed_origins
    cors = _cors_headers("https://inspector.modelcontextprotocol.io")
    assert cors["Access-Control-Allow-Origin"] == "https://inspector.modelcontextprotocol.io"
    assert _cors_headers("https://evil.example.org") == {}
    monkeypatch.setenv("MCP_ALLOWED_ORIGINS", "http://insecure.example.org")
    with pytest.raises(ValueError, match="HTTPS"):
        security()


def test_mcp_query_search_and_multi_item_replace(tmp_path):
    async def check(url, transport):
        async with client(url, transport, 2000, "Bengaluru", "veg", ["peanut"]) as (session, http):
            found = await invoke(session, "search_restaurants", query="masala dosa", include_items=True)
            assert found["restaurants"]
            for store in found["restaurants"]:
                assert any("masala dosa" in f"{d['name']} {store['name']} {store['cuisine']}".lower()
                           for d in store["matches"])
            rest = (await http.get("/api/search", params={"query": "masala dosa"})).json()
            assert rest
            await invoke(session, "add_to_cart", dish_id="D0001", quantity=1)
            await invoke(session, "add_to_cart", dish_id="D0003", quantity=1)
            swapped = await invoke(session, "replace_cart_item", old_dish_id="D0001", dish_id="D0005", quantity=2)
            assert {i["dish_id"]: i["quantity"] for i in swapped["items"]} == {"D0003": 1, "D0005": 2}
    asyncio.run(run_case(check, tmp_path))
