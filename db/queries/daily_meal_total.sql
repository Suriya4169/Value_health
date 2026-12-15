-- Cross-claim rule R01. Parameterised: %(employee_id)s, %(day)s
-- 1) GROUP BY variant (used by PgRepo.cross_claim_facts)
SELECT c.employee_id, b.bill_date, COALESCE(SUM(b.amount), 0) AS day_total
FROM bills b
JOIN claims c USING (claim_id)
WHERE c.employee_id = %(employee_id)s
  AND b.bill_date = %(day)s
  AND b.category = 'meal'
GROUP BY c.employee_id, b.bill_date;

-- 2) Window-function variant (running/daily meal total per employee & date)
SELECT
  c.claim_id,
  c.employee_id,
  b.bill_date,
  b.amount,
  SUM(b.amount) OVER (PARTITION BY c.employee_id, b.bill_date) AS day_total
FROM bills b
JOIN claims c USING (claim_id)
WHERE c.employee_id = %(employee_id)s
  AND b.bill_date = %(day)s
  AND b.category = 'meal';
