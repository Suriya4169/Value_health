"""Capture BEFORE and AFTER EXPLAIN (ANALYZE, BUFFERS) plans for the 3 main queries."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv()

EXPLAIN_DIR = Path("db/explain")
MIGRATION_001 = Path("db/migrations/001_indexes.sql")

QUERIES = {
    "daily_meal_total": (
        """
        SELECT c.employee_id, b.bill_date, COALESCE(SUM(b.amount), 0) AS day_total
        FROM bills b
        JOIN claims c USING (claim_id)
        WHERE c.employee_id = %(employee_id)s
          AND b.bill_date = %(day)s
          AND b.category = 'meal'
        GROUP BY c.employee_id, b.bill_date
        """,
        {"employee_id": "E001", "day": "2025-11-10"},
    ),
    "duplicate_check": (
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
            "vendor": "Spice Garden",
            "bill_number": "INV-HIST-1001",
            "bill_date": "2025-11-10",
            "amount": 450.00,
            "claim_id": -1,
        },
    ),
    "claims_by_employee_range": (
        """
        SELECT c.claim_id, c.employee_id, c.submitted_on, b.amount, d.decision
        FROM claims c
        LEFT JOIN bills b USING (claim_id)
        LEFT JOIN decisions d USING (claim_id)
        WHERE c.employee_id = %(employee_id)s
          AND c.submitted_on BETWEEN %(start_date)s AND %(end_date)s
        ORDER BY c.submitted_on DESC, c.claim_id DESC
        """,
        {"employee_id": "E001", "start_date": "2025-01-01", "end_date": "2025-12-31"},
    ),
}


def _run_explains(conn: psycopg.Connection, prefix: str) -> None:
    EXPLAIN_DIR.mkdir(parents=True, exist_ok=True)
    with conn.cursor() as cur:
        for name, (sql, params) in QUERIES.items():
            cur.execute(f"EXPLAIN (ANALYZE, BUFFERS) {sql}", params)
            lines = [row[0] for row in cur.fetchall()]
            out = EXPLAIN_DIR / f"{prefix}_{name}.txt"
            out.write_text("\n".join(lines) + "\n", encoding="utf-8")
            print(f"Wrote {out}")


def main() -> None:
    dsn = os.getenv("DATABASE_URL", "").strip()
    if not dsn:
        print("ERROR: DATABASE_URL is not set", file=sys.stderr)
        raise SystemExit(1)

    with psycopg.connect(dsn) as conn:
        _run_explains(conn, "before")
        with conn.cursor() as cur:
            cur.execute(MIGRATION_001.read_text(encoding="utf-8"))
        conn.commit()
        _run_explains(conn, "after")


if __name__ == "__main__":
    main()
