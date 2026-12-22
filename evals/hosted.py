"""Exercise one isolated guest session through the public origin without ordering."""
import argparse
import asyncio
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def check(origin, require_groq):
    url = urlsplit(origin)
    if (url.scheme != "https" and not (url.scheme == "http" and url.hostname == "127.0.0.1")
            or not url.hostname or url.username is not None or url.path or url.query or url.fragment):
        raise ValueError("Supply a bare HTTPS origin")
    async with httpx.AsyncClient(base_url=origin, timeout=100) as http:
        health = (await http.get("/health")).raise_for_status().json()
        assert health == {"restaurants": 120, "dishes": 3000, "status": "ok"}
        assert "Mysore Masala Dosa" in (await http.get(
            "/?city=Bengaluru&restaurant=R001")).raise_for_status().text
        assert (await http.post("/mcp", json={})).status_code == 401
        account = await http.post("/api/eval/token", json={
            "city": "Bengaluru", "diet": "veg", "budget": 500, "allergens": ["peanut"]})
        http.headers["Authorization"] = "Bearer " + account.raise_for_status().json()["token"]
        try:
            async with streamable_http_client(origin + "/mcp", http_client=http) as (rx, tx, _):
                async with ClientSession(rx, tx) as session:
                    await session.initialize()
                    names = {t.name for t in (await session.list_tools()).tools}
                    assert names >= {"search_restaurants", "get_menu", "add_to_cart", "view_cart",
                                     "preview_order", "place_order", "track_order", "cancel_order"}
                    chat = await http.post("/api/chat", json={"message": "spicy vegetarian food under 300"})
                    turn = chat.raise_for_status().json()
                    mode = turn.get("usage", {}).get("mode")
                    print("Language mode", mode, turn.get("usage", {}).get("model"), "tools", len(names))
                    assert mode in ({"groq"} if require_groq else {"groq", "rules"})
                    assert turn["kind"] == "preview"
                    cart = (await session.call_tool("view_cart", {})).structuredContent
                    assert 0 < cart["total"] < 300 and cart["items"] == turn["cart"]["items"]
                    assert (await http.get("/api/orders")).raise_for_status().json() == []
                    assert not (await session.call_tool("clear_cart", {})).isError
        finally:
            (await http.post("/api/auth/logout")).raise_for_status()
        assert (await http.get("/api/cart")).status_code == 401
        print("PASS web menu, auth, MCP discovery, chat preview, shared cart and logout")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("origin")
    parser.add_argument("--require-groq", action="store_true")
    args = parser.parse_args()
    asyncio.run(check(args.origin.rstrip("/"), args.require_groq))
