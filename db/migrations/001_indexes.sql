-- Justified indexes for the 3 main queries (apply after capturing db/explain/before_*.txt).
-- 1) Supports daily_meal_total.sql join & filter on bills(claim_id, bill_date, category)
CREATE INDEX IF NOT EXISTS idx_bills_claim_date_cat
  ON bills (claim_id, bill_date)
  INCLUDE (amount, category);

-- 2) Supports claims_by_employee_range.sql filter on claims(employee_id, submitted_on)
CREATE INDEX IF NOT EXISTS idx_claims_emp_submitted
  ON claims (employee_id, submitted_on DESC);

-- 3) Supports duplicate_check.sql lookup on 50k+ claim_history rows
CREATE INDEX IF NOT EXISTS idx_hist_dupcheck
  ON claim_history (lower(vendor), bill_number, claim_date, amount);

-- 4) Supports employee + date range analytics on claim_history
CREATE INDEX IF NOT EXISTS idx_hist_emp_date
  ON claim_history (employee_id, claim_date)
  INCLUDE (amount, category);
