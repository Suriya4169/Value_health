-- Duplicate check against bills (excluding current claim) + claim_history.
-- Parameterised: %(vendor)s, %(bill_number)s, %(bill_date)s, %(amount)s, %(claim_id)s
SELECT source, ref_id FROM (
  SELECT 'bills' AS source, ('claim #' || claim_id::text) AS ref_id
  FROM bills
  WHERE lower(vendor) = lower(%(vendor)s)
    AND bill_number = %(bill_number)s
    AND bill_date = %(bill_date)s
    AND amount = %(amount)s
    AND claim_id <> %(claim_id)s
  UNION ALL
  SELECT 'claim_history' AS source, ('history #' || id::text) AS ref_id
  FROM claim_history
  WHERE lower(vendor) = lower(%(vendor)s)
    AND bill_number = %(bill_number)s
    AND claim_date = %(bill_date)s
    AND amount = %(amount)s
) AS matches
LIMIT 1;
