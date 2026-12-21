# Catalogue architecture

```mermaid
flowchart TD
    User[Browser] --> Web[Next.js server]
    Web --> API[FastAPI catalogue API]
    API --> DB[(PostgreSQL or local SQLite)]
    ZIP[Verified official ZIP] --> Seed[Transactional importer]
    Seed --> DB
```

A restaurant has many dishes. The restaurant ID is a foreign key on each dish. The original IDs remain stable across imports. Prices are whole rupees and allergens use JSON arrays.

The seed command checks the archive digest, exact ID sets and per-store counts before upserting. A failed write rolls back the batch. The database retains raw descriptions for fidelity. The restaurant endpoint excludes this free text because supplier descriptions include untrusted instructions.

## Authenticated commerce

Passwords use Argon2. The session table stores only a digest of each random bearer token, its owner and expiry. Each anonymous evaluation request creates a separate user. The client cannot select a different account by passing a user ID.

One user row owns a versioned JSON cart of dish IDs and quantities. This simplifies single-restaurant changes and limits locking to one account. PostgreSQL locks the account during mutations. In SQLite a write transaction starts before reading. A failed operation rolls back. This design suits small individual carts. Shared carts would require a separate membership model.

The server validates every item against the current profile, restaurant city, is_open, and total budget. The saved budget is a hard ceiling. A profile change discards the cart. The search endpoint may narrow profile constraints but never relax them. The ETA uses the slowest dish plus rounded-up Haversine travel minutes at 25 km/h. The initial city coordinates approximate the catalogue centroid when no delivery pin is given.

## Order state

One active preview per user binds a five-minute opaque ID to a version and checkout snapshot. Any successful edit invalidates it. Placement validates ownership, expiry and current catalogue data within the same transaction that creates the order and consumes the preview. Above ₹2,000 the first placement attempt rotates the ID without ordering. The conversational client must wait for explicit user consent at each step.

The simulator derives status from elapsed time since the persisted placement timestamp. Every 30 seconds the stage progresses through PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY and DELIVERED. This accelerated demo clock is separate from delivery ETA. Cancellation is terminal and available only at the first two stages. No real payment or dispatch occurs.

Before public deployment, add abuse controls to token issuance and login, cleanup for expired test accounts, HTTPS and log redaction.

## Streamable HTTP

The FastAPI lifespan owns the official SDK session manager. An ASGI gateway validates the bearer before initialization and discovery. A request-scoped context carries only its digest into the tool worker. Every tool revalidates the account inside a transaction. No caller-supplied user ID selects the cart. A stateless transport allows requests to move between workers sharing the same PostgreSQL database.

The SDK derives tool schemas from annotated arguments and Pydantic response models. The server omits free-text supplier descriptions and returns structured data. REST and MCP both call the same checkout, cart and search functions. The client handles conversation and explicit consent. The server enforces ownership, token expiry and snapshot consistency.

## Genie

Each /api/chat request reserves the account conversation for up to 90 seconds. A turn has a 60-second timeout. The lease prevents concurrent chat replies from spending one preview twice. A short database transaction stores only the active constraints, optional suggestion, spice context and pending approval, not a transcript. The agent reads recent non-cancelled order history through MCP for repeat requests.

```mermaid
flowchart TD
  A[Authenticated message] --> B{LangGraph router}
  B -->|Explicit yes| C[Check pending preview]
  B -->|Decline| D[Forget approval]
  B -->|Track or cancel| E[Recent order]
  B -->|Food request| F[Extract constraints]
  F --> G{Enough context?}
  G -->|No| H[Ask one question]
  G -->|Yes| I[Search and validate]
  I --> J[Edit cart and preview]
  C --> K[Place or request second consent]
```

Groq, when configured, only receives the current request text for preference extraction. It cannot call checkout. A deterministic parser and service checks enforce recognized limits. Unrecognized language can still require clarification. All commerce operations use the official MCP client over the same HTTP ASGI endpoint with the original bearer. No external self-request or separate privileged commerce path is needed. Text chunks are emitted after validation. Streaming tool events contain names, duration and success, never raw arguments or tool output.

## Web client and order events

The server renders the public catalogue for the selected city. After authentication the client loads profile-filtered dishes through /api/search. Cart mutations refresh the cart from commerce responses and clear the previous approval controls. Chat consumes POST /api/chat/stream using fetch so the bearer stays in the header. Each active order has a separate authenticated GET /api/orders/{order_id}/events stream. It sends status changes every three seconds at most, with heartbeats between transitions. The server opens a short read transaction per check and exits on cancellation, delivery or session expiry. The Orders tab reads the user's most recent 30 orders.

## Group and recommendation boundaries

An invitation has one owner, a restaurant ID, a digest and a 30-minute expiry. The host must add a dish first. The link fragment stays out of the navigation URL sent to the server. The guest submits the capability in a POST body, never as a login bearer. The guest endpoint locks the owner row before rereading the invitation. It returns compatible menu items only, and can add one unit per request. It cannot edit quantities, read the delivery address or authorize checkout. As with host edits, adding an item increments the cart version and invalidates existing previews. Clearing the cart, changing profile, signing out, placing an order or revoking the invitation closes the link.

The optional weather request sends a fixed city centroid and weather variables to Open-Meteo. It never sends a delivery pin, token, chat, or profile. The API caches conditions for 15 minutes. The browser filters existing eligible menu options by IST or weather. Suggestions do not create orders. Voice fills a draft only. The same consent router applies to typed and dictated messages.
