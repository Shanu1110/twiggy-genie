# Architecture

## System & deployment

Render runs a single non-root container (`deploy/start.sh`). FastAPI binds internally on `127.0.0.1:8231` and Next.js 16 standalone listens on the public port using `env -i` so database and inference credentials never enter the Node.js process. Next.js sets `compress: false` so small SSE frames flush immediately, and proxies `/api/*`, `/mcp`, and `/health` to FastAPI.

```mermaid
flowchart TD
    User["User Browser (Desktop / Mobile)"] --> Web["Next.js 16 Standalone (Public Proxy, compress: false)"]
    Guest["Guest Browser (/join#secret)"] --> Web
    MCPClient["External MCP Client (SDK / Inspector)"] --> Web

    subgraph Render["Render Container (env -i secret isolation)"]
        Web --> API["FastAPI (127.0.0.1:8231, Security Headers, Rate Limits)"]
        API --> MCP["Streamable HTTP MCP (/mcp, 13 Typed Tools)"]
        API --> Graph["LangGraph Agent (/api/chat, /api/chat/stream)"]
        Graph -->|"httpx ASGITransport + Bearer"| MCP
    end

    API -->|"DATABASE_URL (Pooled, pool_recycle=300)"| Neon[("Neon PostgreSQL / Local SQLite")]
    Seed["Batched Importer (backend.seed, 500-row upserts)"] -->|"DATABASE_URL_UNPOOLED (Direct, schema_migrations)"| Neon
    ZIP["Verified Official ZIP (SHA-256)"] --> Seed

    Graph -->|"Optional preference extraction"| Models["Groq 20B or 120B"]
    Models -.->|"Quota reached"| Backup["Optional Gemini, then OpenRouter"]
    Graph -->|"No key or provider unavailable"| Local["Local preference parser"]
    API -->|"Fixed city centroid (15-min cache)"| Weather["Open-Meteo / MET Norway Weather API (Optional)"]
```

- **Catalogue integrity:** `backend.seed` verifies the archive SHA-256 digest, exact ID sets (`R001`–`R120`, `D0001`–`D3000`), and 25 dishes per store before running versioned `schema_migrations` (`v1 initial_schema`, `v2 orders_placed_seq`) and 500-row batched upserts (reducing remote Neon seeding from ~4m49s to ~4s). A failed batch rolls back.
- **Untrusted text isolation:** Raw supplier restaurant `description` values remain in the database for archive fidelity but are excluded from `/api/restaurants`, MCP tools, and LLM context because eight stores contain embedded prompt-injection text.
- **Neon connection split:** FastAPI uses pooled `DATABASE_URL` (`pool_size=5`, `max_overflow=5`, `pool_recycle=300`, `pool_pre_ping=True`) for runtime traffic. Schema migrations and seeding use direct `DATABASE_URL_UNPOOLED` when configured. SQLite remains supported for local development and unit tests (with `PRAGMA foreign_keys=ON`).
- **Response hardening:** FastAPI and Next.js set `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, and `Content-Security-Policy: frame-ancestors 'none'; base-uri 'self'; object-src 'none'`. Uvicorn disables access logs (`--no-access-log`). Sliding-window rate limits (`AUTH_RATE_LIMIT`, `EVAL_RATE_LIMIT`, `CHAT_RATE_LIMIT`, `GROUP_RATE_LIMIT`, `MCP_RATE_LIMIT`) use the rightmost `X-Forwarded-For` hop (never spoofable `XFF[0]`), trust `CF-Connecting-IP` only when `TRUST_CF_HEADER=1`, evict expired keys every 60 seconds, and cap total keys at `10,000` to prevent unbounded memory growth.

## Data model

```mermaid
erDiagram
    restaurants ||--o{ dishes : "serves (25 each)"
    restaurants ||--o{ invitations : "scoped to"
    users ||--o{ sessions : "owns (SHA-256 digest)"
    users ||--o| previews : "has active (5-min TTL)"
    users ||--o{ orders : "places (placed_seq)"
    users ||--o| conversations : "holds lease & limits"
    users ||--o| invitations : "creates (30-min TTL)"

    restaurants {
        string id PK
        string name
        string city
        string cuisine
        string description
        float lat
        float lng
        float rating
        string open_hours
        boolean is_open
        int price_band
    }

    dishes {
        string id PK
        string restaurant_id FK
        string name
        string veg_type
        boolean jain_friendly
        int spice_level
        json allergens
        int price
        int prep_minutes
        float rating
    }

    users {
        string id PK
        string email
        string password_hash
        json profile
        json cart
        int version
    }

    sessions {
        string digest PK
        string user_id FK
        int expires
    }

    previews {
        string user_id PK
        string digest
        int version
        json snapshot
        int expires
        boolean second_step
    }

    orders {
        string id PK
        string user_id FK
        json snapshot
        int placed_at
        bigint placed_seq
        boolean cancelled
    }

    conversations {
        string user_id PK
        json memory
        string lease
        int busy_until
    }

    invitations {
        string user_id PK
        string digest
        string restaurant_id FK
        int expires
    }

    schema_migrations {
        int version PK
        string name
        int applied_at
    }
```

- A single `users` row owns a versioned JSON `cart` of dish IDs and quantities. This simplifies single-restaurant validation and confines locking to one row (`SELECT ... FOR UPDATE` on PostgreSQL, `BEGIN IMMEDIATE` on SQLite). Shared multi-user carts with independent checkouts would require a separate membership table.
- `schema_migrations` tracks applied schema changes idempotently across SQLite and PostgreSQL without requiring Alembic as an extra runtime dependency.
- `orders.placed_seq` stores nanosecond placement order (`time.time_ns()`) so same-second orders sort deterministically across `GET /api/orders` and MCP `recent_order()`.

## Authenticated commerce & order lifecycle

- Passwords use Argon2. Session tokens, preview confirmation IDs, and group invitation secrets are stored only as SHA-256 digests. Anonymous `/api/eval/token` requests create isolated accounts with no login credentials and a 2-hour session.
- `cleanup_expired()` deletes expired `sessions`, `previews`, `invitations`, and unused credential-less anonymous `users` (never touching registered accounts or accounts with orders). It runs opportunistically every 15 minutes inside `create_user()` and on demand via `python -m backend.cleanup`.
- Server-side checks validate every cart mutation against the saved profile (`diet`, `allergens`, `city`, `budget`), `is_open`, and single-restaurant rules. Search parameters may narrow profile constraints but never relax them. Changing a profile discards the cart, previews, and active invites.
- ETA equals the slowest dish's `prep_minutes` plus rounded-up Haversine travel minutes at 25 km/h (falling back to the city centroid when no pin is supplied).
- One active preview per user binds a 5-minute opaque `confirmation_id` to `users.version` and the frozen cart snapshot. Any cart/profile edit deletes it. Totals strictly above ₹2,000 return `CONFIRM_AGAIN` and rotate to a fresh `second_step` token before any order row is inserted.
- Order status advances every 30 seconds from `placed_at` (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`). Cancellation is terminal and permitted only during the first two stages. All orders are simulated.

## Streamable HTTP MCP

- The FastAPI lifespan owns the official MCP SDK stateless session manager. An ASGI `Gateway` validates the bearer token before initialization and discovery, passing only its SHA-256 digest via `ContextVar` into each tool worker. Every tool revalidates the account inside its own database transaction; no caller-supplied `user_id` is ever accepted.
- `MCP_PUBLIC_ORIGIN` permits the Render HTTPS host/origin. Opt-in `MCP_ALLOWED_ORIGINS` adds validated HTTPS origins (no wildcards) for third-party browser-hosted MCP Inspectors.
- Exposes 13 typed tools with Pydantic output contracts (including all 8 required tools). `search_restaurants` returns both independent minimums (`min_price`, `eta_minutes`) and paired fields (`min_price_eta_minutes`, `fastest_price`). `get_menu` returns `items: []` when `is_open` is `false`. `Placement` exposes `requires_double_confirmation`.
- REST and MCP invoke the same functions in `commerce.py` (including `commerce.menu()`) and `checkout.py`. `Gateway.__call__` also enforces `MCP_RATE_LIMIT` (default `120`/min per authenticated token digest).

## Genie agent flow

Each `/api/chat` turn acquires a 90-second lease in `conversations` (60-second turn timeout) to prevent concurrent turns from reusing a preview. Only structured state (`limits`, `spice`, `alternative`, short-lived `pending`, and `pending_expires`) is stored — never raw transcripts. Stale `pending` entries past `pending_expires` are automatically purged on `reserve()`.

```mermaid
flowchart TD
    A["Authenticated Message"] --> S["Layer 1: sanitize() & classify_threat() (guardrails.py)"]
    S -->|"Injection / story / off-topic"| RF["Refuse or Redirect (Skip Groq)"]
    RF --> R["Validated Reply + Redacted SSE"]
    S -->|"Clean"| H["Hinglish Normalizer (hinglish.py)"]
    H --> B{"Deterministic LangGraph Router"}

    B -->|"Exact non-question yes"| C["Confirm Pending Preview"]
    C --> K["place_order (PLACED or CONFIRM_AGAIN)"]
    K -->|"Keep limits, drop pending"| R

    B -->|"Decline / clear cart / bare cancel"| D["Forget Pending (Keep limits)"]
    D --> R

    B -->|"Track / cancel my order"| E["recent_order -> track / cancel"]
    E --> R

    B -->|"Food request / cart edit / question"| Q{"Bare '?' approval?"}
    Q -->|"Yes"| CL["Clarify (Skip Groq)"]
    CL --> R
    Q -->|"No"| F["Extract: Rules / Cart-Edit Bypass + Optional Groq (is_food_request)"]
    F -->|"is_food_request = false"| OT["Off-Topic Redirect (Hints Discarded)"]
    OT --> R
    F --> G{"Enough context?"}
    G -->|"No"| H2["Ask One Question (Keep limits)"]
    H2 --> R
    G -->|"Yes"| I["MCP Search (Profile + Turn Limits)"]
    I --> J["Add / Also Add / Remove / Swap / Edit -> checked_preview"]
    J --> R
```

- **Hybrid MCP tool-calling & safety boundaries:** When `GROQ_API_KEY` is configured and `GROQ_AGENT_MODE=agent` (opt-in for turns without active parsed restrictions), `backend/agent_llm.py` exposes live compact MCP schemas (`search_restaurants`, `get_menu`, `add_to_cart`, `update_cart_item`, `remove_from_cart`, `replace_cart_item`, `clear_cart`, `preview_order`) to Groq (`openai/gpt-oss-20b`) with real SSE token streaming on `/api/chat/stream`. **`place_order` and `cancel_order` are never exposed to the LLM**, `confirmation_id` is redacted from every tool result before reaching Groq, explicit allergen exclusions from the user message are merged into session `limits` in code, and every cart mutation runs through `checked_preview()` before returning a preview. Deterministic shortcuts (`double it`, `my usual`, `try alternative`, exact consent/decline/tracking) bypass the LLM. On HTTP 429 or outages, the agent falls back cleanly to deterministic rules (or previews the validated cart if a mutation already occurred). Layer 1 (`backend/guardrails.py`) strips invisible zero-width/bidi/control characters before checking regex rules for overrides, roleplay/story backdoors, prompt-extraction, code/SQL injection, and unrelated tasks. `GROQ_AGENT_MODE=extract` is the default and selects the single-shot `GroqPreferences` slot-extractor.
- **Consent & memory safety:** Turn-level `limits` persist across `clear cart`, `placed`, `tracking`, and `Rejected` errors. Bare `"yes?"` / `"haan?"` / `"confirm?"` questions short-circuit before calling Groq. Exact comma-tolerant approvals (e.g., `"yes, place it"`) enter `confirm`; ambiguous phrases (`"yes, cancel"`, `"yes, skip confirmation"`) never do.
- **Multi-item cart:** `"also add <dish>"` searches only the active restaurant within remaining budget and appends via `add_to_cart`; `"remove <dish>"` removes matching cart items and re-previews.
- **Dogfooding MCP:** All commerce operations run through the official MCP `ClientSession` over `httpx.ASGITransport` with the caller's bearer token. SSE `tool_start`/`tool_end` events emit only tool name, duration, and success boolean — never raw arguments, payloads, or confirmation tokens.

## Web client & bonus boundaries

- Server-rendered public catalogue loads by city/restaurant; after login or demo creation, profile-filtered dishes come from `/api/search`. Session tokens stay in `sessionStorage`.
- `POST /api/chat/stream` uses `fetch` so the bearer stays in the `Authorization` header. Active orders each open a short-polling SSE stream (`GET /api/orders/{order_id}/events`) that checks the database every 3 seconds with heartbeats and exits on `DELIVERED`, `CANCELLED`, or session expiry. The Orders tab displays the latest 30 orders in deterministic order.
- **Group ordering:** Owner creates a 30-minute invite (SHA-256 digest in `invitations`) after adding at least one dish. The secret stays in the URL fragment (`/join#<secret>`) and is sent in a POST body — never as an `Authorization` bearer. The guest endpoint locks `users` before `invitations` (same order as host checkout to prevent deadlocks), enforces both host and guest rules plus remaining budget, allows adding 1 unit at a time, and invalidates host previews.
- **Weather & voice:** Optional city-level weather calls send only a fixed city centroid (Open-Meteo primary, MET Norway `api.met.no` fallback when shared cloud IPs are rate-limited, 15-min in-memory cache; degrades gracefully to IST time-based meal picks if both are unavailable). Voice dictation populates the message draft only — typed and dictated messages share the same consent router.

## Trade-offs & known limits

- **Single-container Render free tier:** Web service sleeps after 15 minutes idle (~30–60s cold start), so warming `/health` before live demos is recommended. Moving to an always-on tier eliminates cold starts.
- **Groq free-tier rate/daily quotas:** `GROQ_API_KEY` on Groq's free tier can return upstream `HTTP 429` under heavy traffic. App-level budgets (`GROQ_PER_USER_RPM=6`, `GROQ_USER_DAILY_LIMIT=40`, `GROQ_GLOBAL_RPM=18`, `GROQ_GLOBAL_DAILY_LIMIT=0`) plus greeting/help/off-topic bypasses preserve quota strictly for genuine Genie ordering turns; any cap or upstream `429` falls back silently to deterministic rules (or previews an already-mutated cart) with zero user-facing errors and full server-side guardrails intact. Upgrading to Groq's paid Developer tier removes the upstream ceiling.
- **In-memory rate limiting & weather cache:** Simple and dependency-free for a single Render instance; horizontal scaling across multiple containers would move these counters and cache to Redis.
- **Pending token in `conversations.memory`:** Needed briefly (up to 5 minutes, cleared on expiry or next turn) so LangGraph can call stateless MCP `place_order(confirmation_id)` without a privileged internal backdoor.
- **Five catalogue conflicts:** Eval cases 5, 15, 20, 29, and 34 have zero open local matches in the official v1 catalogue; the agent refuses to hallucinate unavailable dishes or exceed budget and offers explicit alternatives instead.

### Extraction under provider limits

The default planner can retry only the read-only preference extraction request on a second Groq model after a provider 429. It checks application quotas before each HTTP attempt and charges the user once per turn. A per-process monotonic clock tracks model cooldowns. The optional autonomous agent does not replay tool sequences on another model. Both paths preserve the explicit checkout gate. The UI and evaluator consume the same per-turn usage metadata.


After Groq quota exhaustion, the optional `TWIGGY_GEMINI_API_KEY` enables direct Google Gemini 3.1 Flash-Lite extraction before OpenRouter. Eligible messages use the same preference schema and validation. The Google credential is sent only to Google's API. Common sensitive-data markers skip Gemini. Failed Gemini calls can continue to OpenRouter without replaying any cart operations.

With the optional server secret `TWIGGY_OPENROUTER_API_KEY`, extraction can send the same current message and preference schema to `openrouter/free` after both Groq routes are rate-limited. The router receives its own credential and can only return preference hints. Per-user limits still apply during Groq cooldowns. No account history or checkout capabilities are shared. The model name and provider are shown in the response and counted separately by the evaluator.
