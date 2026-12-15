# Data Model & Index Rationale

## Why PostgreSQL

- **Relational integrity**: `claims` -> `bills` -> `decisions` / `audit_log` enforce foreign keys, regex `CHECK` constraints (`grade ~ '^G[1-9]$'`, `rule_id ~ '^R[0-9]{2}$' OR rule_id = 'NONE'`), and date ordering (`trip_end >= trip_start`).
- **Duplicate prevention**: Unique functional index `uq_bill_dup` on `bills (lower(vendor), bill_number, bill_date, amount)` prevents duplicate bills at the storage layer (while PostgreSQL treats `NULL`s as distinct so incomplete bills do not collide).
- **Atomic decision + audit**: `PgRepo.save_decision` upserts `decisions` and appends to `audit_log` in a single transaction.
- **Flexible raw extract**: `bills.raw_extract` (`JSONB`) preserves the full `ExtractedBill` payload alongside typed query columns.

## Index Rationale (`database/indexes.sql`)

| Index | Target Table | Query Supported |
|---|---|---|
| `idx_bills_claim_date_cat` | `bills (claim_id, bill_date) INCLUDE (amount, category)` | `MEAL_TOTAL_SQL` in `database/queries.py` (`R01`) |
| `idx_claims_emp_submitted` | `claims (employee_id, submitted_on DESC)` | `CLAIMS_BY_EMPLOYEE_SQL` in `database/queries.py` |
| `idx_hist_dupcheck` | `claim_history (lower(vendor), bill_number, claim_date, amount)` | `DUPLICATE_SQL` in `database/queries.py` (`R06`) |
| `idx_hist_emp_date` | `claim_history (employee_id, claim_date) INCLUDE (amount, category)` | Employee date-range history lookups |

Run `make explain` (`python -m database.queries explain`) against a running database (`docker compose up -d db && make seed`). It drops the indexes in `database/indexes.sql`, captures `EXPLAIN (ANALYZE, BUFFERS)` into `database/explain/before_*.txt`, re-creates them, and captures `after_*.txt`. The measured queries are the standalone versions of what `submit_bill()` and `GET /claims` run.

### Measured plans (`database/explain/`, 50,004 history rows, PostgreSQL 16)

| Query | Before | After | Plan change |
|---|---|---|---|
| Daily meal total (R01, part of `submit_bill`) | 3.15 ms | 0.065 ms | Seq Scan on `claim_history` → Index Only Scan `idx_hist_emp_date` |
| Duplicate check, non-duplicate bill (R06, part of `submit_bill`) | 2.56 ms | 0.043 ms | Seq Scan on `claim_history` → Index Scan `idx_hist_dupcheck` |
| Claims by employee + date range (`GET /claims`) | 0.037 ms | 0.024 ms | Seq Scan on `claims` both times |

For the duplicate check we measure a bill that is not a duplicate, which is the common case. A hit can stop the sequential scan early because of `LIMIT 1` and hide the cost.

Honest gap: `idx_claims_emp_submitted` and `idx_bills_claim_date_cat` are **not used yet**. `claims`/`bills` hold only the claims submitted so far (tens of rows), so the planner correctly prefers a sequential scan. They pay off once `claims` grows. Until a plan shows them being used, treat them as unproven. These plans were captured on a local PostgreSQL 16 against the same schema; re-run `make explain` inside the db container to refresh them.

## Database-side claim checks (`database/functions.sql`)

The app container never loops over rows in Python for cross-claim rules. It calls two functions in the db container:

| Function | What it does | Policy |
|---|---|---|
| `submit_bill(claim_id, vendor, bill_number, bill_date, amount, category, gst, raw_extract)` | Inserts the bill. A `unique_violation` from `uq_bill_dup` is caught and reported as a duplicate. It then looks up what the bill collided with (`bills`, or the 50k `claim_history` rows, across all employees). It also computes the employee's meal total for that day: reimbursed history + earlier bills that were **not rejected** + this bill. Returns `(bill_id, meal_total_that_day, is_duplicate, duplicate_of)`. | R06, R01 |
| `record_decision(claim_id, decision, rule_id, reason, model_version, evidence)` | Upserts `decisions` and appends to `audit_log` in one statement. If the decision violates a CHECK, the audit row rolls back with it (`tests/test_db_functions.py::test_record_decision_is_atomic`). | Audit |

Rejected bills do not count toward the daily meal cap, because an employee shouldn't lose the rest of their allowance to a bill that was never paid. `InMemoryRepo` uses the same rule.

## Policy retrieval table (`policy_chunks` in `database/schema.sql`)

`policy_chunks(rule_id PK, scope, body, content_hash, embed_model, embedding vector(768), tsv tsvector GENERATED)`. There's one row per rule in `policy/policy.md` plus the precedence section, written by `python -m ai.retriever index`. Rows are re-embedded only when `content_hash` changes.

- **No HNSW/IVFFlat or GIN index, on purpose.** The table has 12 rows, so a sequential scan over 12 vectors is cheaper than any index lookup, and an unused index would count against us. We'd add `HNSW (embedding vector_cosine_ops)` if the corpus grew to thousands of chunks (e.g. multiple policies or FAQs).
- **Category filter before similarity.** Search runs `WHERE scope IN (<bill category>, 'All') ORDER BY embedding <=> query`. On the dev set this filter is what makes vector retrieval beat keyword search (see `docs/evaluation.md`, retrieval section).
