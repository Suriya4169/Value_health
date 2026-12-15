# Team Contributions & Files to Upload (Balanced Full-Stack + AI Split)

Each person owns **~1/3 of the codebase** across **AI**, **Backend/Data**, **Frontend UI**, and **Tests/Docs**.

---

## Person 1 — AI (LLM Fallback & Eval) + DB, History & Sealed Split + Claim Lookup UI

### Scope
- **AI**: Groq/OpenAI-compatible LLM fallback (`llm_extractor.py`), majority & amount-threshold baselines, and evaluation harness (`100%` dev / `97.4%` sealed accuracy).
- **Backend / Data**: PostgreSQL schema, `PgRepo` atomic transactions, 50k history generator & `COPY` loader, `EXPLAIN (ANALYZE, BUFFERS)` index plans, and stratified sealed split + SHA-256 manifest.
- **Frontend UI**: React app shell (`App.tsx`) and `ClaimLookup.tsx` (view claim decisions, rules & audit history).

### Files to Upload / Own
- `src/claimchecker/extract/llm_extractor.py`
- `src/claimchecker/eval/baselines.py`, `src/claimchecker/eval/run_eval.py`, `predictions/test_predictions.csv`
- `db/schema.sql`, `db/queries/*.sql`, `db/migrations/001_indexes.sql`, `db/explain/*.txt`
- `src/claimchecker/db/repo.py`
- `scripts/generate_history.py`, `scripts/load_db.py`, `scripts/capture_explain.py`, `scripts/split_testset.py`
- `data/dev/*`, `data/test_sealed/*`, `data/sealed_manifest.json`
- `frontend/src/App.tsx`, `frontend/src/App.css`, `frontend/src/components/ClaimLookup.tsx`
- `tests/test_db_constraints.py`, `tests/test_sealed_integrity.py`, `docs/data_model.md`, `docs/evaluation.md`

---

## Person 2 — AI (Bill Extraction, Ollama LLM & Claims Gen) + FastAPI + Submit UI

### Scope
- **AI**: Regex/heuristic bill extractor (`pdfplumber` PDF parser + category fixes), local Ollama LLM client & prompts (`ai/llm.py`, `ai/prompts.py`), and 2,000 scaled synthetic claims generator.
- **Backend / API**: FastAPI server (`/`, `/health`, `/version`, `/claims`, `/claims/file` PDF upload, `/claims/{id}`) + config.
- **Frontend UI**: React/Vite setup and `SubmitClaim.tsx` (claim form + PDF/text bill upload).

### Files to Upload / Own
- `src/claimchecker/extract/extractor.py`, `ai/llm.py`, `ai/prompts.py`
- `scripts/generate_claims.py`
- `src/claimchecker/api/main.py`, `src/claimchecker/config.py`
- `frontend/index.html`, `frontend/package.json`, `frontend/package-lock.json`, `frontend/vite.config.ts`, `frontend/tsconfig*.json`, `frontend/src/main.tsx`, `frontend/src/index.css`, `frontend/src/components/SubmitClaim.tsx`
- `tests/test_extraction.py`, `tests/test_llm_extractor.py`, `tests/test_api_smoke.py`, `DATA.md`

---

## Person 3 — AI (Policy Rules, RAG & Boundary Validation) + SQL Functions/Docker + Policy/Streamlit UI

### Scope
- **AI**: Policy v1.0 (`R01`–`R11` + precedence), deterministic rule engine, hybrid `pgvector` + keyword RAG retriever, 38 boundary claims generator, and leakage-check dataset validator.
- **Backend / Infra**: Shared Pydantic contracts (`schemas.py`), PL/pgSQL `submit_bill()` & `record_decision()` functions, monthly `RANGE` partitioning (`002_partitioning.sql`), Docker (`Dockerfile`, `docker-compose.yml`), and GitHub Actions CI.
- **Frontend UI**: React `PolicyRules.tsx` viewer + 3-tab Streamlit dashboard (`frontend/app.py`).

### Files to Upload / Own
- `policy/policy.md`
- `src/claimchecker/schemas.py`, `src/claimchecker/policy/rules.py`, `src/claimchecker/policy/retriever.py`, `src/claimchecker/decide/engine.py`
- `scripts/generate_boundary_claims.py`, `scripts/validate_dataset.py`
- `database/functions.sql`, `db/migrations/002_partitioning.sql`
- `frontend/src/components/PolicyRules.tsx`, `frontend/app.py`
- `Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml`, `Makefile`, `requirements.txt`
- `tests/test_rules.py`, `tests/test_policy_rag.py`, `tests/test_db_functions.py`, `README.md`, `AI_USAGE.md`
