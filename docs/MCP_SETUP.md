# Twiggy MCP

Choose Streamable HTTP in MCP Inspector. Use `https://twiggy-genie-shanu.onrender.com/mcp` for the hosted demo or `http://127.0.0.1:8231/mcp` after starting FastAPI locally. Request a token from the same host and add the header `Authorization: Bearer <token>`. The Python client test is also an executable example.

For example, from the repository root in Bash with jq and Node 22.19+ installed:

```bash
set -e
base=https://twiggy-genie-shanu.onrender.com
npm ci --prefix .github/inspector --ignore-scripts --no-audit --no-fund
token=$(curl -fsS "$base/api/eval/token" -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}' | jq -er .token)
.github/inspector/node_modules/.bin/inspector --cli "$base/mcp" --transport http \
  --method tools/list --header "Authorization: Bearer $token"
unset token
```

Use a disposable account. Keep the token out of version control, screenshots and shared logs.

| Tool | Inputs and behaviour |
|---|---|
| search_restaurants | Optional cuisine, diet, max_price, min_rating, max_eta, min_spice, exclude (allergen array), and `query` (case-insensitive substring match across dish name, restaurant name, and cuisine). Uses the current city and profile. Returns both independent minimums (`min_price`, `eta_minutes`) and paired fields (`min_price_eta_minutes`, `fastest_price`). |
| get_menu | restaurant_id such as R001. Returns profile-compatible items with independent price, spice and ETA fields. Returns `items: []` when `is_open` is `false`. |
| add_to_cart | dish_id such as D0001, optional quantity (default 1). Adds to any existing quantity. |
| view_cart | No arguments. Check items, ETA and INR total. |
| update_cart_item | dish_id and absolute quantity, from 1 to 99. |
| remove_from_cart | dish_id |
| clear_cart | No arguments. |
| preview_order | No arguments. Show the returned summary and wait for consent. |
| place_order | confirmation_id from the latest preview. CONFIRM_AGAIN needs another user approval and the new ID. Only PLACED indicates success. Exposes `requires_double_confirmation`. |
| recent_order | No arguments. Returns the caller's latest non-cancelled order (deterministic ordering) for tracking or repeat requests. |
| replace_cart_item | `old_dish_id`, `dish_id`, `quantity`. Atomically swaps an item in the cart (preserving other items on multi-item same-store carts) and keeps the cart unchanged if the replacement is invalid. |
| track_order | order_id from placement |
| cancel_order | order_id while PLACED or ACCEPTED |

The server validates confirmation IDs. An external assistant must collect genuine consent before calling place_order. Only one preview is active per account, even across clients. The transport is stateless. Reuse the same bearer for one user across requests. For browser-hosted MCP Inspectors on another origin, set `MCP_ALLOWED_ORIGINS` to a comma-separated list of exact HTTPS origins (enables both origin checks and exact-origin CORS preflight/response headers on `/mcp`).

Run `python -m pytest tests/test_mcp.py -q` for in-process SDK checks. Set MCP_TEST_URL to the test server origin without /mcp for network checks. This creates fresh evaluation accounts, simulated orders and cancellations. The data must be the original test catalogue.
