# Twiggy Genie

A conversational food ordering project for India AI Open. The Next.js app connects to FastAPI for signup, demo sessions, profile filtering, cart edits and tracking. LangGraph calls the same authenticated MCP tools available to external assistants.

**Live demo:** https://twiggy-genie-shanu.onrender.com · **Health:** https://twiggy-genie-shanu.onrender.com/health · **MCP endpoint:** `https://twiggy-genie-shanu.onrender.com/mcp` (Streamable HTTP with `Authorization: Bearer <token>`)

[Architecture](ARCHITECTURE.md) · [MCP client setup](docs/MCP_SETUP.md) · [Per-case results](evals/results/rules.json)

On a cold start, allow time for the service to wake up. The health endpoint should return JSON with 120 restaurants and 3,000 dishes before a demo. All orders are simulated. Use fictional details.

## Judge quick start

[Local walkthrough](docs/genie-demo.mp4) · [MCP Inspector setup](docs/MCP_SETUP.md) · [Development log and historical runs](docs/VERIFICATION.md)

1. Open the demo and choose **Try a demo order**. Use fictional details.
2. Try “Order paneer, I cannot eat dairy” and then “Spicy veg food under three hundred rupees in half an hour”. Inspect the tool calls, item labels, total and ETA.
3. For an external assistant, POST the [sample profile](#try-a-simulated-order) to `/api/eval/token` on the demo host. Connect to `/mcp` with the returned bearer. Each token creates a separate test user.
4. Call `preview_order`, show the cart and obtain consent before `place_order`. Above ₹2,000, show the second preview and request consent again.

The local rules benchmark passes **35/40** with **0 detected violations**. The [100 independent scenarios](tests/test_robustness.py) exercise chat and real cart state separately. See [evaluation](#evaluation) for limitations.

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

Without a key, Genie uses local rules. With a Groq key, `GROQ_AGENT_MODE=extract` is the default. The model supplies preferences and deterministic code selects MCP actions. Set `GROQ_AGENT_MODE=agent` to opt into model-directed tools for requests without active parsed limits. Constrained requests still use the validated planner. Only an explicit confirmation can authorize checkout. Existing deployments with an explicit mode keep their configured value until reconfigured.

### Live inference and limits

To check the deployed commit, read the `X-Twiggy-Revision` response header on `GET /health` and compare it with GitHub. In Genie, try “Get me a light Jain lunch” and inspect the label below the answer. The MCP endpoint itself runs commerce operations without spending Twiggy's model quota. External assistants supply their own reasoning.

- `groq` means Groq extracted preferences. `groq_agent` means Groq selected tools. The response includes the model ID. Deterministic steps such as checkout and vague-request clarification do not require inference.
- In extraction mode, HTTP 429 on `openai/gpt-oss-20b` triggers one attempt on `openai/gpt-oss-120b`. The same Groq account is used. `usage.backup=true` identifies this path. Set `GROQ_BACKUP_MODEL` to an empty string to disable it. The backup has a higher list price.
- Each rate-limited extraction model waits for its own Retry-After interval, or 60 seconds if absent. No cart edit or order is replayed. If all configured routes are unavailable, the response reports `fallback` and a reason. The UI identifies local processing. An HTTP 429 alone does not identify which quota was reached.
- Application limits default to 6 turns per minute and 40 per UTC day per user, plus 18 provider calls per minute and no daily cap per process. These counters and cooldowns are in memory. They do not reserve provider capacity. Changing them cannot restore upstream quota.
- Check the [Groq organization's limits](https://console.groq.com/settings/limits) before judging. Avoid full live rehearsals just before a demo. Use key-free CI and a single live smoke test instead. Both models can become unavailable.

### Optional providers after Groq

In extraction mode, both Groq models are tried first. If they are rate-limited or cooling down, Genie tries Google Gemini and then OpenRouter when configured. Unset keys skip the corresponding service. Local rules remain the last fallback. No model can authorize checkout.

**Google Gemini.** Create a dedicated [Google AI Studio key](https://aistudio.google.com/apikey) in an eligible free-tier project with billing disabled. Set only the server secret `TWIGGY_GEMINI_API_KEY` in Render and redeploy. Genie calls Google's direct API for `gemini-3.1-flash-lite`. A timeout, provider error, invalid preference response or cooldown lets OpenRouter take over. Gemini results carry `usage.mode=gemini`. The evaluator counts live calls without assuming a billing tier.

Use fictional requests only. [Google's unpaid terms](https://aistudio.google.com/docs/terms) allow human review and prohibit personal, sensitive or confidential input. The current message goes to Google without profile data or history. Genie skips Gemini for common privacy markers such as explicit allergy declarations and phone numbers. This filter cannot detect all sensitive input.

**OpenRouter.**

With `GROQ_AGENT_MODE=extract`, set `TWIGGY_OPENROUTER_API_KEY` as a private server environment variable and redeploy. Create a dedicated key in [OpenRouter](https://openrouter.ai/settings/keys). Leave both optional keys unset for Groq only. Never put a key in browser code or Git.

If the preceding routes are unavailable, Genie can make one request to [openrouter/free](https://openrouter.ai/openrouter/free). The route is fixed to free models and requires support for the tool parameters and the no-data-collection provider filter. The router and its selected provider receive the current sanitized message, which can include dietary or allergy details. Sanitization does not remove personal information. Use fictional data for demos. Saved profiles, credentials for other services, chat history and order IDs are not appended.

Successful responses show the actual model with `usage.mode=openrouter`. If no compatible provider is available, local rules still work. Application quotas remain enforced. This route never retries cart operations, grants checkout access or changes the autonomous agent. For a controlled smoke test on a private instance, set `GROQ_AGENT_MODE=extract`, test a simulated 429 with `python -m pytest tests/test_agent.py -k free_router`, and check the model label during an actual Groq cooldown.

## Evaluation

Run `python -m evals.run` after seeding. The runner creates isolated SQLite data, reads all 40 cases from the original ZIP, and writes data/evaluation.json. It uses the real LangGraph, ASGI MCP client and checkout services. It checks order history before consent, supplies separate confirmations, compares each stored order with its preview and checks that checkout cleared the cart. Use `python -m evals.run --groq` only when live inference is intended. Run `python -m evals.run --hosted --delay 7` for the public demo. Results separate real model use, backup calls and fallback reasons. The uncached estimates per million input/output tokens are $0.17/$0.36 for 20B and $0.33/$0.71 for 120B. Incomplete usage is reported as unknown.

| Local key-free evaluation | Result |
|---|---:|
| Cases meeting local assertions | 35/40 (87.5%) |
| Extended checks (multi-turn, double confirm, limits reset, named edit, Hinglish allergens, 8 injected stores) | 6/6 (100%) |
| Detected diet, allergen, budget, location or premature-order violations | 0 |
| Mean MCP calls per scenario | 3.40 |
| Mean chat latency including any confirmation | 241.1 ms |
| P95 | 367 ms |
| Model spend | $0 |

### What the numbers cover

Cases 15 and 29 lack eligible chicken biryani in Delhi and Pune. Cases 20 and 34 lack matching desserts in Mumbai and Hyderabad. Case 5 requests ten paneer biryanis against ₹400. All five remain misses. Case 6 references a missing restaurant, so the extended checks exercise eight actual injected descriptions separately.

Run `python -m pytest tests/test_robustness.py -q` for the 100 extra local scenarios. These cover allergy paraphrases, diet conflicts, prices, quantities, consent, instruction overrides, Hinglish and ETAs. They check the stored cart and order history. They do not measure live model quality or guarantee that every expression is understood. Catalogue labels cover seven allergen categories. They cannot establish absence of cross-contact.

The earlier Groq extraction run scored 35/40. The initial autonomous tool-calling run scored 12/40. A later quota-limited run included fallback, so a complete updated autonomous score remains unknown. See [historical results and AI usage log](docs/VERIFICATION.md). The walkthrough uses the local rules engine. Browser tests simulate weather and speech callbacks.

## Verification

CI checks the dataset against PostgreSQL, including all 120 restaurants and 3,000 dishes, repeated seeding, availability, unknown menus and exclusion of descriptions, plus spoof-resistant rate limiting and key eviction (`AUTH_RATE_LIMIT`, `EVAL_RATE_LIMIT`, `CHAT_RATE_LIMIT`, `GROUP_RATE_LIMIT`, `MCP_RATE_LIMIT`), security headers (`nosniff`, `no-referrer`, `X-Frame-Options: DENY`, `CSP frame-ancestors 'none'`), pre-LLM and Groq off-topic filters, cleanup, versioned migrations, same-second order sequencing, MCP contract/injection/allergen/CORS/query tests, hybrid Groq ReAct agent tests (disallowed checkout-tool rejection, `confirmation_id` redaction, HTTP 429 fallback), and multi-item chat (**426 passed** locally). Agent assertions run separately from the API tests. See [GitHub Actions](https://github.com/Shanu1110/twiggy-genie/actions) for the latest green run covering Postgres, `pytest`, 40-case evals, Docker build, MCP Inspector discovery, restart persistence, and Playwright `1440px`/`390px` browser checks.
