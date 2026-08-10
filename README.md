# nl2sql

A text-to-SQL analytics assistant over a synthetic Indian liquor-retail
Postgres schema, with AST-level guardrails and a measured execution-accuracy
number.

## Why this schema

Excise rules, MRP-vs-selling-price, and void invoices create genuine
ambiguity that a generic Northwind demo can't show. The traps are
deliberate — see "Deliberate traps" below.

## Architecture

```
question --> retriever (schema context) --> generator (LLM) --> validator (sqlglot AST)
                                                                       |
                                                                       v
                                                       executor (read-only pool, row cap)
                                                                       |
                                                                       v
                                                             explainer (chart hint)
```

- **LLM provider is a swap, not an architecture decision.** `app/core/llm.py`
  exposes a single `generate()`; `LLM_PROVIDER=gemini|groq|bedrock` picks the
  backend. Gemini Flash free tier during development, Claude via Bedrock is a
  one-env-var swap for production.
- **Embeddings are local** (`sentence-transformers/all-MiniLM-L6-v2`, 384-dim)
  — no API key, no rate limit, negligible quality gap at this corpus size.
- **Vector store is pgvector in the same Postgres instance**, not a separate
  service — at ~300 chunks total, a second system is complexity without
  benefit.
- **Every generated query passes through `app/pipeline/validator.py`**
  (sqlglot AST allowlist: SELECT-only, table allowlist, join cap, forced
  LIMIT) before it reaches a dedicated read-only Postgres role
  (`nl2sql_reader`, `statement_timeout`, `default_transaction_read_only`).
  Defence in depth: the AST layer gives fast, readable failures and
  auditable violation counts; the DB role is the backstop.

## Deliberate traps in the data

1. **Void invoices** — `inv_status` must be `'P'`; `'V'` rows inflate
   revenue ~4%.
2. **MRP != revenue** — revenue is `qty_units * unit_price - discount_amt`,
   not `qty_units * mrp`.
3. **Units vs volume** — "how much did we sell" is ambiguous (bottles vs
   litres).
4. **Fan-out on joins** — joining `invoices -> sale_line_items ->
   po_line_items` on `sku_id` duplicates revenue rows.
5. **Excise is temporal** — `excise_rates` is slowly-changing; correct joins
   need `effective_from <= invoice date` with a latest-row pick.
6. **Held invoices** — `'H'` is neither a sale nor a void.

## Status

Built through Weekend 3 of the plan in [`PLAN.md`](PLAN.md):

- **Weekend 0/1 — infrastructure + guardrails.** Schema, seed script,
  provider-swap LLM client, and the sqlglot AST validator (pulled forward
  from its planned Weekend 1 slot since the app executes generated SQL
  from the first commit). 21/21 validator tests pass.
- **Weekend 2 — eval harness.** [`eval/questions.yaml`](eval/questions.yaml)
  has 50 hand-authored questions across 4 bands (A simple filter · B
  aggregation · C multi-table/trap-laden · D temporal/window), each with a
  gold SQL query and a `traps` tag. [`eval/run_eval.py`](eval/run_eval.py)
  compares result *sets* (not SQL text) against gold and reports accuracy
  overall and by band.
- **Weekend 3 — schema dictionary + retrieval.** Every table has a
  [dictionary YAML](app/knowledge/dictionary/) with a `gotchas` field.
  [`scripts/build_index.py`](scripts/build_index.py) embeds them into
  pgvector; [`app/pipeline/retriever.py`](app/pipeline/retriever.py) now
  retrieves the top-6 tables by cosine similarity and force-includes any
  table one FK hop away, instead of dumping the full schema every time.
  [`app/knowledge/metrics.yaml`](app/knowledge/metrics.yaml) (revenue, AOV,
  sell-through) is now injected into every prompt as a semantic layer.

**Known gap — no baseline number yet.** This was scaffolded without a
running Postgres/Docker in the build environment, so `eval/run_eval.py`
has never actually executed and the `gold_sql` in `questions.yaml` has
not been hand-verified against real data (the Weekend 2 gate in
`PLAN.md` §5 explicitly requires this before the number can be trusted).
Every file compiles, all 50 `gold_sql` queries parse cleanly with
`sqlglot`, the local embedder produces real 384-dim vectors, and the
dictionary/FK graph is self-consistent — but nothing has run end-to-end
against live data. **First thing to do on a machine with Docker:**

```bash
docker compose up -d
python scripts/seed_db.py
psql "$DATABASE_URL_APP" -f scripts/grant_reader.sql
python scripts/build_index.py
python -m eval.run_eval          # commit eval/results/000-baseline.json
```

Then hand-verify each `gold_sql` in `eval/questions.yaml` against the
seeded data per the Weekend 2 gate — expect to find and fix a few, since
they were authored without execution.

Weekends 4–6 (golden few-shot, self-correction/explainer, semantic
cache/tenant scoping/cross-model eval) are not started.

## First run

```bash
git clone <repo> && cd nl2sql
cp .env.example .env             # fill in GEMINI_API_KEY
docker compose up -d             # postgres + redis
pip install -e ".[dev]"
python scripts/seed_db.py        # DDL + 15 months of synthetic data
psql "$DATABASE_URL_APP" -f scripts/grant_reader.sql
python scripts/build_index.py    # embed the schema dictionary into pgvector
uvicorn app.main:app --reload
```

```bash
curl -X POST localhost:8000/ask -H "content-type: application/json" \
  -d '{"question":"total revenue last month"}'
```

## Eval

```bash
python -m eval.run_eval
```

Writes `eval/results/NNN-baseline.json` with overall + per-band accuracy,
per-question SQL, and latency. Commit each run so the ablation table in
the final README write-up (Weekend 6) has real numbers.

## Tests

```bash
pytest tests/ -q
```
