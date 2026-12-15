# Team split

Replace the member names with real names + GitHub handles (also in `.github/CODEOWNERS`). Each member owns their folders end to end: code, tests, their docs section, and one `AI_USAGE.md` entry. In the interview each member must be able to explain, change or debug their own folders.

## Member 1 — AI/ML Developer · `ai/`

The core intelligence: a Python module that accepts a bill and claim details and returns a decision, rule number and explanation (`ai.decision_engine.review_claim`).

| File | What it does |
|---|---|
| `ai/extractor.py` | Bill text extraction: regex/heuristics + local-LLM extraction (vendor, date, amount, category, GSTIN, time, nights, class, restricted items), validated against the bill text; `hybrid` mode; PDF text helper |
| `ai/retriever.py` | RAG over `policy/policy.md`: chunking, embedding/indexing (`python -m ai.retriever index`), category-scoped retrieval |
| `ai/decision_engine.py` | Rules R01–R11, precedence, missing/ambiguous handling (`needs_more_info`), policy citations, LLM explanation, `review_claim()` |
| `ai/prompts.py` | Every prompt and JSON schema sent to the LLM |
| `ai/schemas.py` | Shared pydantic contracts (`ClaimForm`, `ExtractedBill`, `CrossClaimFacts`, `DecisionResult`) |
| `ai/llm.py` | Ollama client (generate JSON/text, embed) + LLM settings |
| `policy/policy.md` | The policy; kickoff rules go in as R12–R14 |
| tests | `tests/test_rules.py`, `tests/test_extraction.py`, `tests/test_llm_extractor.py`, `tests/test_policy_rag.py` |

## Member 2 — Data and Database Engineer · `database/`, `data/`

A working database with 50,000 records, SQL validation functions, and documented performance evidence.

| File | What it does |
|---|---|
| `database/schema.sql` | Claims, bills, decisions, audit_log, claim_history, policy_chunks; keys, CHECKs, `uq_bill_dup` |
| `database/functions.sql` | `submit_bill()` (duplicate via unique index + daily meal total in SQL), `record_decision()` (decision + audit, one transaction) |
| `database/indexes.sql` | Indexes for the main queries; `partitioning.sql` (stretch), `kickoff_change.sql` (kickoff data-layer change) |
| `database/load_data.py` | Wait for db, apply schema + functions, COPY-load the 50k history |
| `database/queries.py` | All SQL the app runs (`PgRepo`, `InMemoryRepo`) + `python -m database.queries explain` (before/after plans → `database/explain/`) |
| `database/connection.py` | DSN, connect, wait-for-db, apply SQL |
| `data/generate.py` | Seeded 50k claim history (+ `generate_claims.py`, `generate_boundary_claims.py` for messy/boundary claims) |
| `data/split.py` | Seeded split, sealed test set + SHA-256 manifest (`data/validate.py`: leakage check) |
| `DATA.md` | Data card |
| tests | `tests/test_db_constraints.py`, `tests/test_db_functions.py`, `tests/test_sealed_integrity.py` |

## Member 3 — Full-Stack and Evaluation Developer · `backend/`, `frontend/`, `evaluation/`

A complete running application with evaluation results and a reproducible repository.

| File | What it does |
|---|---|
| `backend/main.py` | FastAPI app, `/health`, `/ready`, `/version` |
| `backend/routes.py` | `/claims`, `/claims/file`, `/claims/{id}`, `/policy`, `/policy/search`; integrates `ai.review_claim` with the database functions |
| `frontend/app.py` | Streamlit UI: check a claim (examples, upload), history, policy & retrieval |
| `evaluation/baseline.py` | Majority-class and amount-threshold baselines |
| `evaluation/evaluate.py` | Accuracy vs baselines, messy-claim robustness, retrieval recall, `predictions/test_predictions.csv` |
| `Dockerfile`, `docker-compose.yml`, `docker/start.sh`, `Makefile`, `.github/` | Two-container setup, one-command run, CI |
| `README.md`, `docs/` | Documentation and final submission |
| tests | `tests/test_api.py` |

## Hand-off contracts (so nobody blocks)

1. `ai/schemas.py` is the shared contract. Any change goes in a PR approved by all 3.
2. `ClaimRepository` in `database/queries.py` is Member 2's interface: `insert_claim`, `submit_bill`, `save_decision`, `list_claims`, `get_claim`, `search_policy`, `get_policy`. `InMemoryRepo` implements the same interface, so Members 1 and 3 can work without a database.
3. `ai.decision_engine.review_claim(form, bill_text, facts_for, policy_store)` is Member 1's interface. `facts_for(bill)` is how the backend passes Member 2's `submit_bill` in.
4. Labels come from humans reading the policy, never from running the system. The sealed test set is never used for tuning (`--dev-only` while iterating).

## Commits

Every member commits their own folders from their own GitHub account, e.g. Member 1 runs `git add ai/ policy/ tests/test_rules.py …`. Use small PRs and merge often. Never commit `.env` or `data/history.csv`.
