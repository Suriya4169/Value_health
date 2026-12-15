"""database/functions.sql against a real PostgreSQL (skipped when DATABASE_URL is unset)."""
from __future__ import annotations

import os
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest

from database.queries import PgRepo
from ai.schemas import Category, ClaimForm, DecisionResult, ExtractedBill, Verdict

pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="no DB")
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def repo() -> PgRepo:
    dsn = os.environ["DATABASE_URL"]
    with psycopg.connect(dsn) as conn:
        for f in ("database/schema.sql", "database/functions.sql"):
            conn.execute((ROOT / f).read_text(encoding="utf-8"))
    return PgRepo(dsn)


def _form(emp: str) -> ClaimForm:
    return ClaimForm(employee_id=emp, grade="G3", trip_start=date(2031, 3, 1), trip_end=date(2031, 3, 5),
                     submitted_on=date(2031, 3, 6))


def _meal(vendor: str, number: str, amount: str) -> ExtractedBill:
    return ExtractedBill(vendor=vendor, bill_number=number, bill_date=date(2031, 3, 2), amount=Decimal(amount),
                         category=Category.meal, gst_number="29ABCDE1234F1Z5", total_consistent=True)


def test_meal_total_counts_history_and_skips_rejected(repo):
    emp, tag = f"T{uuid.uuid4().hex[:6]}", uuid.uuid4().hex[:8]
    with psycopg.connect(repo.dsn) as conn:
        conn.execute("INSERT INTO claim_history (employee_id, claim_date, vendor, bill_number, amount, category) "
                     "VALUES (%s, '2031-03-02', 'Hist Cafe', %s, 300, 'meal')", (emp, f"H-{tag}"))

    c1 = repo.insert_claim(_form(emp))
    _, f1 = repo.submit_bill(c1, _meal("Cafe A", f"A-{tag}", "200"))
    assert f1.meal_total_that_day == Decimal("500")  # 300 history + 200 this bill
    repo.save_decision(c1, DecisionResult(decision=Verdict.reject, rule_id="R10", reason="t"), "test", {})

    c2 = repo.insert_claim(_form(emp))
    _, f2 = repo.submit_bill(c2, _meal("Cafe B", f"B-{tag}", "400"))
    assert f2.meal_total_that_day == Decimal("700")  # rejected c1 does not use up the cap


def test_duplicate_caught_by_unique_index_and_history(repo):
    tag = uuid.uuid4().hex[:8]
    bill = _meal("Dup Diner", f"D-{tag}", "250")
    c1 = repo.insert_claim(_form("TDUP1"))
    bid1, f1 = repo.submit_bill(c1, bill)
    assert bid1 is not None and f1.is_duplicate is False

    c2 = repo.insert_claim(_form("TDUP2"))  # another employee, same receipt
    bid2, f2 = repo.submit_bill(c2, bill.model_copy(update={"vendor": "DUP DINER"}))
    assert bid2 is None and f2.is_duplicate is True and f2.duplicate_of == f"claim #{c1}"

    with psycopg.connect(repo.dsn) as conn:
        conn.execute("INSERT INTO claim_history (employee_id, claim_date, vendor, bill_number, amount, category) "
                     "VALUES ('E999', '2031-03-02', 'Old Inn', %s, 900, 'meal')", (f"O-{tag}",))
    c3 = repo.insert_claim(_form("TDUP3"))
    _, f3 = repo.submit_bill(c3, _meal("Old Inn", f"O-{tag}", "900"))
    assert f3.is_duplicate is True and f3.duplicate_of.startswith("history #")


def test_record_decision_is_atomic(repo):
    cid = repo.insert_claim(_form("TATOM"))
    with pytest.raises(psycopg.errors.CheckViolation):
        repo.save_decision(cid, DecisionResult.model_construct(decision=Verdict.approve, rule_id="BAD", reason="x"),
                           "test", {})
    with psycopg.connect(repo.dsn) as conn:
        n = conn.execute("SELECT count(*) FROM audit_log WHERE claim_id = %s", (cid,)).fetchone()[0]
    assert n == 0  # decision insert failed, so the audit row rolled back with it
