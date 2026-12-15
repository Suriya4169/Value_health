"""Repository tests: InMemoryRepo contract + PgRepo constraints (skipped if DATABASE_URL unset)."""
from __future__ import annotations

import os
from datetime import date
from decimal import Decimal

import psycopg
import pytest

from claimchecker.db.repo import InMemoryRepo, PgRepo
from claimchecker.schemas import Category, ClaimForm, DecisionResult, ExtractedBill, Verdict

_FORM = ClaimForm(
    employee_id="E901",
    grade="G3",
    trip_start=date(2025, 11, 1),
    trip_end=date(2025, 11, 5),
    submitted_on=date(2025, 11, 6),
)


def test_in_memory_repo_meal_total_and_duplicate():
    repo = InMemoryRepo()
    c1 = repo.insert_claim(_FORM)
    b1 = ExtractedBill(
        vendor="Spice Garden",
        bill_number="INV-MEM-1",
        bill_date=date(2025, 11, 2),
        amount=Decimal("450.00"),
        category=Category.meal,
        gst_number="29ABCDE1234F1Z5",
        total_consistent=True,
    )
    assert repo.insert_bill(c1, b1) is not None

    c2 = repo.insert_claim(_FORM)
    assert repo.insert_bill(c2, b1) is None
    facts_dup = repo.cross_claim_facts(c2, b1)
    assert facts_dup.is_duplicate is True

    b2 = b1.model_copy(update={"bill_number": "INV-MEM-2", "amount": Decimal("400.00")})
    c3 = repo.insert_claim(_FORM)
    assert repo.insert_bill(c3, b2) is not None
    facts_meal = repo.cross_claim_facts(c3, b2)
    assert facts_meal.meal_total_that_day == Decimal("850.00")


@pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="no DB")
def test_pg_repo_constraints_and_atomic_save():
    dsn = os.environ["DATABASE_URL"]
    repo = PgRepo(dsn)
    c1 = repo.insert_claim(_FORM, split="dev")
    b1 = ExtractedBill(
        vendor="PgTest Cafe",
        bill_number=f"PG-{c1}",
        bill_date=date(2025, 11, 2),
        amount=Decimal("450.00"),
        category=Category.meal,
        gst_number="29ABCDE1234F1Z5",
        total_consistent=True,
    )
    assert repo.insert_bill(c1, b1) is not None
    c2 = repo.insert_claim(_FORM, split="dev")
    assert repo.insert_bill(c2, b1) is None

    bad_form = _FORM.model_copy(update={"grade": "INVALID"})
    with pytest.raises(psycopg.errors.CheckViolation):
        repo.insert_claim(bad_form, split="dev")

    res = DecisionResult(decision=Verdict.approve, rule_id="NONE", reason="OK")
    repo.save_decision(c1, res, "rules-v0", {"facts": {}})
    fetched = repo.get_claim(c1)
    assert fetched is not None and fetched["decision"]["rule_id"] == "NONE"
