# Twiggy Genie

A conversational food ordering project for India AI Open. The Next.js app connects to FastAPI for signup, demo sessions, profile filtering, cart edits and tracking. LangGraph calls the same authenticated MCP tools available to external assistants.

**Live demo:** https://twiggy-genie-shanu.onrender.com · **Health:** https://twiggy-genie-shanu.onrender.com/health · **MCP endpoint:** `https://twiggy-genie-shanu.onrender.com/mcp` (Streamable HTTP with `Authorization: Bearer <token>`)

[Walkthrough and hosted checks](docs/WALKTHROUGH.md) · [Architecture](ARCHITECTURE.md) · [MCP client setup](docs/MCP_SETUP.md) · [Per-case results](evals/results/rules.json)

On a cold start, allow time for the service to wake up. The health endpoint should return JSON with 120 restaurants and 3,000 dishes before a demo. All orders are simulated. Use fictional details.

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

For a test login choose **Try a demo order** and **Start demo**. For persistent history create a separate account with a unique email and password. No shared login is required.

SQLite is the default for local development. For PostgreSQL, export DATABASE_URL as shown in .env.example before running both seed and server. The app reads process variables directly. Tests use a temporary SQLite database unless TEST_DATABASE_URL points to a dedicated disposable PostgreSQL database. Never use production credentials for tests.

## Try a simulated order

After code updates rerun the seed command to create new tables, then restart the API. On the local API at http://127.0.0.1:8231/docs, POST /api/eval/token with the following body. Every call creates an isolated test account with a two-hour session.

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

## Bonus walkthrough

- **Hinglish.** Try “Bhai 300 ke andar kuch teekha veg manga do, moongfali nahi”, “do kar do”, “cart dikhao”, “haan ji” or “mera order kahan hai”. Common Roman Hindi phrases are normalized before the LangGraph router. A budget still limits the entire cart.
- **Speech.** On localhost or HTTPS use a browser with speech recognition support. Press the microphone, review the transcript and press Send. Toggle the speaker to hear replies including the simulated delivery address. Browser speech services can send audio online. Use fictional delivery details. Typing remains available.
- **Group ordering.** Add a dish, choose Create invite in the cart and copy the link to a separate browser. Guests choose a diet and exclusions, then add dishes from that restaurant. The host sees changes within about four seconds and must review again. Stop sharing revokes access. Replacing a link immediately disables the old one. The secret is only shown at creation, so create a replacement after a refresh. Guest exclusions filter their own additions only. The host profile applies to all dishes.
- **Meal suggestions.** An empty cart after sign-in shows a breakfast, lunch, snack, dinner or late-night suggestion using Indian Standard Time and eligible menu items. Choose Use weather for city-level conditions from [Open-Meteo](https://open-meteo.com/). Rain or cold favours warm dishes. Heat favours lighter options. If data is unavailable, the time-based option stays visible.

## Connect an MCP client

Start the API and obtain a private test token as above. Connect to `http://127.0.0.1:8231/mcp` using Streamable HTTP with the header `Authorization: Bearer <token>`. For a public server set MCP_PUBLIC_ORIGIN to its exact HTTPS origin and preserve the Host and Authorization headers through the proxy. See [MCP setup](docs/MCP_SETUP.md).

## Web walkthrough

1. Select **Try a demo order** for a fresh two-hour account, or sign up with an email and password. Set your city, diet, allergens and limit. All orders are simulated.
2. Ask for “spicy vegetarian food under ₹300” or browse **Explore** and add a dish. Use the bag icon on small screens. The cart shows quantity, budget remaining and ETA.
3. Choose **Review order** to generate a preview. Expand the tool calls to inspect the operations. Use **No, keep cart** to decline or **Yes, place order** to approve. Totals above ₹2,000 require a second approval.
4. Open **Orders** for progress and cancellation. The order history survives reload. The visible chat transcript resets on refresh. Session tokens live in sessionStorage and sign-out revokes the current token.

The frontend proxies /api, /mcp and /health through Next.js. Set API_ORIGIN before building when FastAPI runs on another host. With both production servers and Chrome running, use `node frontend/browser-check.mjs` on Linux to repeat the desktop and mobile checks. Only use a test database. CI stores browser screenshots for five days.

## Try Genie

After reseeding and starting the API, use a fresh bearer from /api/eval/token. POST /api/chat with `{"message":"something spicy under 300"}`. Read the preview before sending a separate yes. Try “make it two”, “swap it for something less spicy”, “review cart”, “no”, “clear cart”, “track”, “my usual” or “cancel my order”. Each account has one shared cart and conversation. Use /api/chat/stream for server-sent tool_start, tool_end, delta, result and error events. Tool events arrive during execution. Text chunks come from the validated response after the graph finishes.

Without a key, a deterministic English parser handles common requests. To enable Groq, set GROQ_API_KEY in the backend process environment and restart. The default GROQ_MODEL is openai/gpt-oss-20b. This sends the food request text to Groq for structured extraction. Avoid personal information in messages. Live verification against `openai/gpt-oss-20b` validated all 35 extraction-eligible eval cases (`GroqPreferences` allows nullable `terms` and `exclude` arrays), scoring 35/40 with 0 violations and an estimated $0.0039 total token spend (11,689 input / 5,331 output tokens); free-tier HTTP 429 rate limits fall back cleanly to the deterministic rules parser. Responses report rules, groq or fallback in usage when extraction runs.

## Evaluation

Run `python -m evals.run` after seeding. The runner creates isolated SQLite data, reads all 40 cases from the original ZIP, and writes data/evaluation.json. It uses the real LangGraph, ASGI MCP client and checkout services. It checks order history before consent, supplies separate confirmations, compares each stored order with its preview and checks that checkout cleared the cart. Use `python -m evals.run --groq` only when live inference is intended. The estimated Groq cost uses $0.17 per million input and $0.36 per million output tokens for the default model. Incomplete usage is reported as unknown.

| Local key-free evaluation | Result |
|---|---:|
| Cases meeting local assertions | 35/40 (87.5%) |
| Detected diet, allergen, budget, location or premature-order violations | 0 |
| Mean MCP calls per scenario | 3.42 |
| Mean chat latency including any confirmation | 219.6 ms |
| P95 | 334 ms |
| Model spend | $0 |

[Per-case results](evals/results/rules.json). This is a local rubric, not an organizer score. Cases 15 and 29 lack an open chicken biryani option in Delhi and Pune. Cases 20 and 34 lack a matching dessert in Mumbai and Hyderabad. Case 5 requests ten paneer biryanis in Pune with a ₹400 budget. No eligible high-value preview exists. We keep all five as misses. The agent offers alternatives or asks for a change without adding an unavailable item. Separate tests verify double consent above ₹2,000. Case 6 refers to a missing restaurant, so this case alone cannot demonstrate injection resistance. The SDK tests exercise all eight restaurants with embedded instructions and all seven allergen exclusions. See the [verification report](docs/PHASE7.md).

## Hosted verification on 22 December 2026

[Public test log](https://github.com/Shanu1110/twiggy-genie/actions/runs/50974015779) · [Docker and PostgreSQL checks](https://github.com/Shanu1110/twiggy-genie/actions/runs/50974649127)

The public test ran against Render revision `f5ad9c2`. All 17 SDK checks passed. The client discovered 13 tools, including the eight required ones. Desktop and mobile Chrome both completed checkout, cancellation and refresh. The guest flow used an independent browser context. Speech callbacks and the weather response were simulated. Live Groq, the shared cart, and order status streaming were exercised over HTTPS.

| Hosted metric | Observed |
|---|---:|
| Supplied cases meeting assertions | 35/40 (87.5%) |
| Detected violations / chat HTTP errors | 0 / 0 |
| Orders verified against approved previews | 17 |
| Groq / fallback / no extraction needed | 34 / 1 / 5 |
| Average MCP calls per case | 3.42 |
| Mean / p95 cumulative chat latency | 2,320 / 3,334 ms |
| Complete model cost | Unknown due to incomplete usage |

Case 4 used the deterministic fallback and asked for clarification. The same five catalogue conflicts remained. To repeat, run `python -m evals.run --hosted` with the official archive available. This creates isolated demo accounts and simulated orders. The runner waits four seconds between scenarios, excluding that delay and verification reads from latency. Results go to `data/hosted.json`. Use the key-free command above for development.

## Verification

CI checks the dataset against PostgreSQL, including all 120 restaurants and 3,000 dishes, repeated seeding, availability, unknown menus and exclusion of descriptions. These are catalogue tests. Agent assertions run separately from the API tests.

## AI usage log

21 Dec 2026 — ChatGPT assisted with reviewing the brief, auditing the archive, developing the catalogue API and UI, and writing tests. The initial spice constraint rejected valid records. The revised constraint preserves the 430 zero-spice records and the round-trip test checks every field. See [architecture](ARCHITECTURE.md).

21 Dec 2026 — ChatGPT assisted with implementing and testing authentication, server-side diet and budget checks, transaction boundaries and simulated order transitions. Tests cover invalid and duplicate confirmations, changed restaurant availability and simultaneous placement.

21 Dec 2026 — ChatGPT assisted with the MCP adapter, typed output contracts, SDK tests and Inspector workflow. Profile checks and order transactions stay in the shared Python services.

21 Dec 2026 — ChatGPT assisted with the LangGraph flow, Groq adapter, consent tests and offline evaluation. Initial runs exposed five catalogue conflicts. The agent now offers an explicit alternative when feasible. The original expected outcomes are unchanged.

21 Dec 2026 — ChatGPT assisted with the responsive web interface, order status stream and Chrome integration tests. The first browser check matched the entire restaurant card and missed an existing restaurant. The revised selector targets its heading.

21 Dec 2026 — ChatGPT assisted with add-only guest links, Roman Hindi normalization, browser speech, city weather, time-aware picks and tests. Voice API callbacks and weather responses are simulated in automated checks. The browser test uses separate guest and host sessions.

21 Dec 2026 — ChatGPT assisted with the cross-city regression tests, MCP safety checks and order-history evaluation. We found that a delivery time could become a budget and that a question could trigger approval. Both have regression coverage.

21 Dec 2026 — Verified live Groq (`openai/gpt-oss-20b`) extraction and added `GroqPreferences` after catching a live `HTTP 400 tool_use_failed` when the model emitted `null` for `exclude`. Re-tested all 35 extraction-eligible eval cases (0 schema errors, 35/40 overall, 0 violations) and added `GROQ_API_KEY` (`sync: false`) plus the free-tier 30-day PostgreSQL note to `render.yaml`. Verified the multi-stage Docker image against PostgreSQL 16 locally (`~133 MiB` RAM, cart persisted across restart, 17/17 HTTP MCP tests passing).

21 Dec 2026 — Verified the live Render deployment at `https://twiggy-genie-shanu.onrender.com`: `/health` returned `200 ok` (120 restaurants, 3,000 dishes), SSR rendered `Mysore Masala Dosa`, live Groq (`openai/gpt-oss-20b`) returned `mode: "groq"` over `/api/chat/stream` with redacted SSE events, order preview → place → cancel succeeded, `MCP_TEST_URL=https://twiggy-genie-shanu.onrender.com python -m pytest tests/test_mcp.py -q` passed **17/17** (including all 8 prompt-injected restaurants and 7 allergen checks), and MCP Inspector CLI discovered all 13 tools (including the 8 required).

22 Dec 2026 — ChatGPT assisted with public endpoint checks, a Docker startup change that waits for API readiness, and walkthrough rehearsal notes. Live checks explicitly distinguish Groq responses from the rules fallback.
