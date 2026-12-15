"""All SQL the app runs: repository interface, PgRepo (psycopg3, parameterised), InMemoryRepo (tests/dev).

The cross-claim checks themselves run inside PostgreSQL (database/functions.sql: submit_bill, record_decision);
PgRepo just calls them. `python -m database.queries explain` captures EXPLAIN (ANALYZE, BUFFERS) plans for the
main queries before and after database/indexes.sql into database/explain/.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Optional, Protocol

import psycopg
from psycopg.errors import UniqueViolation

from ai.schemas import (
    Category,
    ClaimForm,
    CrossClaimFacts,
    DecisionResult,
    ExtractedBill,
)


# ---- The main queries (also the ones whose plans we capture) ----------------------------------------------------
# MEAL_TOTAL_SQL and DUPLICATE_SQL mirror the SELECTs inside functions.sql submit_bill (EXPLAIN cannot see into a
# PL/pgSQL body, so the standalone versions are what we measure). Keep them in sync.

MEAL_TOTAL_SQL = """
SELECT COALESCE(SUM(t.amount), 0) AS day_total FROM (
  SELECT h.amount FROM claim_history h
  WHERE h.employee_id = %(employee_id)s AND h.claim_date = %(day)s AND h.category = 'meal'
  UNION ALL
  SELECT b.amount FROM bills b
  JOIN claims c ON c.claim_id = b.claim_id
  LEFT JOIN decisions d ON d.claim_id = b.claim_id
  WHERE c.employee_id = %(employee_id)s AND b.bill_date = %(day)s AND b.category = 'meal'
    AND d.decision IS DISTINCT FROM 'reject'
) t
"""

DUPLICATE_SQL = """
SELECT ref_id FROM (
  SELECT 'claim #' || b.claim_id::text AS ref_id FROM bills b
  WHERE lower(b.vendor) = lower(%(vendor)s) AND b.bill_number = %(bill_number)s
    AND b.bill_date = %(bill_date)s AND b.amount = %(amount)s
  UNION ALL
  SELECT 'history #' || h.id::text FROM claim_history h
  WHERE lower(h.vendor) = lower(%(vendor)s) AND h.bill_number = %(bill_number)s
    AND h.claim_date = %(bill_date)s AND h.amount = %(amount)s
) m LIMIT 1
"""

CLAIMS_BY_EMPLOYEE_SQL = """
SELECT c.claim_id, c.employee_id, c.submitted_on, b.vendor, b.category, b.amount,
       d.decision, d.rule_id, d.reason, d.decided_at
FROM claims c
LEFT JOIN bills b USING (claim_id)
LEFT JOIN decisions d USING (claim_id)
WHERE (%(employee_id)s::text IS NULL OR c.employee_id = %(employee_id)s)
  AND (%(start)s::date IS NULL OR c.submitted_on >= %(start)s)
  AND (%(end)s::date IS NULL OR c.submitted_on <= %(end)s)
ORDER BY c.submitted_on DESC, c.claim_id DESC
LIMIT %(limit)s
"""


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

    def submit_bill(self, claim_id: int, bill: ExtractedBill) -> tuple[Optional[int], CrossClaimFacts]:
        """Store the bill and return (bill_id or None if duplicate, cross-claim facts) in one call."""

    def list_claims(
        self, employee_id: Optional[str], start: Optional[date], end: Optional[date], limit: int
    ) -> list[dict]: ...

    def search_policy(
        self, query: str, embedding: Optional[list[float]], k: int, category: Optional[str] = None
    ) -> list[dict]: ...

    def get_policy(self, rule_ids: list[str]) -> list[dict]: ...


def _keyword_score(query: str, body: str) -> float:
    q = set(re.findall(r"[a-z0-9]+", query.lower()))
    return len(q & set(re.findall(r"[a-z0-9]+", body.lower()))) / (len(q) or 1)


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
                b_rejected = self.decisions.get(b_cid, {}).get("decision") == "reject"
                if (
                    b_emp == emp
                    and not b_rejected  # rejected bills do not use up the cap (matches db submit_bill)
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

    def submit_bill(self, claim_id: int, bill: ExtractedBill) -> tuple[Optional[int], CrossClaimFacts]:
        bill_id = self.insert_bill(claim_id, bill)
        facts = self.cross_claim_facts(claim_id, bill)
        if bill_id is None and not facts.is_duplicate:
            facts = facts.model_copy(update={"is_duplicate": True, "duplicate_of": "bills unique index"})
        return bill_id, facts

    def list_claims(
        self, employee_id: Optional[str], start: Optional[date], end: Optional[date], limit: int = 50
    ) -> list[dict]:
        out = []
        for cid in sorted(self.claims, reverse=True):
            form = self.claims[cid]["form"]
            submitted = date.fromisoformat(form["submitted_on"])
            if employee_id and form["employee_id"] != employee_id:
                continue
            if (start and submitted < start) or (end and submitted > end):
                continue
            d = self.decisions.get(cid) or {}
            out.append({"claim_id": cid, "employee_id": form["employee_id"], "submitted_on": form["submitted_on"],
                        "decision": d.get("decision"), "rule_id": d.get("rule_id"), "reason": d.get("reason")})
        return out[:limit]

    def search_policy(
        self, query: str, embedding: Optional[list[float]], k: int, category: Optional[str] = None
    ) -> list[dict]:
        from ai.retriever import load_chunks  # policy text lives with the AI module; imported lazily

        chunks = [c for c in load_chunks() if category is None or c.scope in (category, "All")]
        scored = [(_keyword_score(query, c.body), c) for c in chunks]
        scored.sort(key=lambda t: -t[0])
        return [{"rule_id": c.rule_id, "body": c.body, "method": "keyword", "score": round(sc, 4)}
                for sc, c in scored[:k] if sc > 0]

    def get_policy(self, rule_ids: list[str]) -> list[dict]:
        from ai.retriever import load_chunks

        return [{"rule_id": c.rule_id, "body": c.body} for c in load_chunks() if c.rule_id in rule_ids]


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
        params = {
            "claim_id": claim_id,
            "decision": result.decision.value,
            "rule_id": result.rule_id,
            "reason": result.reason,
            "model_version": model_version,
            "evidence": json.dumps(evidence, default=str),
        }
        # db/functions.sql record_decision: decision upsert + audit row in one statement (one transaction)
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                "SELECT record_decision(%(claim_id)s, %(decision)s, %(rule_id)s, %(reason)s, "
                "%(model_version)s, %(evidence)s::jsonb)",
                params,
            )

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

    def submit_bill(self, claim_id: int, bill: ExtractedBill) -> tuple[Optional[int], CrossClaimFacts]:
        """One round trip to the db container: db/functions.sql submit_bill inserts and checks R01/R06 facts."""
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
        with psycopg.connect(self.dsn) as conn:
            row = conn.execute(
                "SELECT bill_id, meal_total_that_day, is_duplicate, duplicate_of FROM submit_bill("
                "%(claim_id)s, %(vendor)s, %(bill_number)s, %(bill_date)s, %(amount)s, %(category)s, "
                "%(gst_number)s, %(raw_extract)s::jsonb)",
                params,
            ).fetchone()
        facts = CrossClaimFacts(
            meal_total_that_day=Decimal(row[1] or 0),
            is_duplicate=bool(row[2]),
            duplicate_of=row[3] or ("bills unique index" if row[2] else None),
        )
        return (int(row[0]) if row[0] is not None else None), facts

    def list_claims(
        self, employee_id: Optional[str], start: Optional[date], end: Optional[date], limit: int = 50
    ) -> list[dict]:
        sql = CLAIMS_BY_EMPLOYEE_SQL
        params = {"employee_id": employee_id, "start": start, "end": end, "limit": limit}
        with psycopg.connect(self.dsn) as conn:
            cur = conn.execute(sql, params)
            cols = [c.name for c in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]

    def search_policy(
        self, query: str, embedding: Optional[list[float]], k: int, category: Optional[str] = None
    ) -> list[dict]:
        """pgvector cosine search; Postgres full-text search when no query embedding is available.

        `category` restricts candidates to that category's rule + the general ("All") rules - a metadata filter
        in front of the similarity ranking, so a cab bill cannot retrieve the hotel rule.
        """
        with psycopg.connect(self.dsn) as conn:
            if embedding is not None:
                rows = conn.execute(
                    """
                    SELECT rule_id, body, 1 - (embedding <=> %(vec)s::vector) AS score
                    FROM policy_chunks
                    WHERE embedding IS NOT NULL
                      AND (%(cat)s::text IS NULL OR scope IN (%(cat)s, 'All'))
                    ORDER BY embedding <=> %(vec)s::vector LIMIT %(k)s
                    """,
                    {"vec": str(embedding), "k": k, "cat": category},
                ).fetchall()
                if rows:
                    return [{"rule_id": r[0], "body": r[1], "method": "vector", "score": round(float(r[2]), 4)}
                            for r in rows]
            rows = conn.execute(
                """
                SELECT rule_id, body, ts_rank(tsv, q) AS score
                FROM policy_chunks, websearch_to_tsquery('english', %(q)s) q
                WHERE tsv @@ q AND (%(cat)s::text IS NULL OR scope IN (%(cat)s, 'All'))
                ORDER BY score DESC LIMIT %(k)s
                """,
                {"q": " OR ".join(re.findall(r"[a-z0-9]+", query.lower())), "k": k, "cat": category},
            ).fetchall()
        return [{"rule_id": r[0], "body": r[1], "method": "fulltext", "score": round(float(r[2]), 4)} for r in rows]

    def get_policy(self, rule_ids: list[str]) -> list[dict]:
        with psycopg.connect(self.dsn) as conn:
            rows = conn.execute(
                "SELECT rule_id, body FROM policy_chunks WHERE rule_id = ANY(%s) ORDER BY rule_id", (rule_ids,)
            ).fetchall()
        return [{"rule_id": r[0], "body": r[1]} for r in rows]

    def ping(self) -> bool:
        with psycopg.connect(self.dsn, connect_timeout=3) as conn:
            return conn.execute("SELECT 1").fetchone()[0] == 1


# ---- Query plans: python -m database.queries explain ---------------------------------------------------------------

EXPLAIN_DIR = Path(__file__).resolve().parent / "explain"
INDEXES_SQL = Path(__file__).resolve().parent / "indexes.sql"
EXPLAIN_QUERIES = {
    # E001 on 2025-11-10 has planted history rows (data/generate.py), so the meal plan touches real data.
    "daily_meal_total": (MEAL_TOTAL_SQL, {"employee_id": "E001", "day": "2025-11-10"}),
    # The common case: a bill that is NOT a duplicate. A hit can stop a seq scan early (LIMIT 1) and hide the cost.
    "duplicate_check": (DUPLICATE_SQL, {"vendor": "Spice Garden", "bill_number": "INV-NEW-0001",
                                        "bill_date": "2025-11-10", "amount": 450.00}),
    "claims_by_employee_range": (CLAIMS_BY_EMPLOYEE_SQL, {"employee_id": "E001", "start": "2025-01-01",
                                                          "end": "2025-12-31", "limit": 50}),
}


def capture_explain(dsn: str) -> None:
    """Write database/explain/{before,after}_<query>.txt around applying database/indexes.sql."""
    EXPLAIN_DIR.mkdir(parents=True, exist_ok=True)

    def run(conn: psycopg.Connection, prefix: str) -> None:
        conn.execute("ANALYZE")
        for name, (sql, params) in EXPLAIN_QUERIES.items():
            lines = [r[0] for r in conn.execute(f"EXPLAIN (ANALYZE, BUFFERS) {sql}", params).fetchall()]
            out = EXPLAIN_DIR / f"{prefix}_{name}.txt"
            out.write_text("\n".join(lines) + "\n", encoding="utf-8")
            print(f"Wrote {out}")

    index_sql = INDEXES_SQL.read_text(encoding="utf-8")
    with psycopg.connect(dsn, autocommit=True) as conn:
        for name in re.findall(r"CREATE INDEX IF NOT EXISTS (\w+)", index_sql):
            conn.execute(f"DROP INDEX IF EXISTS {name}")  # so "before" really is without them, on every run
        run(conn, "before")
        conn.execute(index_sql)
        run(conn, "after")


if __name__ == "__main__":
    from database.connection import DATABASE_URL

    if sys.argv[1:] != ["explain"] or not DATABASE_URL:
        raise SystemExit("usage: DATABASE_URL=... python -m database.queries explain")
    capture_explain(DATABASE_URL)
