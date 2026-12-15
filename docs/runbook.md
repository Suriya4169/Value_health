# Runbook

_Owner: see docs/TEAM_SPLIT.md. Must match the code - delete anything the repo does not contain._

## First run (fresh clone)

```bash
cp .env.example .env
make setup     # .venv with pinned requirements
make up        # PostgreSQL in Docker (db service)
make seed      # 50k history + generated claims, loaded into the database
make test
make run       # API on http://localhost:8000/docs
```

## Configuration (`.env`)

| Variable | Effect |
|---|---|
| `DATABASE_URL` | PostgreSQL DSN. Leave it unset to use the in-memory repository, in which case the DB tests are skipped. |
| `LLM_API_KEY` | Optional. Blank = rules-only (regex extraction). A `gsk_…` key uses Groq; any other key uses an OpenAI-compatible API. |
| `LLM_MODEL`, `LLM_BASE_URL` | Optional overrides for the LLM fallback model and endpoint. |
| `GIT_SHA`, `MODEL_VERSION` | Returned by `GET /version`. |
| `SEED` | Seed for the data generators (default 42). |

## Day-to-day

| Task | Command |
|---|---|
| Lint | `make lint` |
| Tests | `make test` (set `DATABASE_URL` to include the PostgreSQL tests) |
| Evaluate (writes `predictions/test_predictions.csv`) | `make eval` |
| Regenerate + validate the synthetic data | `make data-check` |
| Capture before/after query plans (needs the db running) | `python scripts/capture_explain.py` |
| Run the API and the database in Docker | `docker compose up --build` |

## Troubleshooting

| Symptom | Fix |
|---|---|
| `make setup` fails with "ensurepip is not available" (Ubuntu) | `sudo apt install python3-venv` (or `python3.12-venv`), then run it again. |
| `ModuleNotFoundError: claimchecker` | Run through the Makefile, or set `PYTHONPATH=src`. |
| PostgreSQL tests are skipped | `DATABASE_URL` is not set in the environment. |
| `connection refused` on port 5432 | The db container isn't running: `make up`. |
| Sealed-set integrity test fails | A file in `data/test_sealed/` changed (often CRLF line endings). Restore it from git and never edit it. |
