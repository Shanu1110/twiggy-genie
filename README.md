# Twiggy Genie

A conversational food ordering project for India AI Open. The Next.js explorer browses the six-city catalogue. FastAPI provides authenticated commerce and simulated checkout via /docs. The explorer is read-only until the chat and cart UI milestone. The Streamable HTTP MCP endpoint shares the commerce services. The agent, public deployment and intent evaluations are pending.

## Run the catalogue

Use Python 3.13 and Node 22. From the repository root, in a new virtual environment:

```sh
python -m pip install -r requirements.txt
python -m backend.seed --download
python -m pytest -q
python -m uvicorn backend.main:app --port 8231
```

In a second terminal:

```sh
cd frontend
npm install
npm run dev
```

Open http://localhost:3000 and select a city and restaurant. API documentation is at http://127.0.0.1:8231/docs and readiness at /health. Set API_ORIGIN on the Next.js server if using a different API host.

The importer checks the SHA-256 of the official archive. For offline use, put the original ZIP at data/twiggy.zip. Leave the dataset outside Git. The seed operation restores the official menu and restaurant rows by ID, so run it against a dedicated development database. The evaluation prompts stay outside the application.

## Database

SQLite is the default for local development. For PostgreSQL, export DATABASE_URL as shown in .env.example before running both seed and server. The app reads process variables directly. Tests use a temporary SQLite database unless TEST_DATABASE_URL points to a dedicated disposable PostgreSQL database. Never use production credentials for tests.

## Try a simulated order

After code updates rerun the seed command to create new tables, then restart the API. In /docs, POST /api/eval/token with the following body. Every call creates an isolated test account with a two-hour session.

```json
{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}
```

Copy the token into Authorize in Swagger UI. Keep it private.

1. GET /api/search?max_price=350&min_spice=3 for safe options. Use /api/search for profile-based filtering. The original public catalogue shows raw menu choices.
2. POST /api/cart/items with `{"dish_id":"D0001","quantity":1}`. GET /api/cart should show ₹343. PUT /api/cart/items/D0001 sets an absolute quantity. DELETE that path removes it.
3. POST /api/orders/preview. Check the address, items and total with the user.
4. Only after an explicit yes, POST /api/orders with `{"confirmation_id":"<from preview>"}`. For totals over ₹2,000 stop at CONFIRM_AGAIN and request a second yes before sending the new ID.
5. GET /api/orders/{order_id} to track. POST /api/orders/{order_id}/cancel within the first minute to cancel.

For regular accounts POST /api/auth/signup with email, password (10–128 characters) and a nested profile matching the example. Login takes email and password at /api/auth/login. POST /api/auth/logout revokes the current token. GET or PUT /api/profile reads or replaces the complete profile. A change clears the active cart and preview. Supply lat and lng together for precise routing distances. Address text alone uses the approximate city centre.

## Connect an MCP client

Start the API and obtain a private test token as above. Connect to `http://127.0.0.1:8231/mcp` using Streamable HTTP with the header `Authorization: Bearer <token>`. For a public server set MCP_PUBLIC_ORIGIN to its exact HTTPS origin and preserve the Host and Authorization headers through the proxy. See [MCP setup](docs/MCP_SETUP.md).

## Verification

CI checks the dataset against PostgreSQL, including all 120 restaurants and 3,000 dishes, repeated seeding, availability, unknown menus and exclusion of descriptions. These are catalogue tests. Agent evaluation scores will be reported separately once the agent exists.

## AI usage log

21 Dec 2026 — ChatGPT assisted with reviewing the brief, auditing the archive, developing the catalogue API and UI, and writing tests. The initial spice constraint rejected valid records. The revised constraint preserves the 430 zero-spice records and the round-trip test checks every field. See [architecture](ARCHITECTURE.md).

21 Dec 2026 — ChatGPT assisted with implementing and testing authentication, server-side diet and budget checks, transaction boundaries and simulated order transitions. Tests cover invalid and duplicate confirmations, changed restaurant availability and simultaneous placement.

21 Dec 2026 — ChatGPT assisted with the MCP adapter, typed output contracts, SDK tests and Inspector workflow. Profile checks and order transactions stay in the shared Python services.
