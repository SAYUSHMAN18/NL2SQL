# Text-to-SQL Analytics Assistant — Execution Plan

**Target:** A production-shaped NL→SQL service over a liquor-retail Postgres schema, with AST-level guardrails and a measured accuracy number.
**Duration:** 7 weekends (~10–12 hrs each). Solo.
**The one metric that matters:** execution accuracy on a 50-question eval set, reported as a before/after ablation table. Everything else in this plan exists to move that number or to make the demo safe to show.

---

## 0. Decisions already made (don't relitigate mid-build)

| Decision | Choice | Rationale |
|---|---|---|
| Query target | Fresh Postgres 16, seeded synthetic | DaruBahi is MongoDB; you need SQL + full control of ground truth |
| Vector store | pgvector, same DB | ~300 chunks total. Pinecone is a network hop and a sync problem for zero gain. Say this in the README — choosing *down* reads as judgment |
| LLM (build phase) | Gemini 2.0 Flash (free tier) | 15 RPM free at aistudio.google.com. Zero cost during dev |
| LLM (fallback) | Groq — Llama 3.3 70B | Free tier, fast inference, decent SQL quality |
| LLM (production swap) | Claude via AWS Bedrock | Drop-in when subscription exists. One env var change |
| Embeddings | sentence-transformers/all-MiniLM-L6-v2 (local) | Free, runs on CPU, 384-dim. At ~300 chunks quality gap vs Titan is negligible |
| SQL parsing | `sqlglot` | AST walking + dialect transpile |
| Framework | FastAPI + Pydantic v2 | Default stack |
| Cache | Redis | Semantic cache keyed on question embedding |
| Frontend | Deliberately minimal (single HTML page) | This project is judged on the pipeline, not the UI |

**Non-goals:** multi-database federation, a chart rendering library, auth/user management, streaming responses. All are scope traps.

---

## 1. Domain and schema

Indian liquor retail — a chain of stores across states. Chosen because excise rules, MRP-vs-selling-price, and void invoices create *genuine* ambiguity that a generic Northwind demo can't show.

See `scripts/schema.sql` for the full DDL (12 tables: stores, categories, brands, products, suppliers, staff, inventory, purchase_orders, po_line_items, invoices, sale_line_items, excise_rates).

### The deliberate traps

These are the reason the project is interesting. Each one is a way for the LLM to be confidently wrong:

1. **Void invoices.** `inv_status` must be `'P'`. Include `'V'` rows and revenue inflates ~4%.
2. **MRP ≠ revenue.** Revenue is `qty_units * unit_price - discount_amt`, not `qty_units * mrp`.
3. **Units vs volume.** "How much did we sell" is ambiguous — bottles or litres? `qty_units * volume_ml` is a different question.
4. **Fan-out on joins.** Joining `invoices → sale_line_items → po_line_items` on sku duplicates revenue rows. Classic silent 3x error.
5. **Excise is temporal.** `excise_rates` is slowly-changing; correct joins need `effective_from <= invoice date` with a window pick of the latest.
6. **Held invoices.** `'H'` is neither a sale nor a void — a third state most models ignore.

### Seed volumes

8 stores across 4 states · 40 brands · 180 SKUs · 15 months of invoices ending last month-end · ~120k invoices · ~310k line items · seasonality spikes at Diwali, New Year, Holi · 4% void rate · 1% held.

`scripts/seed_db.py` uses a fixed `random.seed(42)`. Reproducibility matters because eval ground truth is computed against this exact data.

---

## 2. LLM provider — the swap pattern

The entire LLM dependency lives in `app/core/llm.py`. Switch providers by changing one env var (`LLM_PROVIDER=gemini|groq|bedrock`).

### Free tier limits to work around

| Provider | Free limit | Mitigation |
|---|---|---|
| Gemini | 15 RPM, 1M tokens/day | Enough for dev. Eval runs (~50 calls) finish in ~4 min with 4.5s sleep between calls |
| Groq | 30 RPM, 14.4k tokens/min | Faster but lower context. Use as fallback when Gemini quota is exhausted |

---

## 3. Repo layout

```
nl2sql/
├── docker-compose.yml
├── pyproject.toml
├── .env.example
├── README.md
├── app/
│   ├── main.py                    # FastAPI: /ask /feedback /health /schema
│   ├── core/
│   │   ├── config.py              # pydantic-settings
│   │   ├── db.py                  # two pools: reader + app
│   │   ├── llm.py                 # provider swap pattern
│   │   └── embedder.py            # local sentence-transformers
│   ├── pipeline/
│   │   ├── orchestrator.py        # ties the six stages together
│   │   ├── retriever.py           # schema linking + few-shot selection
│   │   ├── generator.py           # prompt assembly, LLM call
│   │   ├── validator.py           # sqlglot AST guardrails
│   │   ├── executor.py            # read-only exec, timeout, row cap
│   │   └── explainer.py           # rows → prose + chart hint
│   ├── knowledge/
│   │   ├── dictionary/*.yaml      # one file per table
│   │   ├── metrics.yaml           # semantic layer: revenue, AOV, sell-through
│   │   └── golden.jsonl           # verified question→SQL pairs
│   └── models.py                  # Pydantic request/response
├── eval/
│   ├── questions.yaml             # 50 Q + ground-truth SQL + band
│   ├── run_eval.py
│   └── results/                   # one JSON per run, committed
├── scripts/
│   ├── seed_db.py
│   ├── schema.sql
│   ├── build_index.py             # embed dictionary + golden → pgvector
│   └── grant_reader.sql
└── tests/
    └── test_validator.py          # the one place with real unit tests
```

---

## 4. Weekend-by-weekend

### Weekend 0 — Infrastructure and the ugly loop ✅ (this scaffold)

**Goal:** a question returns rows. Nothing else.

1. `docker-compose.yml` — Postgres 16 w/ pgvector + Redis.
2. Apply the DDL, run `seed_db.py`, verify row counts.
3. Read-only role (`scripts/grant_reader.sql`) from day one.
4. FastAPI `/ask` that dumps the schema into the prompt, calls the LLM,
   validates (AST guardrails — pulled forward from Weekend 1 since it's
   cheap and this app executes generated SQL from day one), executes
   against the reader pool, returns rows as JSON.

**Done when:** `curl -X POST localhost:8000/ask -d '{"question":"total revenue last month"}'` returns a number. It will probably be wrong. That's the point.

### Weekend 1 — The safety layer ✅ (pulled into Weekend 0's commit)

`tests/test_validator.py` covers ~20 cases: DROP/DELETE/UPDATE/INSERT/ALTER/TRUNCATE/GRANT blocked, stacked statements blocked, `SELECT INTO` blocked, comment-hidden second statement blocked, CTE name shadowing a real table allowed, unlisted table blocked, missing LIMIT injected, 7+ joins blocked, clean SELECT passes.

**Done when:** every test passes, and three prompt-injection questions get blocked at the AST layer.

### Weekend 2 — Eval harness and the baseline number ⚠️ (harness built, number not yet run)

**Goal:** a number to beat. Build this *before* retrieval so the ablation is real.

Built without Docker available in the scaffolding environment: `eval/questions.yaml`
(50 questions) and `eval/run_eval.py` exist and are syntax-verified, but the harness
has never executed against a live DB, so there is no baseline number yet and the
`gold_sql` queries are unverified. This is the next thing to do — see README "Known gap".

50 questions in four bands: A · Simple filter (12), B · Aggregation (14), C · Multi-table (16), D · Temporal/window (8). Each has `id`, `question`, `gold_sql`, `band`, `traps`. Hand-verify every `gold_sql`.

`eval/run_eval.py` compares result sets (not SQL strings) against gold, tracks accuracy by band, syntax-valid rate, guardrail block rate, p95 latency, cost/query.

**Done when:** baseline number committed to `eval/results/`. Expect 45–65% overall, band D near zero.

### Weekend 3 — Data dictionary and schema retrieval ✅

One YAML per table under `app/knowledge/dictionary/` with a `gotchas` field (see `sale_line_items.yaml` for the pattern) plus `app/knowledge/metrics.yaml` as a semantic layer (revenue, AOV, sell-through).

`scripts/build_index.py` embeds each dictionary entry into a `schema_chunks` pgvector table. At query time: embed the question, retrieve top-6 tables by cosine, force-include any FK-joined table.

**Expected lift:** +8–12 points.

### Weekend 4 — Golden queries and few-shot

Seed `app/knowledge/golden.jsonl` with 25 verified pairs, **not** drawn from eval questions (data leakage — assert this in `run_eval.py`). Retrieve top-3 similar golden pairs by cosine, inject as few-shot examples. Wire `/feedback` to append thumbs-up answers back into `golden.jsonl` and re-index.

**Expected lift:** +15–25 points. This is where the number moves.

### Weekend 5 — Self-correction and explanation

Retry loop: on execution error, feed back `(failed_sql, postgres_error, question)` for one repair attempt, cap at 2 total attempts. Explainer: always render SQL alongside the answer, state assumptions encoded, chart hint via plain heuristics (`app/pipeline/explainer.py`). Optional confidence flag: 2 candidates at temp 0.3, compare result sets.

### Weekend 6 — Polish, cross-model eval, writeup

Semantic cache (Redis or `query_cache` pgvector table, threshold 0.95, replay SQL not cached rows). Tenant scoping (`store_id IN (...)` injected server-side post-validation). Cross-model eval: rerun with `LLM_PROVIDER=groq`, commit as a separate result file. Minimal single-page HTML UI (1 hour max). README ablation table as the headline deliverable.

---

## 5. Checkpoints

| Wk | Gate |
|---|---|
| 0 | `/ask` returns rows for 10/10 hand-written questions |
| 1 | 20/20 validator tests pass; 3 injection attempts blocked at AST layer |
| 2 | Baseline eval number committed to `eval/results/` |
| 3 | Every table has a dictionary YAML with at least one `gotcha` |
| 4 | Eval improved by ≥10 points over baseline; zero eval questions in `golden.jsonl` |
| 5 | Retry loop caps correctly; no bare number ever returned without SQL |
| 6 | README ablation table filled with real numbers; cross-model eval committed |

---

## 6. If you fall behind

**Cut in this order:** semantic cache → tenant scoping → confidence flag → chart hints → cross-model eval → schema retrieval (keep the dictionary, just paste all 12 tables).

**Never cut:** the guardrails and the eval harness. Those two are the entire difference between this and every other `SQLDatabaseChain` wrapper on GitHub.

---

## 7. Interview talking points

1. **Why execution accuracy, not exact match?** Two structurally different queries can be equally correct. String comparison penalizes valid answers.
2. **The real failure mode.** Not SQL injection — silent semantic wrongness. A fan-out join returns a plausible number with no error.
3. **Why pgvector over Pinecone?** ~300 chunks. A second system is complexity without benefit. Right-sizing infrastructure is a skill.
4. **Why is the guardrail layer redundant with the read-only role?** Defence in depth, fast readable failures, auditable violation counts.
5. **Why start with Gemini free and not Bedrock?** LLMs are interchangeable utilities. The swap pattern proves it. The cross-model eval proves the pipeline works regardless of provider.
6. **What broke that you didn't expect?** Answer honestly from your logs — separates builders from readers.
7. **What would you do with more time?** Column-level lineage so the explainer cites which columns fed each number; active-learning loop flagging low-agreement questions for human review.
