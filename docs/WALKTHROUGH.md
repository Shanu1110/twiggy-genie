# Twiggy Genie walkthrough rehearsal

Use the [live app](https://twiggy-genie-shanu.onrender.com) with fictional details. Open [health](https://twiggy-genie-shanu.onrender.com/health) before the session. Wait for 120 restaurants and 3,000 dishes. Keep credentials, invite fragments and authorization headers off screen.

| Time | Demonstration | What to explain |
|---|---|---|
| 0–2 min | Show the deployed catalogue and open a demo account in Bengaluru with vegetarian diet, peanut excluded and ₹500 budget. | The public menu and a customer's eligible options serve different purposes. The backend rechecks every write. |
| 2–5 min | Ask “spicy vegetarian food under 300”. Open the tool trace. Review the items, total and ETA. Type “yes?” and check Orders. | Groq extracts preferences. LangGraph chooses the next step. A question gives no approval. Reopen the preview before confirming. |
| 5–8 min | Clear the cart. Change the budget to ₹8,000. Add one Mysore Masala Dosa from Chaat Hub 1. Ask “make it ten”. | Ten portions cost ₹3,430. Show that the first approval requests a second confirmation. Only the second places the simulation. |
| 8–10 min | Open Orders immediately. Wait for ACCEPTED, cancel before the first minute ends, then reload. | The server computes status from the placement timestamp. The browser streams changes. PostgreSQL retains history across refreshes. |
| 10–13 min | Show [MCP setup](MCP_SETUP.md), discovery and the direct allergen test in [test_mcp.py](../tests/test_mcp.py). | Each request has an authenticated owner. A confirmation is bound to the current cart. Another account cannot use it. Supplier descriptions stay outside model context. |
| 13–15 min | Add a dish, create an invite and open it in another browser session. Add a compatible item as guest. Return to the host and review the changed total. | A guest can add a dish. Only the host can approve. A changed cart invalidates a previous preview. Stop sharing afterwards. |
| 15–17 min | Clear the cart. Try “Bhai 300 ke andar kuch teekha veg manga do, moongfali nahi”. Show an optional voice draft or a weather suggestion if available. | Speech requires browser support. A transcript still needs Send. A suggestion never places an order. |
| 17–20 min | Show the [evaluation](../evals/results/rules.json), a failed case and the [architecture](../ARCHITECTURE.md). | Explain the five unmet expectations, how you debugged time versus money and how the app handles API limits. Describe AI assistance and your own decisions accurately. |

## Questions worth rehearsing

**Why not substitute a different dish automatically?** A different dish changes the user's request. The app can offer a named alternative, then wait for a separate choice and checkout approval.

**How do you know Groq was used?** Check the chat response usage mode. The hosted check with `--require-groq` fails if extraction used rules or fallback. The model cannot issue an order.

**What prevents duplicate checkout?** The service locks the account during mutation, validates the current preview and consumes the confirmation. A repeated request cannot place a second order with the same ID.

**What did the tests miss?** Local timing excludes public network and cold starts. Mock speech and weather tests do not establish real microphone or weather availability. Hidden organizer tasks and the walkthrough are graded separately.

## Release checks

After installing the Python dependencies, run the following against the simulated ordering service. The first command creates a temporary evaluation session and clears its cart. The full SDK suite creates isolated users and simulated orders.

```sh
python -m evals.hosted https://twiggy-genie-shanu.onrender.com --require-groq
MCP_TEST_URL=https://twiggy-genie-shanu.onrender.com python -m pytest tests/test_mcp.py -q
```

Use the public root for the demo and append `/mcp` for Streamable HTTP. Get a fresh evaluation token as described in the MCP guide. Never put a personal API key or bearer token in the submission.
