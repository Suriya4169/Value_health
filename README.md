# Expense Claim Checker (Track A)

Automated finance claim reviewer that extracts bill fields, checks cross-claim SQL facts, retrieves applicable policy rules, runs a deterministic rule engine (`approve | reject | needs_more_info`), and persists the decision + audit trail in one transaction.

## Approach
`bill text / PDF` -> `extract_bill` (regex/heuristics + optional LLM fallback) -> `PgRepo` / `InMemoryRepo` -> `cross_claim_facts` (daily meal total + duplicate check) -> `retrieve_rules` -> deterministic `decide` engine (`policy/policy.md` v1.0) -> atomic `decisions` + `audit_log` write -> FastAPI (`/claims`, `/claims/{id}`, `/health`, `/version`).

## Run (fresh clone)
```bash
cp .env.example .env
make setup
make up        # requires Docker Desktop running for PostgreSQL
make seed      # generates 50k history + 120 claims and loads DB
make test      # runs pytest (DB constraint tests run when DATABASE_URL is set)
make lint      # ruff check src tests scripts
make run       # http://localhost:8000/docs
make eval      # evaluates baselines vs full system and writes predictions/test_predictions.csv
```

## Results (dev / sealed test vs baselines)
| System | Dev (`n=81`) | Sealed Test (`n=39`) | Rule-ID Acc (`n=39`) |
|---|---|---|---|
| Majority baseline (`approve`) | 45.7% | 41.0% | — |
| Amount-threshold baseline | 43.2% | 35.9% | — |
| **Full system** | **100.0%** | **97.4%** | **97.4%** |

See [docs/evaluation.md](docs/evaluation.md) for confusion matrices and error analysis.

## Schema & index rationale
PostgreSQL schema in `db/schema.sql` (`claims`, `bills`, `decisions`, `audit_log`, `claim_history`) with `uq_bill_dup` functional unique index and justified query indexes in `db/migrations/001_indexes.sql`. See [docs/data_model.md](docs/data_model.md) and `scripts/capture_explain.py`.

## Known limitations
See [docs/known_limitations.md](docs/known_limitations.md).
