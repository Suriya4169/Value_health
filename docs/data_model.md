# Data Model & Index Rationale

## Why PostgreSQL

- **Relational integrity**: `claims` -> `bills` -> `decisions` / `audit_log` enforce foreign keys, regex `CHECK` constraints (`grade ~ '^G[1-9]$'`, `rule_id ~ '^R[0-9]{2}$' OR rule_id = 'NONE'`), and date ordering (`trip_end >= trip_start`).
- **Duplicate prevention**: Unique functional index `uq_bill_dup` on `bills (lower(vendor), bill_number, bill_date, amount)` prevents duplicate bills at the storage layer (while PostgreSQL treats `NULL`s as distinct so incomplete bills do not collide).
- **Atomic decision + audit**: `PgRepo.save_decision` upserts `decisions` and appends to `audit_log` in a single transaction.
- **Flexible raw extract**: `bills.raw_extract` (`JSONB`) preserves the full `ExtractedBill` payload alongside typed query columns.

## Index Rationale (`db/migrations/001_indexes.sql`)

| Index | Target Table | Query Supported |
|---|---|---|
| `idx_bills_claim_date_cat` | `bills (claim_id, bill_date) INCLUDE (amount, category)` | `db/queries/daily_meal_total.sql` (`R01`) |
| `idx_claims_emp_submitted` | `claims (employee_id, submitted_on DESC)` | `db/queries/claims_by_employee_range.sql` |
| `idx_hist_dupcheck` | `claim_history (lower(vendor), bill_number, claim_date, amount)` | `db/queries/duplicate_check.sql` (`R06`) |
| `idx_hist_emp_date` | `claim_history (employee_id, claim_date) INCLUDE (amount, category)` | Employee date-range history lookups |

Run `python scripts/capture_explain.py` against a running PostgreSQL instance (`docker compose up -d db && make seed`) to capture `db/explain/before_*.txt` and `db/explain/after_*.txt` `EXPLAIN (ANALYZE, BUFFERS)` plans.
