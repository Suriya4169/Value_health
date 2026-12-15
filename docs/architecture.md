# Architecture

Two containers (`docker-compose.yml`) plus Ollama on the host. The code is split into one folder per area of ownership (see [TEAM_SPLIT.md](TEAM_SPLIT.md)).

```
 host: Ollama (GPU)  qwen2.5:3b (extraction, explanations) · nomic-embed-text (policy embeddings)
          ▲  http://host.docker.internal:11434
          │
┌─────────┴──────────────────── app container ───────────────────┐      ┌──────── db container ─────────┐
│ frontend/app.py (Streamlit :8501) ──HTTP──▶ backend/ (FastAPI :8000)    │ PostgreSQL 16 + pgvector      │
│                                              │                  │      │                               │
│ ai/decision_engine.review_claim():           │                  │      │ database/schema.sql           │
│ 1 extract   ai/extractor.py  regex + LLM (hybrid)               │      │  claims, bills, decisions,    │
│ 2 check     facts_for(bill) ─ database/queries.py ── submit_bill() ──▶│  audit_log, claim_history 50k │
│ 3 decide    rules R01–R11 + precedence                          │      │  policy_chunks vector(768)    │
│ 4 retrieve  ai/retriever.py ── pgvector search ─────────────────┼─────▶│ database/functions.sql        │
│ 5 explain   ai/prompts.py → LLM, grounded in the decided rule   │      │  submit_bill()                │
│ 6 persist   backend/routes.py ── record_decision() ─────────────┼─────▶│  record_decision()            │
└──────────────────────────────────────────────────────────────────┘      └───────────────────────────────┘
```

## Folders

| Folder | Owner | Contents |
|---|---|---|
| `ai/` | Member 1 | `extractor.py` (regex + validated LLM extraction), `retriever.py` (policy chunking, indexing, retrieval), `decision_engine.py` (rules, precedence, explanation, `review_claim()` entry point), `prompts.py` (every prompt + JSON schema), `schemas.py` (shared pydantic contracts), `llm.py` (Ollama client + settings) |
| `database/` | Member 2 | `schema.sql`, `functions.sql` (`submit_bill`, `record_decision`), `indexes.sql`, `partitioning.sql`, `kickoff_change.sql`, `load_data.py`, `queries.py` (all SQL the app runs + plan capture), `connection.py`, `explain/` |
| `data/` | Member 2 | `generate.py` (50k history), `generate_claims.py` / `generate_boundary_claims.py` (messy + boundary claims), `split.py` (seeded split + sealed manifest), `validate.py` (leakage check), the dev and sealed test sets |
| `backend/` | Member 3 | `main.py` (app, `/health`, `/ready`, `/version`), `routes.py` (`/claims*`, `/policy*`) |
| `frontend/` | Member 3 | `app.py` (Streamlit: check a claim, history, policy & retrieval) |
| `evaluation/` | Member 3 | `baseline.py`, `evaluate.py` (decision accuracy, messy-claim robustness, retrieval recall, predictions file) |

Dependencies point one way: `backend` → `ai` + `database`. `database/queries.py` imports only `ai.schemas`, plus the policy text for its in-memory fallback. `ai` never imports `backend`.

## Why the work is split this way

| Step | Where | Why |
|---|---|---|
| Extraction | `ai/extractor.py` | Regex is exact on clean layouts; the LLM handles messy ones (OCR digits, `07-Jan-25` dates, brand-name alcohol). In `hybrid` mode the full LLM extraction runs only when regex missed a field. A fully parsed bill gets just the narrow restricted-item check on its line items, so most clean bills cost 0 LLM calls. Every LLM value is validated in code: strings and numbers must appear in the bill text (after undoing OCR `l→1`, `O→0`), the GSTIN must match the format, and total consistency is computed from the line items rather than taken from the model. |
| Cross-claim checks | db container, `database/functions.sql` `submit_bill` | The daily meal cap and duplicate check span claims, so they run as SQL next to the data: the `uq_bill_dup` unique index + a `unique_violation` handler, and a `SUM` over history + earlier non-rejected bills. One round trip per claim. |
| Decision | `ai/decision_engine.py` | Deterministic, unit-tested rules with documented precedence. The LLM never chooses the outcome, so accuracy does not depend on a 3B model's reasoning. |
| Retrieval (RAG) | `policy_chunks` table + `ai/retriever.py` | Each rule in `policy/policy.md` is one chunk, embedded with `nomic-embed-text` (`python -m ai.retriever index`). Search = pgvector cosine **filtered to the bill's category + general rules**; Postgres full-text search is the fallback when embeddings are unavailable. The decided rule is always pinned first. |
| Explanation | `ai/decision_engine.py` `explain` | The LLM rewrites the engine's terse reason into a sentence with a next step, given only the decided rule's text (giving it neighbouring rules made it cite rules that did not apply). |
| Decision + audit | db container, `record_decision()` | Decision upsert and audit insert happen in one function call, so both commit or neither does. |

## Degradation

- **Ollama down:** extraction falls back to regex, retrieval to full-text search, and there is no explanation. `/ready` reports `degraded` and claims are still decided.
- **DB down:** `/ready` returns 503. Without `DATABASE_URL`, the backend uses `InMemoryRepo`, which is for tests and dev only.

## Startup (`docker/start.sh`)

1. `python -m database.load_data`: wait for db, re-apply `schema.sql` + `functions.sql` (idempotent), generate `data/history.csv` if missing, COPY-load it (skipped if rows already exist).
2. `python -m ai.retriever index`: embed the policy rules (unchanged rules are skipped).
3. `python -m ai.llm`: warm up the model.
4. Start uvicorn (`backend.main:app`) and Streamlit (`frontend/app.py`).
