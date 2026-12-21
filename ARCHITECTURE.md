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

The read API uses the supplied is_open flag. This is a catalogue view, with no personalised safety or checkout decisions yet. The planned MCP server and agent will share a commerce layer with transactional validation at checkout. The evaluation scenarios must never be used as runtime answers.
