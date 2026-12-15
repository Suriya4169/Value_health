-- Claims by employee and date range.
-- Parameterised: %(employee_id)s, %(start_date)s, %(end_date)s
SELECT
  c.claim_id,
  c.employee_id,
  c.grade,
  c.submitted_on,
  b.bill_date,
  b.category,
  b.amount,
  d.decision,
  d.rule_id
FROM claims c
LEFT JOIN bills b USING (claim_id)
LEFT JOIN decisions d USING (claim_id)
WHERE c.employee_id = %(employee_id)s
  AND c.submitted_on BETWEEN %(start_date)s AND %(end_date)s
ORDER BY c.submitted_on DESC, c.claim_id DESC;
