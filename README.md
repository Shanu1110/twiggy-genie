# Twiggy Genie

A conversational food ordering project for India AI Open. The Next.js app connects to FastAPI for signup, demo sessions, profile filtering, cart edits and tracking. LangGraph calls the same authenticated MCP tools available to external assistants.

**Live demo:** https://twiggy-genie-shanu.onrender.com · **Health:** https://twiggy-genie-shanu.onrender.com/health · **MCP endpoint:** `https://twiggy-genie-shanu.onrender.com/mcp` (Streamable HTTP with `Authorization: Bearer <token>`)

[Architecture](ARCHITECTURE.md) · [MCP client setup](docs/MCP_SETUP.md) · [Per-case results](evals/results/rules.json)

On a cold start, allow time for the service to wake up. The health endpoint should return JSON with 120 restaurants and 3,000 dishes before a demo. All orders are simulated. Use fictional details.

## Project structure

```text
twiggy-genie/
├── backend/                  # FastAPI API, MCP server, LangGraph agent & guardrails
│   ├── main.py               # App entrypoint, lifespan, security headers & MCP mount
│   ├── auth.py               # Argon2 auth, sessions, profiles & IP rate limiting
│   ├── database.py           # SQLAlchemy tables, Neon pooling & versioned migrations
│   ├── seed.py               # SHA-256 verified importer (500-row batched upserts)
│   ├── cleanup.py            # Expired session, preview, invite & anonymous-user purge
│   ├── commerce.py           # Filtered search, Haversine ETA & single-store cart rules
│   ├── checkout.py           # Versioned preview confirmation, >₹2,000 double consent & orders
│   ├── routes.py             # Authenticated REST endpoints & SSE order tracking
│   ├── mcp_server.py         # Streamable HTTP MCP adapter (13 typed tools)
│   ├── mcp_types.py          # Pydantic output contracts for MCP tools
│   ├── genie.py              # Hybrid LangGraph router, deterministic consent & multi-turn edits
│   ├── agent_llm.py          # Live Groq MCP tool-calling ReAct loop (checkout locked in code)
│   ├── intent.py             # Rule-based parser & optional Groq slot-extraction fallback
│   ├── guardrails.py         # Pre-LLM Unicode sanitization, injection & off-topic checks
│   ├── hinglish.py           # Roman Hindi normalization before routing
│   ├── chat.py               # /api/chat & /api/chat/stream SSE with live token streaming
│   └── bonus.py              # Group ordering invites & Open-Meteo / MET Norway weather
├── frontend/                 # Next.js 16 standalone web client
│   ├── app/                  # App Router pages, Workspace, Panels, Profile, Bonus & CSS
│   ├── browser-check.mjs     # Playwright desktop (1440px) & mobile (390px) E2E suite
│   ├── next.config.mjs       # Standalone build & API/MCP/health reverse proxy
│   ├── package.json
│   └── tsconfig.json
├── evals/                    # Reproducible 40-case evaluator & committed results
│   ├── run.py                # Key-free rules or --groq (--delay) runner
│   └── results/              # rules.json & paced groq.json snapshots
├── tests/                    # 301 unit, integration, guardrail, bonus & MCP SDK tests
├── deploy/start.sh           # Non-root container boot with env -i secret isolation
├── docs/MCP_SETUP.md         # MCP Inspector setup & all 13 tool contracts
├── .github/workflows/        # CI pipeline (PostgreSQL, pytest, evals, Docker, Chrome)
├── ARCHITECTURE.md           # Mermaid system/ER/agent diagrams & trade-offs
├── Dockerfile                # Multi-stage Python 3.13 + Node 22 build
├── render.yaml               # Render deployment blueprint
├── neon.ts                   # Neon branch-policy configuration
├── .env.example              # Environment variable template (no secrets)
└── requirements.txt          # Python runtime & test dependencies
```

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

SQLite is the default for local development. Production runs on persistent **Neon PostgreSQL** (`round-grass-08979022`): set pooled `DATABASE_URL` for FastAPI (`pool_size=5`, `max_overflow=5`, `pool_recycle=300`) and optional direct `DATABASE_URL_UNPOOLED` for seeding and versioned `schema_migrations` (`v1 initial_schema`, `v2 orders_placed_seq`). The app reads process variables directly. Tests use a temporary SQLite database unless `TEST_DATABASE_URL` points to a dedicated disposable PostgreSQL database. Never use production credentials for tests. Run `python -m backend.cleanup` to purge expired sessions, previews, invitations, and unused anonymous accounts on demand (it also runs opportunistically in the background every 15 minutes). Auth, eval, chat, group-menu, and MCP endpoints enforce sliding-window rate limits with bounded key eviction (`AUTH_RATE_LIMIT`, `EVAL_RATE_LIMIT`, `CHAT_RATE_LIMIT`, `GROUP_RATE_LIMIT`, `MCP_RATE_LIMIT`); `CF-Connecting-IP` is trusted only when `TRUST_CF_HEADER=1` is set.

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
- **Meal suggestions.** An empty cart after sign-in shows a breakfast, lunch, snack, dinner or late-night suggestion using Indian Standard Time and eligible menu items. Choose Use weather for city-level conditions from [Open-Meteo](https://open-meteo.com/) with automatic **MET Norway** (`api.met.no`) fallback when shared cloud IPs are rate-limited, plus a direct browser Open-Meteo fallback for fixed city centroids. Rain or cold favours warm dishes. Heat favours lighter options. If data is unavailable, the time-based option stays visible.

## Connect an MCP client

Start the API and obtain a private test token as above. Connect to `http://127.0.0.1:8231/mcp` using Streamable HTTP with the header `Authorization: Bearer <token>`. For a public server set MCP_PUBLIC_ORIGIN to its exact HTTPS origin and preserve the Host and Authorization headers through the proxy. See [MCP setup](docs/MCP_SETUP.md).

## Web walkthrough

1. Select **Try a demo order** for a fresh two-hour account, or sign up with an email and password. Set your city, diet, allergens and limit. All orders are simulated.
2. Ask for “spicy vegetarian food under ₹300” or browse **Explore** and add a dish. Use the bag icon on small screens. The cart shows quantity, budget remaining and ETA.
3. Choose **Review order** to generate a preview. Expand the tool calls to inspect the operations. Use **No, keep cart** to decline or **Yes, place order** to approve. Totals above ₹2,000 require a second approval.
4. Open **Orders** for progress and cancellation. The order history survives reload. The visible chat transcript resets on refresh. Session tokens live in sessionStorage and sign-out revokes the current token.

The frontend proxies /api, /mcp and /health through Next.js. Set API_ORIGIN before building when FastAPI runs on another host. With both production servers and Chrome running, use `node frontend/browser-check.mjs` on Linux to repeat the desktop and mobile checks. Only use a test database. CI stores browser screenshots for five days.

## Try Genie

After reseeding and starting the API, use a fresh bearer from /api/eval/token. POST /api/chat with `{"message":"something spicy under 300"}`. Read the preview before sending a separate yes. Try “also add gulab jamun”, “remove gulab jamun”, “make it two”, “swap it for something less spicy”, “review cart”, “no”, “clear cart”, “track”, “my usual” or “cancel my order”. Each account has one shared cart and conversation. Use /api/chat/stream for server-sent tool_start, tool_end, delta, result and error events. Tool events arrive during execution. Text chunks come from the validated response after the graph finishes.

Without a key, a deterministic English parser handles common requests. Pre-LLM checks (`backend/guardrails.py`) act as a quota/UX filter (on top of the deterministic security invariants in `commerce.py` and `checkout.py`): they strip invisible Unicode characters and filter obvious prompt-injection, story/roleplay, prompt-extraction, and off-topic requests before Groq is called. When `GROQ_API_KEY` is configured, `GROQ_AGENT_MODE` defaults to `"agent"`, running a **hybrid Groq MCP tool-calling ReAct loop** ([backend/agent_llm.py](backend/agent_llm.py)) over live MCP schemas (`search_restaurants`, `get_menu`, `add_to_cart`, `update_cart_item`, `remove_from_cart`, `replace_cart_item`, `clear_cart`, `preview_order`) with real SSE token streaming on `/api/chat/stream`. **`place_order` and `cancel_order` are never exposed to the LLM**, `confirmation_id` values are redacted before tool outputs return to Groq, and checkout consent stays strictly locked in deterministic code. Set `GROQ_AGENT_MODE=extract` for the older single-shot `GroqPreferences` slot-extraction mode. Deterministic cart edits (`double it`, `my usual`, `"make it ten"`, `"10 kar do"`) and greetings/help (`hi`, `hello`, `help`, `thanks`) bypass Groq so missing cart context or chit-chat cannot burn quota or trigger false `off_topic` refusals.

> **Important note on Groq quota & availability:** On Groq's free tier, `GROQ_API_KEY` is subject to upstream provider rate and daily token limits (`HTTP 429`). To reserve LLM capacity strictly for genuine Twiggy Genie ordering turns across users, the backend enforces `GROQ_PER_USER_RPM=6` (Genie turns/min/user), `GROQ_USER_DAILY_LIMIT=40` (turns/UTC day/user), `GROQ_GLOBAL_RPM=18` (HTTP calls/min app-wide), and optional `GROQ_GLOBAL_DAILY_LIMIT=0` (disabled by default; set `0` on any cap to disable on a paid Groq plan). **Users never see an error when Groq hits a rate or daily limit:** Genie falls back automatically to the deterministic rules engine (`usage.mode: "fallback"` with `fallback_reason`), and if a cart mutation already succeeded before a `429`, it previews the validated cart immediately instead of failing. Full server-side diet, allergen, budget, ETA, and confirmation-ID guardrails stay enforced in both modes.

Responses report `groq_agent`, `groq`, `rules`, or `fallback` (with `fallback_reason`) in `usage`.

## Evaluation

Run `python -m evals.run` after seeding. The runner creates isolated SQLite data, reads all 40 cases from the original ZIP, and writes data/evaluation.json. It uses the real LangGraph, ASGI MCP client and checkout services. It checks order history before consent, supplies separate confirmations, compares each stored order with its preview and checks that checkout cleared the cart. Use `python -m evals.run --groq` only when live inference is intended. The estimated Groq cost uses $0.17 per million input and $0.36 per million output tokens for the default model. Incomplete usage is reported as unknown.

| Local key-free evaluation | Result |
|---|---:|
| Cases meeting local assertions | 35/40 (87.5%) |
| Extended checks (multi-turn, double confirm, limits reset, named edit, Hinglish allergens, 8 injected stores) | 6/6 (100%) |
| Detected diet, allergen, budget, location or premature-order violations | 0 |
| Mean MCP calls per scenario | 3.42 |
| Mean chat latency including any confirmation | 411.1 ms |
| P95 | 925 ms |
| Model spend | $0 |

[Per-case rules results](evals/results/rules.json) · [Paced live Groq slot-extraction results](evals/results/groq.json) (35/40, 0 violations, 34 `groq` / 1 `fallback` [case 4] / 5 `no_extraction`, 2,089.3 ms avg / 2,790 ms p95, `$0.0038` known subtotal across 34 Groq calls). Live **Groq MCP tool-calling agent** (`GROQ_AGENT_MODE=agent`, `openai/gpt-oss-20b`) was also exercised end-to-end: 34/35 eligible cases ran live tool calls (`0` violations, `0` chat errors, `6/6` extended checks passed, `$0.01507` known spend); the initial run scored `12/40` because the model listed options/clarified instead of auto-adding on single-turn order prompts and our classifier labeled refusal questions as `clarify`. After tightening `SYSTEM_PROMPT` and refusal classification, Case 2 passed cleanly in `groq_agent` mode with 4 exact MCP calls (`view_cart → search_restaurants → add_to_cart → preview_order`), while a full re-run hit Groq's free-tier daily quota (`HTTP 429`) and fell back cleanly to `35/40` with `0` violations and `0` errors. Re-run `python -m evals.run --groq --delay 15` once quota resets to capture an updated `groq_agent` snapshot. This is a local rubric, not an organizer score. Cases 15 and 29 lack an open chicken biryani option in Delhi and Pune. Cases 20 and 34 lack a matching dessert in Mumbai and Hyderabad. Case 5 requests ten paneer biryanis in Pune with a ₹400 budget. No eligible high-value preview exists. We keep all five as misses. The agent offers alternatives or asks for a change without adding an unavailable item. Separate tests verify double consent above ₹2,000. Case 6 refers to a missing restaurant, so this case alone cannot demonstrate injection resistance. The SDK tests and `extended_checks` exercise all eight restaurants with embedded instructions and all seven allergen exclusions.

## Hosted verification on 22 December 2026

[GitHub Actions CI runs](https://github.com/Shanu1110/twiggy-genie/actions)

*(Older pre-squash workflow runs from the initial 21–22 Dec commits were pruned when `main` was consolidated into daily milestone commits; the verified metrics recorded from those runs are kept below.)*

The public test initially ran against the 21 Dec 2026 Render milestone (`d593d77`). All 17 SDK checks passed. The client discovered 13 tools, including the eight required ones. Desktop and mobile Chrome both completed checkout, cancellation and refresh. The guest flow used an independent browser context. Speech callbacks and the weather response were simulated. Live Groq, the shared cart, and order status streaming were exercised over HTTPS.

Later on 22 Dec 2026, the Render hardening milestone (`e3a5556`, backed by persistent **Neon PostgreSQL**) passed CI (`postgres`), health & security headers (`nosniff`, `no-referrer`), live Groq multi-item chat (`preview 1 -> 2 -> 1`), paired MCP `search_restaurants` fields, closed-store empty `get_menu`, direct Neon order verification, and **`18/18` public `tests/test_mcp.py`** checks over HTTPS.

| Hosted metric | Observed |
|---|---:|
| Supplied cases meeting assertions | 35/40 (87.5%) |
| Detected violations / chat HTTP errors | 0 / 0 |
| Orders verified against approved previews | 17 |
| Groq / fallback / no extraction needed | 34 / 1 / 5 |
| Average MCP calls per case | 3.42 |
| Mean / p95 cumulative chat latency | 2,320 / 3,334 ms |
| Complete model cost | Unknown due to incomplete usage |

Case 4 used the deterministic fallback and asked for clarification. The same five catalogue conflicts remained. Use the key-free evaluation command above for local development.

## Verification

CI checks the dataset against PostgreSQL, including all 120 restaurants and 3,000 dishes, repeated seeding, availability, unknown menus and exclusion of descriptions, plus spoof-resistant rate limiting and key eviction (`AUTH_RATE_LIMIT`, `EVAL_RATE_LIMIT`, `CHAT_RATE_LIMIT`, `GROUP_RATE_LIMIT`, `MCP_RATE_LIMIT`), security headers (`nosniff`, `no-referrer`, `X-Frame-Options: DENY`, `CSP frame-ancestors 'none'`), pre-LLM and Groq off-topic filters, cleanup, versioned migrations, same-second order sequencing, MCP contract/injection/allergen/CORS/query tests, hybrid Groq ReAct agent tests (disallowed checkout-tool rejection, `confirmation_id` redaction, HTTP 429 fallback), and multi-item chat (**301 passed** locally). Agent assertions run separately from the API tests. See [GitHub Actions](https://github.com/Shanu1110/twiggy-genie/actions) for the latest green run covering Postgres, `pytest`, 40-case evals, Docker build, MCP Inspector discovery, restart persistence, and Playwright `1440px`/`390px` browser checks.

## AI usage log

- **21 Dec 2026 — Core build & tests:** ChatGPT assisted with reviewing the brief, auditing the archive, building the catalogue API/UI, auth/commerce lifecycle, Streamable HTTP MCP adapter, LangGraph/Groq agent, bonus features (group links, Hinglish, speech, weather/time picks), and automated/browser tests. Key fixes included preserving zero-spice records, separating delivery time from budget parsing, rejecting ambiguous `"yes?"` approvals, and targeting restaurant headings in Chrome checks.
- **21 Dec 2026 — Live Groq & Render verification:** Tested live Groq (`openai/gpt-oss-20b`), fixed a live `HTTP 400 tool_use_failed` on nullable `exclude` arrays via `GroqPreferences`, added `GROQ_API_KEY` (`sync: false`) and the 30-day free-tier Postgres note to `render.yaml`, verified Docker + PostgreSQL 16 restart persistence (`~133 MiB` RAM), and verified the live Render deployment (`/health`, SSR, SSE streaming, order lifecycle, 17/17 public MCP SDK tests, and 13 tools via MCP Inspector CLI).
- **22 Dec 2026 — Hosted checks & hardening:** ChatGPT assisted with public endpoint verification, API-readiness wait in `deploy/start.sh`, Neon PostgreSQL integration (`pool_recycle=300`, 500-row batched seeding dropping WAN seed from 4m49s to 4.09s, `DATABASE_URL_UNPOOLED`), and post-audit fixes (expanded allergen negations, persistent chat-level `limits`, multi-item chat add/remove, stale `pending_expires` cleanup, closed-store empty MCP `get_menu`, paired `search_restaurants` price/ETA metadata, `Placement.requires_double_confirmation`, `MCP_ALLOWED_ORIGINS`, `AUTH_RATE_LIMIT`/`EVAL_RATE_LIMIT` rate limiting, `python -m backend.cleanup`, versioned `schema_migrations` + `orders.placed_seq`, `GET /api/orders` N+1 fix, security headers, `evals/run.py --delay`, and `evals/results/groq.json`).
- **25 Dec 2026 — Weather fallback, UI overhaul & hardening:** Added MET Norway (`api.met.no`) and client-side Open-Meteo weather fallbacks, refreshed desktop/mobile UI (`header::before` frosted-glass fix freeing the fixed mobile nav bar, receipt preview cards, tool-trace chips, FSSAI diet marks, spice meters, budget meter, and 5-step order stepper), added pre-LLM Unicode sanitization + injection/story/off-topic quota filters (`backend/guardrails.py`, `CHAT_RATE_LIMIT=60`, Layer 2 `is_food_request`, deterministic cart-edit bypass for `"make it ten"`/`"10 kar do"`), fixed `X-Forwarded-For` spoofing and bounded rate-limiter memory, added `/mcp` rate limiting (`MCP_RATE_LIMIT=120`) and `X-Frame-Options`/`CSP` headers, consolidated `commerce.menu()`, updated `ARCHITECTURE.md`, and verified `288 passed` locally.
