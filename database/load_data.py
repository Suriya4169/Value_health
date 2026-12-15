"""Prepare the database: wait for it, apply schema + functions, generate and COPY-load the 50k claim history.

Idempotent, so it is safe on every app-container start. Run: python -m database.load_data [--force]
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import psycopg

from database.connection import DATABASE_URL, apply_sql, connect, wait_for_db

ROOT = Path(__file__).resolve().parents[1]
HISTORY_PATH = ROOT / "data" / "history.csv"


def load_history(conn: psycopg.Connection, force: bool = False) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM claim_history")
        existing = cur.fetchone()[0]
        if existing > 0 and not force:
            print(f"claim_history already has {existing} rows; skipping (use --force to reload).")
            return existing
        if force and existing > 0:
            cur.execute("TRUNCATE TABLE claim_history RESTART IDENTITY")

        with HISTORY_PATH.open("r", encoding="utf-8") as f:
            with cur.copy(
                "COPY claim_history (employee_id, claim_date, vendor, bill_number, amount, category) "
                "FROM STDIN WITH (FORMAT CSV, HEADER true)"
            ) as copy:
                while chunk := f.read(65536):
                    copy.write(chunk)
    conn.commit()

    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM claim_history")
        total = cur.fetchone()[0]
    print(f"Loaded claim_history: {total} rows total.")
    return total


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply schema and load synthetic history into PostgreSQL.")
    parser.add_argument("--force", action="store_true", help="Truncate and reload claim_history.")
    args = parser.parse_args()

    if not DATABASE_URL:
        print("ERROR: DATABASE_URL is not set in environment or .env", file=sys.stderr)
        raise SystemExit(1)

    wait_for_db()
    apply_sql()  # schema.sql + functions.sql; re-applied so an existing volume picks up new functions
    print("schema + functions applied")
    if not HISTORY_PATH.exists():
        subprocess.run([sys.executable, str(ROOT / "data" / "generate.py")], check=True, cwd=ROOT)
    with connect() as conn:
        load_history(conn, force=args.force)


if __name__ == "__main__":
    main()
