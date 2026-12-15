CREATE EXTENSION IF NOT EXISTS vector;

-- OWNER: Member 2. Lean schema. Indexes (beyond PK/UNIQUE) go in database/indexes.sql so before/after plans are provable.
CREATE TABLE IF NOT EXISTS claims (
  claim_id      BIGSERIAL PRIMARY KEY,
  employee_id   TEXT NOT NULL,
  grade         TEXT NOT NULL CHECK (grade ~ '^G[1-9]$'),
  trip_purpose  TEXT,
  trip_start    DATE NOT NULL,
  trip_end      DATE NOT NULL,
  prior_approval_ref TEXT,
  submitted_on  DATE NOT NULL,
  split         TEXT NOT NULL DEFAULT 'dev' CHECK (split IN ('dev','test','prod')),
  CHECK (trip_end >= trip_start)
);

CREATE TABLE IF NOT EXISTS bills (
  bill_id     BIGSERIAL PRIMARY KEY,
  claim_id    BIGINT NOT NULL REFERENCES claims(claim_id),
  vendor      TEXT,
  bill_number TEXT,
  bill_date   DATE,
  amount      NUMERIC(12,2) CHECK (amount IS NULL OR amount >= 0),
  category    TEXT CHECK (category IN ('meal','cab','hotel','train')),
  gst_number  TEXT,
  raw_extract JSONB NOT NULL
);
-- Duplicate enforcement (NULLs are distinct in PG, so incomplete bills never collide; handle in code -> needs_more_info)
CREATE UNIQUE INDEX IF NOT EXISTS uq_bill_dup ON bills (lower(vendor), bill_number, bill_date, amount);

CREATE TABLE IF NOT EXISTS decisions (
  claim_id   BIGINT PRIMARY KEY REFERENCES claims(claim_id),
  decision   TEXT NOT NULL CHECK (decision IN ('approve','reject','needs_more_info')),
  rule_id    TEXT NOT NULL CHECK (rule_id ~ '^R[0-9]{2}$' OR rule_id = 'NONE'),
  reason     TEXT NOT NULL,
  decided_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS audit_log (   -- append-only
  audit_id   BIGSERIAL PRIMARY KEY,
  claim_id   BIGINT NOT NULL REFERENCES claims(claim_id),
  decision   TEXT NOT NULL,
  rule_id    TEXT NOT NULL,
  reason     TEXT NOT NULL,
  model_version TEXT NOT NULL,
  evidence   JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ~50k synthetic past claims. No indexes here on purpose (see migrations/001).
CREATE TABLE IF NOT EXISTS claim_history (
  id          BIGSERIAL PRIMARY KEY,
  employee_id TEXT NOT NULL,
  claim_date  DATE NOT NULL,
  vendor      TEXT NOT NULL,
  bill_number TEXT NOT NULL,
  amount      NUMERIC(12,2) NOT NULL CHECK (amount >= 0),
  category    TEXT NOT NULL CHECK (category IN ('meal','cab','hotel','train'))
);

-- Policy rules as retrievable chunks (RAG): pgvector for semantic search, tsvector for keyword fallback.
-- Rows are written by `python -m ai.retriever index` (Member 1).
CREATE TABLE IF NOT EXISTS policy_chunks (
  rule_id      TEXT PRIMARY KEY CHECK (rule_id ~ '^R[0-9]{2}$' OR rule_id = 'PRECEDENCE'),
  scope        TEXT NOT NULL,
  body         TEXT NOT NULL,
  content_hash TEXT NOT NULL,                 -- re-embed only when the policy text changes
  embed_model  TEXT,
  embedding    vector(768),                   -- nomic-embed-text; NULL when Ollama was unavailable at index time
  tsv          tsvector GENERATED ALWAYS AS (to_tsvector('english', body)) STORED
);
-- No ANN/GIN index on purpose: ~15 rows, a sequential scan is cheaper than any index (see docs/data_model.md).
