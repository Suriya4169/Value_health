# Expense Claim Checker (Track A)

**New here? Start with [TUTORIAL.md](TUTORIAL.md):** `./claimchecker.sh setup` once, then `./claimchecker.sh up` (Docker) or `./claimchecker.sh local` (no Docker).

Automated finance claim reviewer that extracts bill fields, checks cross-claim SQL facts, retrieves applicable policy rules, runs a deterministic rule engine (`approve | reject | needs_more_info`), and persists the decision + audit trail in one transaction.

## Approach
Two containers (see [docs/architecture.md](docs/architecture.md)):

- **db**: PostgreSQL 16 + pgvector. Holds the 50k claim history, claims/bills/decisions/audit, and the policy embeddings. It also runs the claim checks as SQL functions (`database/functions.sql`): `submit_bill` (duplicate via unique index + daily meal total) and `record_decision` (decision + audit in one transaction).
- **app**: FastAPI (`backend/`) + Streamlit (`frontend/`) + the AI module (`ai/`), using a **local LLM via Ollama** on the host (`qwen2.5:3b`, `nomic-embed-text`).

Per claim (`ai.decision_engine.review_claim`):
1. **Extract** the bill: regex first, then the LLM fills fields regex couldn't parse and flags alcohol or personal items. Every LLM value is checked against the bill text.
2. **Check** cross-claim facts in the db container (`submit_bill`).
3. **Decide** with the deterministic engine (`policy/policy.md`, R01–R11 + precedence).
4. **Retrieve** policy text: pgvector search limited to the bill's category, with Postgres full-text search as fallback.
5. **Explain**: the LLM writes a sentence based on the rule that decided the claim.
6. **Store** the decision and audit record with `record_decision`.

The LLM never decides; it extracts and explains.

## Repository layout & who built what
| Folder | Owner | |
|---|---|---|
| `ai/` | Member 1 (AI/ML) | extractor, retriever, decision engine, prompts, schemas |
| `database/`, `data/` | Member 2 (Data & DB) | schema, SQL functions, indexes, loader, queries; data generation and sealed split |
| `backend/`, `frontend/`, `evaluation/` | Member 3 (Full-stack & eval) | FastAPI, Streamlit UI, baselines and evaluation |

Details and hand-off contracts: [docs/TEAM_SPLIT.md](docs/TEAM_SPLIT.md).

## Run (fresh clone)
One-time host setup (Docker, Ollama models, `OLLAMA_HOST=0.0.0.0`) is in [docs/runbook.md](docs/runbook.md).
```bash
cp .env.example .env
docker compose up --build   # db + app; app loads schema, 50k history, policy index
# Dashboard http://localhost:8501 · API http://localhost:8000/docs · readiness /ready
```
Local development (the Makefile sets `PYTHONPATH=.`):
```bash
make setup && make test && make lint
make eval            # baselines vs full system on dev + sealed test, writes predictions/test_predictions.csv
make eval-retrieval  # RAG recall on dev (needs DATABASE_URL + Ollama)
make explain         # before/after query plans -> database/explain/
```

## Results (dev / sealed test vs baselines)
| System | Dev (`n=81`) | Sealed Test (`n=39`) | Rule-ID Acc (`n=39`) |
|---|---|---|---|
| Majority baseline (`approve`) | 45.7% | 41.0% | — |
| Amount-threshold baseline | 43.2% | 35.9% | — |
| **Full system** | **100.0%** | **97.4%** | **97.4%** |

See [docs/evaluation.md](docs/evaluation.md) for confusion matrices and error analysis.

## Schema & index rationale
PostgreSQL schema in `database/schema.sql` (`claims`, `bills`, `decisions`, `audit_log`, `claim_history`, `policy_chunks`) with the `uq_bill_dup` functional unique index, claim-check functions in `database/functions.sql`, and query indexes in `database/indexes.sql`. See [docs/data_model.md](docs/data_model.md); plans are captured with `make explain`.

## Known limitations
See [docs/known_limitations.md](docs/known_limitations.md).
