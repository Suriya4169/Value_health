"""Idempotent loader for data/history.csv (COPY) and claims into PostgreSQL."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv()

HISTORY_PATH = Path("data/history.csv")
SCHEMA_PATH = Path("db/schema.sql")


def ensure_schema(conn: psycopg.Connection) -> None:
    if SCHEMA_PATH.exists():
        sql = SCHEMA_PATH.read_text(encoding="utf-8")
        with conn.cursor() as cur:
            cur.execute(sql)
        conn.commit()


def load_history(conn: psycopg.Connection, force: bool = False) -> int:
    if not HISTORY_PATH.exists():
        print(f"Skipping history load: {HISTORY_PATH} not found.")
        return 0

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
    parser = argparse.ArgumentParser(description="Load synthetic history into PostgreSQL.")
    parser.add_argument("--force", action="store_true", help="Truncate and reload claim_history.")
    args = parser.parse_args()

    dsn = os.getenv("DATABASE_URL", "").strip()
    if not dsn:
        print("ERROR: DATABASE_URL is not set in environment or .env", file=sys.stderr)
        raise SystemExit(1)

    with psycopg.connect(dsn) as conn:
        ensure_schema(conn)
        load_history(conn, force=args.force)


if __name__ == "__main__":
    main()
