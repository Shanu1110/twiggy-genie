"""Exercise the official SDK against ASGI, or set MCP_TEST_URL for real HTTP."""
import asyncio
import os
from contextlib import asynccontextmanager

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from backend.database import connect
from backend.main import create_app
from backend.seed import seed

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
async def client(url, transport, budget=500):
    async with httpx.AsyncClient(base_url=url, transport=transport, trust_env=False,
                                 timeout=15) as http:
        response = await http.post("/api/eval/token", json={
            "diet": "veg", "city": "Bengaluru", "allergens": ["peanut"], "budget": budget})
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
        assert "description" not in str(stores)
        menu = await invoke(a, "get_menu", restaurant_id="R001")
        assert menu["is_open"] and menu["items"][0]["id"] == "D0001"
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
