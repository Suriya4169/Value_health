"""Database connection settings and helpers. Everything that talks to PostgreSQL gets its DSN from here."""
from __future__ import annotations

import os
import time
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
DB_DIR = Path(__file__).resolve().parent
# Applied in this order at db-container init and again by load_data.py (all idempotent).
SQL_FILES = [DB_DIR / "schema.sql", DB_DIR / "functions.sql"]


def connect(dsn: str = "", **kwargs) -> psycopg.Connection:
    dsn = dsn or DATABASE_URL
    if not dsn:
        raise RuntimeError("DATABASE_URL is not set (see .env.example)")
    return psycopg.connect(dsn, **kwargs)


def wait_for_db(dsn: str = "", attempts: int = 30, delay: float = 2.0) -> None:
    """Block until the db container accepts connections (it starts before the app is ready to use it)."""
    for i in range(attempts):
        try:
            with connect(dsn, connect_timeout=3) as conn:
                conn.execute("SELECT 1")
            return
        except psycopg.OperationalError:
            print(f"waiting for database ({i + 1}/{attempts})...")
            time.sleep(delay)
    raise SystemExit("database not reachable")


def apply_sql(dsn: str = "", files: list[Path] = SQL_FILES) -> None:
    with connect(dsn) as conn:
        for f in files:
            conn.execute(f.read_text(encoding="utf-8"))
        conn.commit()


def ping(dsn: str = "") -> bool:
    with connect(dsn, connect_timeout=3) as conn:
        return conn.execute("SELECT 1").fetchone()[0] == 1
