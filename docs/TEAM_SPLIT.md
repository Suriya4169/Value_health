# Team split (3 members, equal weight)

Replace M1/M2/M3 with names + GitHub handles (also in .github/CODEOWNERS).
Rule: you own your area end-to-end: code + tests + your docs section + your AI_USAGE entry. Every member must be able to explain/debug their own code in the interview.

## M1 — Data layer owner  (the database is the product)
| Deliverable | Files |
|---|---|
| Schema, constraints, JSONB raw extract, FK/CHECKs | db/schema.sql |
| docker-compose Postgres, one-command DB up | docker-compose.yml |
| 50k seeded history generator + loader | scripts/generate_history.py, scripts/load_db.py |
| Cross-claim SQL: daily meal total (GROUP BY + window fn) | db/queries/ |
| Duplicate-bill unique index + explicit conflict handling | schema.sql, db/repo.py |
| Decision + audit in ONE transaction | db/repo.py `save_decision` |
| Indexes with BEFORE/AFTER EXPLAIN ANALYZE | db/migrations/001, db/explain/ |
| STRETCH: month-range partitioning with pruning; GIN on JSONB | db/migrations/002 |
| Kickoff data-layer change (new field/query) | db/migrations/003 |
| Tests + docs | tests/test_db_constraints.py, docs/data_model.md, DATA.md (history), runbook (DB part) |

## M2 — Claims data, extraction & evaluation owner  (the numbers are the score: 35%+20%)
| Deliverable | Files |
|---|---|
| 100+ synthetic claims (bill text/PDF + form), messy cases | scripts/generate_claims.py |
| Hand-labelled dev set; **sealed test set >=30, committed FIRST** with seed + sha256 manifest | scripts/split_testset.py, data/ |
| Bill extraction (regex baseline -> LLM-assisted), never crashes on mess | src/claimchecker/extract/ |
| Baselines (majority, amount-threshold) + eval harness + predictions file | src/claimchecker/eval/, predictions/ |
| Error analysis (buckets, why it fails) | docs/evaluation.md |
| Kickoff new-rule claims: write claims exercising R12-R14, re-evaluate | data/ |
| Tests + docs | tests/test_extraction.py, tests/test_sealed_integrity.py, DATA.md (claims) |

## M3 — Policy, decision engine & serving owner  (the product)
| Deliverable | Files |
|---|---|
| 2-page numbered policy (v1 by 11:00!), + kickoff rules R12-R14 | policy/policy.md |
| Pure rule functions + precedence + one-line reasons | src/claimchecker/policy/rules.py, decide/engine.py |
| RAG step: retrieve rules (keyword -> FTS/pgvector stretch) + optional LLM reason wording | policy/retriever.py |
| FastAPI: POST /claims, GET /claims/{id}, /health, /version (SHA + model version), OpenAPI | api/main.py |
| Config/secrets hygiene, input validation, logging, clear errors | config.py, .env.example |
| Tests: rule tests + API smoke; CI; Dockerfile; deploy (stretch) | tests/, .github/, Dockerfile |
| Docs: architecture, API reference, known limitations; README assembly; AI_USAGE.md compile | docs/ |

Balance check: M1 = DB depth + plans; M2 = data + eval + extraction; M3 = rules + API + DevOps/docs. Each ~1/3 of the repo and of the score areas.

## Hand-off contracts (so nobody blocks)
1. `src/claimchecker/schemas.py` = shared contract. Frozen at 11:00. Change = PR approved by all 3.
2. `ClaimRepository` in db/repo.py = M1's interface. M3 develops against a fake in-memory repo in tests until PgRepo lands.
3. `extract_bill(text) -> ExtractedBill` = M2's interface. M3 builds rules from hand-made `ExtractedBill` objects.
4. policy/policy.md rule IDs are stable. M3 publishes v1 by 11:00; M2 labels against it; late changes bump version and relabel dev only (never test).
5. Labels come from humans reading the policy, never from running the system.

## Day timeline (adjust to your kickoff)
| Time | M1 | M2 | M3 |
|---|---|---|---|
| 10:15 | Create repo from template, push this skeleton, all 3 clone | | |
| 10:15-11:00 | Schema v1 + compose up | Generator design, claim templates | Policy v1 + schemas.py freeze |
| 11:00-13:00 | History seed + load; duplicate index; meal-total SQL | 100+ claims, labels, **split + seal commit** | Rule functions + tests; API skeleton |
| 13:00-15:00 | Capture BEFORE plans, add indexes, AFTER plans; PgRepo | Extraction baseline; baselines; eval harness | Engine wiring; POST /claims; swap fake repo for PgRepo |
| Kickoff drop (new rules + data-layer change) | 003 migration | New claims for R12-R14 | Add rules + tests, update policy |
| 15:00-17:00 | Partitioning/GIN stretch; transaction tests | Final eval on dev + test, error analysis, predictions file | Dockerfile, CI green, deploy attempt |
| 17:00-17:45 | Docs + plans polished | Evaluation doc | README, AI_USAGE, fresh-clone dry run (someone else's laptop) |
| 17:45 | **Merge freeze. Final fresh-clone test. Last commit before 18:00.** | | |

## Git workflow (remote)
- `main` is protected: PR + 1 review (CODEOWNER) + CI green. Small PRs, merge often (hourly).
- Branch names: `m1/<topic>`, `m2/<topic>`, `m3/<topic>`. Rebase on main before PR.
- Commit from your OWN GitHub account, with meaningful messages. Judges read the history.
- Sealed test set: only M2 commits it, once, before any tuning. CI test checks the hash. Nobody tunes on it.
- Never commit `.env` or large files (history.csv is regenerated by script).
- Shared contract/schema changes: post in team chat first.
- 15-min stand-up at 12:00, 14:00, 16:00 (call or chat): blocked? contract changes? what merges next?
- 17:45: no new features. Only docs/fixes.

## Shared duties (everyone)
- Add at least one entry to AI_USAGE.md (where the agent was wrong + how you caught it).
- Keep your docs section true to the code.
- Review each other's PRs (learn the full system for interviews).
