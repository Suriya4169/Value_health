"""Unit tests for all policy rules (violation, boundary, and pass cases) + precedence."""
from __future__ import annotations

from datetime import date, time
from decimal import Decimal

from claimchecker.decide.engine import decide
from claimchecker.policy.retriever import retrieve_rules
from claimchecker.schemas import Category, ClaimForm, CrossClaimFacts, ExtractedBill, Verdict

BASE_FORM = ClaimForm(
    employee_id="E001",
    grade="G3",
    trip_purpose="Client visit",
    trip_start=date(2025, 11, 1),
    trip_end=date(2025, 11, 5),
    submitted_on=date(2025, 11, 10),
)


def _valid_bill(**overrides) -> ExtractedBill:
    data = dict(
        vendor="Spice Garden",
        bill_number="INV-101",
        bill_date=date(2025, 11, 2),
        bill_time=time(13, 30),
        amount=Decimal("450.00"),
        category=Category.meal,
        gst_number="29ABCDE1234F1Z5",
        total_consistent=True,
    )
    data.update(overrides)
    return ExtractedBill(**data)


def test_approve_clean_meal():
    bill = _valid_bill()
    res = decide(BASE_FORM, bill, CrossClaimFacts(meal_total_that_day=Decimal("450.00")))
    assert res.decision == Verdict.approve
    assert res.rule_id == "NONE"


def test_r01_meal_cap_boundary_and_reject():
    bill = _valid_bill(amount=Decimal("800.00"))
    ok = decide(BASE_FORM, bill, CrossClaimFacts(meal_total_that_day=Decimal("800.00")))
    assert ok.decision == Verdict.approve

    over = decide(BASE_FORM, bill, CrossClaimFacts(meal_total_that_day=Decimal("800.01")))
    assert over.decision == Verdict.reject and over.rule_id == "R01"


def test_r02_cab_time_airport_and_missing_time():
    early = _valid_bill(category=Category.cab, bill_time=time(20, 59), airport_trip=False)
    res_early = decide(BASE_FORM, early, CrossClaimFacts())
    assert res_early.decision == Verdict.reject and res_early.rule_id == "R02"

    at_nine = _valid_bill(category=Category.cab, bill_time=time(21, 0), airport_trip=False)
    assert decide(BASE_FORM, at_nine, CrossClaimFacts()).decision == Verdict.approve

    airport = _valid_bill(category=Category.cab, bill_time=time(10, 0), airport_trip=True)
    assert decide(BASE_FORM, airport, CrossClaimFacts()).decision == Verdict.approve

    missing_time = _valid_bill(category=Category.cab, bill_time=None, airport_trip=False)
    res_miss = decide(BASE_FORM, missing_time, CrossClaimFacts())
    assert res_miss.decision == Verdict.needs_more_info and res_miss.rule_id == "R02"


def test_r03_hotel_cap_and_prior_approval():
    ok_hotel = _valid_bill(category=Category.hotel, amount=Decimal("4000.00"), nights=1)
    assert decide(BASE_FORM, ok_hotel, CrossClaimFacts()).decision == Verdict.approve

    high_no_ref = _valid_bill(category=Category.hotel, amount=Decimal("9000.00"), nights=2)
    res = decide(BASE_FORM, high_no_ref, CrossClaimFacts())
    assert res.decision == Verdict.needs_more_info and res.rule_id == "R03"

    form_with_ref = BASE_FORM.model_copy(update={"prior_approval_ref": "PA-2025-99"})
    assert decide(form_with_ref, high_no_ref, CrossClaimFacts()).decision == Verdict.approve


def test_r04_train_class_by_grade():
    g3_2ac = _valid_bill(category=Category.train, train_class="2AC")
    res = decide(BASE_FORM, g3_2ac, CrossClaimFacts())
    assert res.decision == Verdict.reject and res.rule_id == "R04"

    g4_form = BASE_FORM.model_copy(update={"grade": "G4"})
    assert decide(g4_form, g3_2ac, CrossClaimFacts()).decision == Verdict.approve

    g4_1ac = _valid_bill(category=Category.train, train_class="1AC")
    res_1ac = decide(g4_form, g4_1ac, CrossClaimFacts())
    assert res_1ac.decision == Verdict.reject and res_1ac.rule_id == "R04"


def test_r05_missing_gst_needs_more_info():
    bill = _valid_bill(gst_number=None)
    res = decide(BASE_FORM, bill, CrossClaimFacts())
    assert res.decision == Verdict.needs_more_info and res.rule_id == "R05"


def test_r06_duplicate_beats_needs_more_info():
    bill = _valid_bill(gst_number=None)
    res = decide(BASE_FORM, bill, CrossClaimFacts(is_duplicate=True, duplicate_of="claim #12"))
    assert res.decision == Verdict.reject and res.rule_id == "R06"


def test_r07_submission_window_boundary_and_reject():
    form_30 = BASE_FORM.model_copy(update={"submitted_on": date(2025, 12, 2)})
    bill = _valid_bill(bill_date=date(2025, 11, 2))
    assert decide(form_30, bill, CrossClaimFacts()).decision == Verdict.approve

    form_31 = BASE_FORM.model_copy(update={"submitted_on": date(2025, 12, 3)})
    res = decide(form_31, bill, CrossClaimFacts())
    assert res.decision == Verdict.reject and res.rule_id == "R07"


def test_r08_outside_trip_dates():
    bill = _valid_bill(bill_date=date(2025, 10, 31))
    res = decide(BASE_FORM, bill, CrossClaimFacts())
    assert res.decision == Verdict.needs_more_info and res.rule_id == "R08"


def test_r09_unreadable_total():
    bill = _valid_bill(total_consistent=False)
    res = decide(BASE_FORM, bill, CrossClaimFacts())
    assert res.decision == Verdict.needs_more_info and res.rule_id == "R09"


def test_r10_restricted_items_reject():
    bill = _valid_bill(has_restricted_items=True, gst_number=None)
    res = decide(BASE_FORM, bill, CrossClaimFacts())
    assert res.decision == Verdict.reject and res.rule_id == "R10"


def test_r11_high_value_needs_manager_note():
    bill = _valid_bill(
        category=Category.hotel,
        amount=Decimal("10500.00"),
        nights=3,
    )
    res = decide(BASE_FORM, bill, CrossClaimFacts())
    assert res.decision == Verdict.needs_more_info and res.rule_id == "R11"

    form_with_note = BASE_FORM.model_copy(update={"manager_note": "Approved for conference"})
    assert decide(form_with_note, bill, CrossClaimFacts()).decision == Verdict.approve


def test_retriever_returns_category_plus_general():
    assert "R01" in retrieve_rules(Category.meal)
    assert "R02" in retrieve_rules("cab")
    assert "R05" in retrieve_rules(None)
