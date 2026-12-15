"""Repository interface, InMemoryRepo (for tests/dev), and PgRepo (psycopg3, parameterised SQL)."""
from __future__ import annotations

import json
from decimal import Decimal
from typing import Optional, Protocol

import psycopg
from psycopg.errors import UniqueViolation

from claimchecker.schemas import (
    Category,
    ClaimForm,
    CrossClaimFacts,
    DecisionResult,
    ExtractedBill,
)


class ClaimRepository(Protocol):
    def insert_claim(self, form: ClaimForm, split: str = "prod") -> int: ...

    def insert_bill(self, claim_id: int, bill: ExtractedBill) -> Optional[int]:
        """Return bill_id, or None if the unique index rejected it as a duplicate."""

    def cross_claim_facts(self, claim_id: int, bill: ExtractedBill) -> CrossClaimFacts:
        """Daily meal total via SQL; duplicate lookup in bills + claim_history."""

    def save_decision(
        self, claim_id: int, result: DecisionResult, model_version: str, evidence: dict
    ) -> None:
        """decisions upsert + audit_log insert in ONE transaction."""

    def get_claim(self, claim_id: int) -> Optional[dict]: ...


class InMemoryRepo:
    """In-memory ClaimRepository for fast unit/API tests and offline evaluation."""

    def __init__(self, history_duplicates: Optional[set[tuple]] = None) -> None:
        self._next_claim_id = 1
        self._next_bill_id = 1
        self.claims: dict[int, dict] = {}
        self.bills: dict[int, dict] = {}
        self.decisions: dict[int, dict] = {}
        self.audit_log: list[dict] = []
        self._bill_keys: dict[tuple, int] = {}
        self._history_dups: set[tuple] = history_duplicates or set()

    @staticmethod
    def _dup_key(bill: ExtractedBill) -> Optional[tuple]:
        if bill.vendor and bill.bill_number and bill.bill_date and bill.amount is not None:
            return (
                bill.vendor.strip().lower(),
                bill.bill_number.strip(),
                bill.bill_date,
                Decimal(bill.amount),
            )
        return None

    def insert_claim(self, form: ClaimForm, split: str = "prod") -> int:
        cid = self._next_claim_id
        self._next_claim_id += 1
        self.claims[cid] = {"claim_id": cid, "form": form.model_dump(mode="json"), "split": split}
        return cid

    def insert_bill(self, claim_id: int, bill: ExtractedBill) -> Optional[int]:
        key = self._dup_key(bill)
        if key is not None and key in self._bill_keys:
            return None
        bid = self._next_bill_id
        self._next_bill_id += 1
        self.bills[bid] = {
            "bill_id": bid,
            "claim_id": claim_id,
            "bill": bill.model_dump(mode="json"),
        }
        if key is not None:
            self._bill_keys[key] = claim_id
        return bid

    def cross_claim_facts(self, claim_id: int, bill: ExtractedBill) -> CrossClaimFacts:
        claim = self.claims[claim_id]["form"]
        emp = claim["employee_id"]

        meal_total = Decimal("0")
        if bill.category == Category.meal and bill.bill_date is not None:
            bill_included = False
            for b in self.bills.values():
                b_cid = b["claim_id"]
                b_emp = self.claims[b_cid]["form"]["employee_id"]
                b_data = b["bill"]
                if (
                    b_emp == emp
                    and b_data.get("category") == Category.meal.value
                    and b_data.get("bill_date") == bill.bill_date.isoformat()
                    and b_data.get("amount") is not None
                ):
                    meal_total += Decimal(str(b_data["amount"]))
                    if b_cid == claim_id:
                        bill_included = True
            if not bill_included and bill.amount is not None:
                meal_total += Decimal(bill.amount)

        is_dup = False
        dup_of: Optional[str] = None
        key = self._dup_key(bill)
        if key is not None:
            prior_cid = self._bill_keys.get(key)
            if prior_cid is not None and prior_cid != claim_id:
                is_dup = True
                dup_of = f"claim #{prior_cid}"
            elif key in self._history_dups:
                is_dup = True
                dup_of = "claim_history"

        return CrossClaimFacts(
            meal_total_that_day=meal_total,
            is_duplicate=is_dup,
            duplicate_of=dup_of,
        )

    def save_decision(
        self, claim_id: int, result: DecisionResult, model_version: str, evidence: dict
    ) -> None:
        self.decisions[claim_id] = {
            "claim_id": claim_id,
            "decision": result.decision.value,
            "rule_id": result.rule_id,
            "reason": result.reason,
        }
        self.audit_log.append(
            {
                "claim_id": claim_id,
                "decision": result.decision.value,
                "rule_id": result.rule_id,
                "reason": result.reason,
                "model_version": model_version,
                "evidence": evidence,
            }
        )

    def get_claim(self, claim_id: int) -> Optional[dict]:
        c = self.claims.get(claim_id)
        if not c:
            return None
        d = self.decisions.get(claim_id)
        return {"claim_id": claim_id, "form": c["form"], "decision": d}


class PgRepo:
    """PostgreSQL ClaimRepository using psycopg3 and parameterised queries."""

    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def insert_claim(self, form: ClaimForm, split: str = "prod") -> int:
        sql = """
            INSERT INTO claims (
                employee_id, grade, trip_purpose, trip_start, trip_end,
                prior_approval_ref, submitted_on, split
            )
            VALUES (%(employee_id)s, %(grade)s, %(trip_purpose)s, %(trip_start)s,
                    %(trip_end)s, %(prior_approval_ref)s, %(submitted_on)s, %(split)s)
            RETURNING claim_id
        """
        params = {
            "employee_id": form.employee_id,
            "grade": form.grade,
            "trip_purpose": form.trip_purpose,
            "trip_start": form.trip_start,
            "trip_end": form.trip_end,
            "prior_approval_ref": form.prior_approval_ref,
            "submitted_on": form.submitted_on,
            "split": split,
        }
        with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                claim_id = cur.fetchone()[0]
            conn.commit()
        return int(claim_id)

    def insert_bill(self, claim_id: int, bill: ExtractedBill) -> Optional[int]:
        sql = """
            INSERT INTO bills (
                claim_id, vendor, bill_number, bill_date, amount,
                category, gst_number, raw_extract
            )
            VALUES (%(claim_id)s, %(vendor)s, %(bill_number)s, %(bill_date)s,
                    %(amount)s, %(category)s, %(gst_number)s, %(raw_extract)s::jsonb)
            RETURNING bill_id
        """
        params = {
            "claim_id": claim_id,
            "vendor": bill.vendor,
            "bill_number": bill.bill_number,
            "bill_date": bill.bill_date,
            "amount": bill.amount,
            "category": bill.category.value if bill.category else None,
            "gst_number": bill.gst_number,
            "raw_extract": json.dumps(bill.model_dump(mode="json")),
        }
        try:
            with psycopg.connect(self.dsn) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, params)
                    bill_id = cur.fetchone()[0]
                conn.commit()
            return int(bill_id)
        except UniqueViolation:
            return None

    def cross_claim_facts(self, claim_id: int, bill: ExtractedBill) -> CrossClaimFacts:
        meal_total = Decimal("0")
        is_dup = False
        dup_of: Optional[str] = None

        with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT employee_id FROM claims WHERE claim_id = %(claim_id)s",
                    {"claim_id": claim_id},
                )
                row = cur.fetchone()
                emp_id = row[0] if row else None

                if emp_id and bill.category == Category.meal and bill.bill_date is not None:
                    cur.execute(
                        """
                        SELECT COALESCE(SUM(b.amount), 0)
                        FROM bills b
                        JOIN claims c USING (claim_id)
                        WHERE c.employee_id = %(employee_id)s
                          AND b.bill_date = %(day)s
                          AND b.category = 'meal'
                        """,
                        {"employee_id": emp_id, "day": bill.bill_date},
                    )
                    meal_total = Decimal(cur.fetchone()[0] or 0)
                    # If this bill was rejected by uq_bill_dup and not inserted, include its amount if needed.
                    cur.execute(
                        "SELECT 1 FROM bills WHERE claim_id = %(claim_id)s",
                        {"claim_id": claim_id},
                    )
                    if cur.fetchone() is None and bill.amount is not None:
                        meal_total += bill.amount

                if bill.vendor and bill.bill_number and bill.bill_date and bill.amount is not None:
                    cur.execute(
                        """
                        SELECT ref_id FROM (
                          SELECT ('claim #' || claim_id::text) AS ref_id
                          FROM bills
                          WHERE lower(vendor) = lower(%(vendor)s)
                            AND bill_number = %(bill_number)s
                            AND bill_date = %(bill_date)s
                            AND amount = %(amount)s
                            AND claim_id <> %(claim_id)s
                          UNION ALL
                          SELECT ('history #' || id::text) AS ref_id
                          FROM claim_history
                          WHERE lower(vendor) = lower(%(vendor)s)
                            AND bill_number = %(bill_number)s
                            AND claim_date = %(bill_date)s
                            AND amount = %(amount)s
                        ) AS matches
                        LIMIT 1
                        """,
                        {
                            "vendor": bill.vendor,
                            "bill_number": bill.bill_number,
                            "bill_date": bill.bill_date,
                            "amount": bill.amount,
                            "claim_id": claim_id,
                        },
                    )
                    dup_row = cur.fetchone()
                    if dup_row:
                        is_dup = True
                        dup_of = str(dup_row[0])

        return CrossClaimFacts(
            meal_total_that_day=meal_total,
            is_duplicate=is_dup,
            duplicate_of=dup_of,
        )

    def save_decision(
        self, claim_id: int, result: DecisionResult, model_version: str, evidence: dict
    ) -> None:
        upsert_decision = """
            INSERT INTO decisions (claim_id, decision, rule_id, reason)
            VALUES (%(claim_id)s, %(decision)s, %(rule_id)s, %(reason)s)
            ON CONFLICT (claim_id) DO UPDATE SET
              decision = EXCLUDED.decision,
              rule_id = EXCLUDED.rule_id,
              reason = EXCLUDED.reason,
              decided_at = now()
        """
        insert_audit = """
            INSERT INTO audit_log (claim_id, decision, rule_id, reason, model_version, evidence)
            VALUES (%(claim_id)s, %(decision)s, %(rule_id)s, %(reason)s, %(model_version)s, %(evidence)s::jsonb)
        """
        params = {
            "claim_id": claim_id,
            "decision": result.decision.value,
            "rule_id": result.rule_id,
            "reason": result.reason,
            "model_version": model_version,
            "evidence": json.dumps(evidence),
        }
        with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(upsert_decision, params)
                cur.execute(insert_audit, params)
            conn.commit()

    def get_claim(self, claim_id: int) -> Optional[dict]:
        sql = """
            SELECT c.claim_id, c.employee_id, c.grade, c.trip_purpose,
                   c.trip_start, c.trip_end, c.prior_approval_ref, c.submitted_on,
                   d.decision, d.rule_id, d.reason, d.decided_at
            FROM claims c
            LEFT JOIN decisions d USING (claim_id)
            WHERE c.claim_id = %(claim_id)s
        """
        with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, {"claim_id": claim_id})
                row = cur.fetchone()
                if not row:
                    return None
                return {
                    "claim_id": row[0],
                    "form": {
                        "employee_id": row[1],
                        "grade": row[2],
                        "trip_purpose": row[3],
                        "trip_start": row[4].isoformat(),
                        "trip_end": row[5].isoformat(),
                        "prior_approval_ref": row[6],
                        "submitted_on": row[7].isoformat(),
                    },
                    "decision": (
                        {
                            "decision": row[8],
                            "rule_id": row[9],
                            "reason": row[10],
                            "decided_at": row[11].isoformat() if row[11] else None,
                        }
                        if row[8]
                        else None
                    ),
                }
