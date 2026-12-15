-- STRETCH: Declarative monthly RANGE partitioning on claim_history + GIN index on bills.raw_extract.
-- Run after db/schema.sql and scripts/load_db.py.

-- 1) GIN index on raw_extract JSONB for ad-hoc extraction-note / metadata queries
CREATE INDEX IF NOT EXISTS idx_bills_raw_extract_gin
  ON bills USING GIN (raw_extract);

-- 2) Declarative monthly RANGE-partitioned copy of claim_history (for 50M-row scale readiness)
CREATE TABLE IF NOT EXISTS claim_history_part (
  id          BIGINT NOT NULL,
  employee_id TEXT NOT NULL,
  claim_date  DATE NOT NULL,
  vendor      TEXT NOT NULL,
  bill_number TEXT NOT NULL,
  amount      NUMERIC(12,2) NOT NULL CHECK (amount >= 0),
  category    TEXT NOT NULL CHECK (category IN ('meal','cab','hotel','train')),
  PRIMARY KEY (id, claim_date)
) PARTITION BY RANGE (claim_date);

CREATE TABLE IF NOT EXISTS claim_history_2024_h1 PARTITION OF claim_history_part
  FOR VALUES FROM ('2024-01-01') TO ('2024-07-01');

CREATE TABLE IF NOT EXISTS claim_history_2024_h2 PARTITION OF claim_history_part
  FOR VALUES FROM ('2024-07-01') TO ('2025-01-01');

CREATE TABLE IF NOT EXISTS claim_history_2025_h1 PARTITION OF claim_history_part
  FOR VALUES FROM ('2025-01-01') TO ('2025-07-01');

CREATE TABLE IF NOT EXISTS claim_history_2025_h2 PARTITION OF claim_history_part
  FOR VALUES FROM ('2025-07-01') TO ('2026-01-01');

CREATE TABLE IF NOT EXISTS claim_history_default PARTITION OF claim_history_part DEFAULT;

-- Populate idempotently when empty
INSERT INTO claim_history_part (id, employee_id, claim_date, vendor, bill_number, amount, category)
SELECT id, employee_id, claim_date, vendor, bill_number, amount, category
FROM claim_history
ON CONFLICT DO NOTHING;

-- Verify partition pruning with:
-- EXPLAIN (ANALYZE, BUFFERS)
-- SELECT COUNT(*), SUM(amount) FROM claim_history_part
-- WHERE claim_date BETWEEN '2025-11-01' AND '2025-11-30' AND employee_id = 'E001';
