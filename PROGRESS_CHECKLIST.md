# Expense Claim Checker — Progress Checklist

Repo: `https://github.com/Suriya4169/dummy_health` (`main`)

## Completed

### Phase 1 — Policy & Contracts
- [x] Finalised Policy v1.0 (`R01`–`R11`, `R12`–`R14` reserved) and precedence order in `policy/policy.md`
- [x] Confirmed & updated Pydantic contracts in `src/claimchecker/schemas.py` (added `has_restricted_items` for `R10`)

### Phase 2 — Database Foundation & History
- [x] Verified `db/schema.sql` and `docker-compose.yml`
- [x] Implemented seeded history generator (`scripts/generate_history.py`) with `--rows` flag (`50,000` default / `500,000` optional), employee spending habits, weekday seasonality, vendor skew, and planted cap-hugging/near-duplicate patterns
- [x] Implemented idempotent PostgreSQL `COPY` loader (`scripts/load_db.py`)

### Phase 3 — Claims Data, Scaling, Labelling & Sealed Set
- [x] Created initial 120-claim split (`data/dev/` `n=81`, `data/test_sealed/` `n=39`) and SHA-256 manifest (`data/sealed_manifest.json`)
- [x] Enabled sealed-set integrity test (`tests/test_sealed_integrity.py`) and enforced LF line endings via `.gitattributes`
- [x] Built boundary-test generator (`scripts/generate_boundary_claims.py`, 38 `under`/`at`/`over` claims for `R01`–`R11`)
- [x] Scaled synthetic claims generator (`scripts/generate_claims.py`, 2,000 claims in `data/generated/`, 45 fake vendors/category, 4 layouts/category, Indian formats, ~15% OCR noise, `by_construction` labels)
- [x] Built data
set validator (`scripts/validate_dataset.py`, `make data-check`) — verified class balance (`40.5% / 32.6% / 26.9%`), 0 leakage vs `data/test_sealed/`, and exported 300-claim (15%) human review sample (`data/generated/human_review_sample.csv`)

### Phase 4 — Rules, Retriever & Decision Engine
- [x] Implemented pure deterministic rules `R01`–`R11` (`src/claimchecker/policy/rules.py`)
- [x] Implemented category-to-rule retriever (`src/claimchecker/policy/retriever.py`)
- [x] Implemented precedence-ordered decision engine (`src/claimchecker/decide/engine.py`)
- [x] Added unit tests for all rules, boundaries, and precedence (`tests/test_rules.py`)

### Phase 5 — Bill Extraction
- [x] Implemented non-raising regex/heuristic extractor + `pdfplumber` PDF helper (`src/claimchecker/extract/extractor.py`)
- [x] Implemented optional `LLM_API_KEY` fallback (`src/claimchecker/extract/llm_extractor.py`)
- [x] Added messy-input extraction tests (`tests/test_extraction.py`)

### Phase 6 & 7 — Repository, SQL Queries & Index Migration
- [x] Implemented parameterised SQL queries (`db/queries/daily_meal_total.sql`, `duplicate_check.sql`, `claims_by_employee_range.sql`)
- [x] Implemented `PgRepo` (`psycopg3`, `UniqueViolation` handling, atomic `decisions` + `audit_log` transaction) and `InMemoryRepo` (`src/claimchecker/db/repo.py`)
- [x] Added repository & DB constraint tests (`tests/test_db_constraints.py`)
- [x] Added justified indexes (`db/migrations/001_indexes.sql`) and `EXPLAIN (ANALYZE, BUFFERS)` capture script (`scripts/capture_explain.py`)

### Phase 8 — FastAPI Service, Lint & Tests
- [x] Implemented `POST /claims`, `GET /claims/{id}`, `GET /health`, `GET /version` (`src/claimchecker/api/main.py`)
- [x] Added API smoke tests (`tests/test_api_smoke.py`) and verified live server + PDF extraction
- [x] Verified `ruff check src tests scripts` (`All checks passed!`) and `pytest -q` (`23 passed, 1 skipped`)

### Phase 9 — Evaluation & Error Analysis
- [x] Implemented majority-class and amount-threshold baselines (`src/claimchecker/eval/baselines.py`)
- [x] Implemented evaluation harness (`src/claimchecker/eval/run_eval.py`) and generated `predictions/test_predictions.csv`
- [x] Documented results & error analysis in `docs/evaluation.md` (Dev: `100.0%`, Sealed Test: `97.4%` vs `41.0%` majority / `35.9%` amount-threshold)

### Phase 11 (Stretch SQL) & Phase 12 Docs / GitHub Push
- [x] Added `db/migrations/002_partitioning.sql` (RANGE partitioning + GIN index on `raw_extract`)
- [x] Completed `AI_USAGE.md` with 3 real session catches
- [x] Updated `README.md`, `DATA.md`, `docs/data_model.md`, `docs/known_limitations.md`, `Makefile`, `.gitignore`, and `.gitattributes`
- [x] Pushed to `https://github.com/Suriya4169/dummy_health` (`main`)

---

## Remaining Manual / Runtime Steps

### Live PostgreSQL & Query Plans (Verified on Docker `postgres:16`)
- [x] Copied `.env.example` to `.env` (gitignored) and started `postgres:16` via `docker compose up -d db --wait`
- [x] Loaded 50,000 history rows via `scripts/load_db.py` (`COPY`)
- [x] Captured `db/explain/before_*.txt` and `after_*.txt` via `scripts/capture_explain.py`
- [x] Ran `pytest -q` with live `DATABASE_URL`: **24 passed, 0 skipped**

### Human Review, GitHub UI & Kickoff
- [ ] Hand-verify a sample of `data/generated/human_review_sample.csv`
- [ ] Enable `main` branch protection in GitHub UI (`Settings > Branches`)
- [ ] **Phase 10 (when kickoff rules announced)**: Add `R12`–`R14` and `db/migrations/003_kickoff_change.sql`
