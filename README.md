# Twiggy Genie

A conversational food ordering project for India AI Open. The first milestone is a read-only restaurant explorer built on the original six-city catalogue. Checkout, user accounts, MCP, agent and intent evaluations are pending.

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

## Verification

CI checks the dataset against PostgreSQL, including all 120 restaurants and 3,000 dishes, repeated seeding, availability, unknown menus and exclusion of descriptions. These are catalogue tests. Agent evaluation scores will be reported separately once the agent exists.

## AI usage log

21 Dec 2026 — ChatGPT assisted with reviewing the brief, auditing the archive, developing the catalogue API and UI, and writing tests. The initial spice constraint rejected valid records. The revised constraint preserves the 430 zero-spice records and the round-trip test checks every field. See [architecture](ARCHITECTURE.md).
