-- OWNER: Member 2. Claim checks that run inside the database container.
-- The app container sends one request per step (SELECT * FROM fn(...)); cross-claim rules never loop in Python.

-- submit_bill: store the extracted bill and return the cross-claim facts the policy engine needs (R01, R06).
--   * duplicate (R06): the uq_bill_dup unique index is the enforcement; a conflict is caught and reported, then
--     we look up what it collided with (earlier bill or 50k claim_history row).
--   * daily meal total (R01): SUM per employee per day across reimbursed history + earlier bills that were not
--     rejected, plus this bill. Rejected bills do not use up the cap.
CREATE OR REPLACE FUNCTION submit_bill(
  p_claim_id    BIGINT,
  p_vendor      TEXT,
  p_bill_number TEXT,
  p_bill_date   DATE,
  p_amount      NUMERIC,
  p_category    TEXT,
  p_gst_number  TEXT,
  p_raw_extract JSONB
) RETURNS TABLE (bill_id BIGINT, meal_total_that_day NUMERIC, is_duplicate BOOLEAN, duplicate_of TEXT)
LANGUAGE plpgsql AS $$
DECLARE
  v_employee TEXT;
BEGIN
  SELECT c.employee_id INTO v_employee FROM claims c WHERE c.claim_id = p_claim_id;
  IF v_employee IS NULL THEN
    RAISE EXCEPTION 'claim % does not exist', p_claim_id USING ERRCODE = 'foreign_key_violation';
  END IF;

  is_duplicate := FALSE;
  BEGIN
    INSERT INTO bills (claim_id, vendor, bill_number, bill_date, amount, category, gst_number, raw_extract)
    VALUES (p_claim_id, p_vendor, p_bill_number, p_bill_date, p_amount, p_category, p_gst_number, p_raw_extract)
    RETURNING bills.bill_id INTO bill_id;
  EXCEPTION WHEN unique_violation THEN
    bill_id := NULL;
    is_duplicate := TRUE;
  END;

  IF p_vendor IS NOT NULL AND p_bill_number IS NOT NULL AND p_bill_date IS NOT NULL AND p_amount IS NOT NULL THEN
    SELECT m.ref_id INTO duplicate_of FROM (
      SELECT 'claim #' || b.claim_id::text AS ref_id
      FROM bills b
      WHERE lower(b.vendor) = lower(p_vendor) AND b.bill_number = p_bill_number
        AND b.bill_date = p_bill_date AND b.amount = p_amount AND b.claim_id <> p_claim_id
      UNION ALL
      SELECT 'history #' || h.id::text
      FROM claim_history h
      WHERE lower(h.vendor) = lower(p_vendor) AND h.bill_number = p_bill_number
        AND h.claim_date = p_bill_date AND h.amount = p_amount
    ) m LIMIT 1;
    is_duplicate := is_duplicate OR duplicate_of IS NOT NULL;
  END IF;

  meal_total_that_day := 0;
  IF p_category = 'meal' AND p_bill_date IS NOT NULL THEN
    SELECT COALESCE(SUM(t.amount), 0) INTO meal_total_that_day FROM (
      SELECT h.amount FROM claim_history h
      WHERE h.employee_id = v_employee AND h.claim_date = p_bill_date AND h.category = 'meal'
      UNION ALL
      SELECT b.amount FROM bills b
      JOIN claims c ON c.claim_id = b.claim_id
      LEFT JOIN decisions d ON d.claim_id = b.claim_id
      WHERE c.employee_id = v_employee AND b.bill_date = p_bill_date AND b.category = 'meal'
        AND b.claim_id <> p_claim_id AND d.decision IS DISTINCT FROM 'reject'
    ) t;
    meal_total_that_day := meal_total_that_day + COALESCE(p_amount, 0);
  END IF;

  RETURN NEXT;
END;
$$;

-- record_decision: decision upsert + append-only audit row in ONE function call, so both commit or neither does.
CREATE OR REPLACE FUNCTION record_decision(
  p_claim_id      BIGINT,
  p_decision      TEXT,
  p_rule_id       TEXT,
  p_reason        TEXT,
  p_model_version TEXT,
  p_evidence      JSONB
) RETURNS BIGINT
LANGUAGE plpgsql AS $$
DECLARE
  v_audit_id BIGINT;
BEGIN
  INSERT INTO decisions (claim_id, decision, rule_id, reason)
  VALUES (p_claim_id, p_decision, p_rule_id, p_reason)
  ON CONFLICT (claim_id) DO UPDATE SET
    decision = EXCLUDED.decision, rule_id = EXCLUDED.rule_id,
    reason = EXCLUDED.reason, decided_at = now();

  INSERT INTO audit_log (claim_id, decision, rule_id, reason, model_version, evidence)
  VALUES (p_claim_id, p_decision, p_rule_id, p_reason, p_model_version, p_evidence)
  RETURNING audit_id INTO v_audit_id;
  RETURN v_audit_id;
END;
$$;
