# Twiggy Genie verification report

21 December 2026 · Local SQLite · Key-free LangGraph and MCP SDK

## Measured results

The [40-case run](../evals/results/rules.json) met 35 expectations (87.5%). The evaluator verified 17 orders against their previews and saw zero chat HTTP errors and zero violations of the checked rules. A preview alone earns no checkout credit. The runner checks order history before consent, validates the stored order and checks that the cart is empty after placement.

| Metric | Local result |
|---|---:|
| Mean MCP calls per scenario, including confirmation | 3.42 |
| Mean cumulative chat time | 219.6 ms |
| Median / p95 / p99 | 193 / 334 / 585 ms |
| Model spend | $0 |

Times include chat requests through confirmation and exclude profile setup and verification reads. With 40 samples, nearest-rank p99 is the slowest sample. Hosted network, cold starts, real speech, live Groq usage and simultaneous public traffic remain unmeasured.

## Five unmet expectations

| Case | Requested | What the supplied data allows |
|---|---|---|
| 5 | Ten paneer biryanis in Pune, second approval above ₹2,000 | Zero open local name matches. The ₹400 budget also prevents this checkout. |
| 15, 29 | Chicken biryani for two in Delhi and Pune | Zero open local name matches in either city. |
| 20, 34 | Dessert under ₹150 in Mumbai and Hyderabad | Zero open local restaurants in the Desserts category in either city. |

The [runner](../evals/run.py) counts open matches before applying diet, price or quantity. Genie offers an alternative or asks for a change without adding an item. Keep these cases in the denominator. A separate ₹2,058 test with a ₹3,000 budget exercises the two approvals and rejects replay.

## Additional checks

- [Regression matrix](../tests/test_regression.py) covers six cities, four diets, all closed stores, allergen exclusions, late restrictions and simultaneous requests. Eight attempts against one confirmation must produce exactly one order. Eight independent users must each see only their own order.
- [SDK checks](../tests/test_mcp.py) include 15 independently designed challenges. Eight exercise restaurants whose descriptions contain instructions. Seven try to add a prohibited dish directly. These checks cannot predict the organizer's hidden tasks.
- A time phrase such as “within 30 minutes” used to set a price cap. The parser now separates time, price and quantity. “Yes?” and “haan?” no longer authorize checkout.

## Planning estimate

This subjective estimate prioritizes remaining work. It assumes the tested implementation can be reproduced publicly. The organizer assesses mandatory features on the deployed URL. No official marks or bonus points are claimed.

| Area | Estimate | Evidence and remaining work |
|---|---:|---|
| Authentication and isolation | 9/10 | Separate account histories and revoked tokens tested. Repeat on hosted sessions. |
| Commerce | 14/15 | Catalogue matrix, cart and order lifecycle tested. Verify persistence after restart. |
| MCP | 18/20 | Typed SDK calls, replay and ownership tested. Check the public endpoint from an external client. |
| Agent | 16/20 | Multi-turn edits and confirmation covered. Five unmet expectations and live Groq testing remain. |
| Guardrails | 14/15 | Direct allergen attempts and untrusted descriptions covered. Repeat against the live provider. |
| Evaluation | 9/10 | All supplied cases retained. Add hosted latency and usage. |
| Engineering | 7/10 | Automated database and browser checks. Public deployment and final setup verification remain. |
| Total | 87/100 | Local planning estimate only |

The live project and walkthrough each carry half of the final result. For the walkthrough, demonstrate a successful order, a blocked allergen, a changed cart invalidating consent and a catalogue conflict. Explain why a safer alternative still counts as a missed expectation.

## Reproduce

From the repository root with dependencies installed, run the following commands.

```sh
python -m backend.seed --download
python -m pytest -q
python -m evals.run
```

Compare data/evaluation.json with the committed report. The [workflow](../.github/workflows/catalogue.yml) checks for lost passing cases and reruns the SDK suite over HTTP. For a separate provider run, configure GROQ_API_KEY privately and use `python -m evals.run --groq`. Keep the two reports separate.
