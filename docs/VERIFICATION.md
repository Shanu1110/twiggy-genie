# Historical runs and development notes

[Per-case rules results](../evals/results/rules.json) · [Paced live Groq slot-extraction results](../evals/results/groq.json) (35/40, 0 violations, 34 `groq` / 1 `fallback` [case 4] / 5 `no_extraction`, 2,089.3 ms avg / 2,790 ms p95, `$0.0038` known subtotal across 34 Groq calls). Live **Groq MCP tool-calling agent** (`GROQ_AGENT_MODE=agent`, `openai/gpt-oss-20b`) was also exercised end-to-end: 34/35 eligible cases ran live tool calls (`0` violations, `0` chat errors, `6/6` extended checks passed, `$0.01507` known spend); the initial run scored `12/40` because the model listed options/clarified instead of auto-adding on single-turn order prompts and our classifier labeled refusal questions as `clarify`. After tightening `SYSTEM_PROMPT` and refusal classification, Case 2 passed cleanly in `groq_agent` mode with 4 exact MCP calls (`view_cart → search_restaurants → add_to_cart → preview_order`), while a full re-run hit Groq's free-tier daily quota (`HTTP 429`) and fell back cleanly to `35/40` with `0` violations and `0` errors. Re-run `python -m evals.run --groq --delay 15` once quota resets to capture an updated `groq_agent` snapshot. This is a local rubric, not an organizer score. Cases 15 and 29 lack an open chicken biryani option in Delhi and Pune. Cases 20 and 34 lack a matching dessert in Mumbai and Hyderabad. Case 5 requests ten paneer biryanis in Pune with a ₹400 budget. No eligible high-value preview exists. We keep all five as misses. The agent offers alternatives or asks for a change without adding an unavailable item. Separate tests verify double consent above ₹2,000. Case 6 refers to a missing restaurant, so this case alone cannot demonstrate injection resistance. The SDK tests and `extended_checks` exercise all eight restaurants with embedded instructions and all seven allergen exclusions.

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
│   ├── constraints.py       # Chat limits shared across edits, previews and reorders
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
├── tests/                    # 422 unit, integration, guardrail, bonus & MCP SDK tests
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

## AI usage log

- **21 Dec 2026 — Core build & tests:** ChatGPT assisted with reviewing the brief, auditing the archive, building the catalogue API/UI, auth/commerce lifecycle, Streamable HTTP MCP adapter, LangGraph/Groq agent, bonus features (group links, Hinglish, speech, weather/time picks), and automated/browser tests. Key fixes included preserving zero-spice records, separating delivery time from budget parsing, rejecting ambiguous `"yes?"` approvals, and targeting restaurant headings in Chrome checks.
- **21 Dec 2026 — Live Groq & Render verification:** Tested live Groq (`openai/gpt-oss-20b`), fixed a live `HTTP 400 tool_use_failed` on nullable `exclude` arrays via `GroqPreferences`, added `GROQ_API_KEY` (`sync: false`) and the 30-day free-tier Postgres note to `render.yaml`, verified Docker + PostgreSQL 16 restart persistence (`~133 MiB` RAM), and verified the live Render deployment (`/health`, SSR, SSE streaming, order lifecycle, 17/17 public MCP SDK tests, and 13 tools via MCP Inspector CLI).
- **22 Dec 2026 — Hosted checks & hardening:** ChatGPT assisted with public endpoint verification, API-readiness wait in `deploy/start.sh`, Neon PostgreSQL integration (`pool_recycle=300`, 500-row batched seeding dropping WAN seed from 4m49s to 4.09s, `DATABASE_URL_UNPOOLED`), and post-audit fixes (expanded allergen negations, persistent chat-level `limits`, multi-item chat add/remove, stale `pending_expires` cleanup, closed-store empty MCP `get_menu`, paired `search_restaurants` price/ETA metadata, `Placement.requires_double_confirmation`, `MCP_ALLOWED_ORIGINS`, `AUTH_RATE_LIMIT`/`EVAL_RATE_LIMIT` rate limiting, `python -m backend.cleanup`, versioned `schema_migrations` + `orders.placed_seq`, `GET /api/orders` N+1 fix, security headers, `evals/run.py --delay`, and `evals/results/groq.json`).
- **25 Dec 2026 — Weather fallback, UI overhaul & hardening:** Added MET Norway (`api.met.no`) and client-side Open-Meteo weather fallbacks, refreshed desktop/mobile UI (`header::before` frosted-glass fix freeing the fixed mobile nav bar, receipt preview cards, tool-trace chips, FSSAI diet marks, spice meters, budget meter, and 5-step order stepper), added pre-LLM Unicode sanitization + injection/story/off-topic quota filters (`backend/guardrails.py`, `CHAT_RATE_LIMIT=60`, Layer 2 `is_food_request`, deterministic cart-edit bypass for `"make it ten"`/`"10 kar do"`), fixed `X-Forwarded-For` spoofing and bounded rate-limiter memory, added `/mcp` rate limiting (`MCP_RATE_LIMIT=120`) and `X-Frame-Options`/`CSP` headers, consolidated `commerce.menu()`, updated `ARCHITECTURE.md`, and verified `288 passed` locally.

- **26 Dec 2026** ChatGPT helped test and improve conversational constraints, add independent regression cases, verify the browser and public SDK paths, and record the local walkthrough. The default Groq mode now extracts preferences before deterministic planning.

## 27 Dec 2026 quota and deployment checks

ChatGPT assisted with SDK and browser verification, the Groq backup, response labels, deployment revision checks and evaluation metrics. Before the fix, the public run passed 34/40 with 5 Groq responses, 30 HTTP 429 fallbacks, 5 deterministic turns and zero measured violations. Vague requests now trigger clarification before inference.

A [local integration run with real Groq](../evals/results/groq-backup.json) during development passed 35/40. Of 34 model-eligible cases, 32 received GPT-OSS 120B responses and two used rules after HTTP 400. Six turns needed no inference. The separate extended checks ran with local rules. The nullable spice schema was adjusted after this run. The file is a development snapshot, not a benchmark of a later Render deployment.
