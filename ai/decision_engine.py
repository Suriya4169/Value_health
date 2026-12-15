"""Policy decision engine: accepts a bill and claim details, returns a decision, rule number and explanation.

review_claim() is the module's entry point:
  extract bill -> cross-claim facts (supplied by the database layer) -> deterministic rules R01-R11 with precedence
  -> retrieve policy text (RAG) -> LLM-worded explanation grounded in the decided rule.
The rules are pure functions (form, bill, facts) -> Optional[DecisionResult]; the LLM never picks the outcome.
"""
from __future__ import annotations

import re
from datetime import time
from decimal import Decimal
from typing import Callable, Optional

from pydantic import BaseModel

from ai import llm, prompts
from ai.extractor import extract_bill_with_llm_fallback
from ai.retriever import retrieve_policy_context, retrieve_rules
from ai.schemas import (
    Category,
    ClaimForm,
    CrossClaimFacts,
    DecisionResult,
    ExtractedBill,
    Verdict,
)

MEAL_DAILY_CAP = Decimal("800")
CAB_NIGHT_START = time(21, 0)
HOTEL_NIGHTLY_CAP = Decimal("4000")
MAX_SUBMISSION_DAYS = 30
HIGH_VALUE_THRESHOLD = Decimal("10000")

_TRAIN_CLASS_ALIASES = {
    "SL": "Sleeper",
    "SLEEPER": "Sleeper",
    "3A": "3AC",
    "3AC": "3AC",
    "2A": "2AC",
    "2AC": "2AC",
    "1A": "1AC",
    "1AC": "1AC",
    "CC": "CC",
    "EC": "EC",
}

_GRADE_RE = re.compile(r"^G([1-9])$")


def r01_meal_daily_cap(
    form: ClaimForm, bill: ExtractedBill, facts: CrossClaimFacts
) -> Optional[DecisionResult]:
    if bill.category != Category.meal:
        return None
    if facts.meal_total_that_day > MEAL_DAILY_CAP:
        return DecisionResult(
            decision=Verdict.reject,
            rule_id="R01",
            reason=(
                f"Daily meal total Rs {facts.meal_total_that_day:.2f} "
                f"exceeds Rs {MEAL_DAILY_CAP:.2f} cap"
            ),
        )
    return None


def r02_cab_time_or_airport(
    form: ClaimForm, bill: ExtractedBill, facts: CrossClaimFacts
) -> Optional[DecisionResult]:
    if bill.category != Category.cab:
        return None
    if bill.airport_trip:
        return None
    if bill.bill_time is None:
        return DecisionResult(
            decision=Verdict.needs_more_info,
            rule_id="R02",
            reason="Cab ride time is missing for non-airport trip",
        )
    if bill.bill_time < CAB_NIGHT_START:
        return DecisionResult(
            decision=Verdict.reject,
            rule_id="R02",
            reason=(
                f"Non-airport cab ride at {bill.bill_time.strftime('%H:%M')} "
                f"is before 21:00"
            ),
        )
    return None


def r03_hotel_nightly_cap(
    form: ClaimForm, bill: ExtractedBill, facts: CrossClaimFacts
) -> Optional[DecisionResult]:
    if bill.category != Category.hotel or bill.amount is None:
        return None
    if bill.nights is None or bill.nights <= 0:
        return DecisionResult(
            decision=Verdict.needs_more_info,
            rule_id="R03",
            reason="Hotel nights count is missing or invalid to compute per-night rate",
        )
    per_night = bill.amount / Decimal(bill.nights)
    has_ref = bool(form.prior_approval_ref and form.prior_approval_ref.strip())
    if per_night > HOTEL_NIGHTLY_CAP and not has_ref:
        return DecisionResult(
            decision=Verdict.needs_more_info,
            rule_id="R03",
            reason=(
                f"Hotel rate Rs {per_night:.2f}/night exceeds "
                f"Rs {HOTEL_NIGHTLY_CAP:.2f} without prior approval ref"
            ),
        )
    return None


def r04_train_class_by_grade(
    form: ClaimForm, bill: ExtractedBill, facts: CrossClaimFacts
) -> Optional[DecisionResult]:
    if bill.category != Category.train:
        return None
    m = _GRADE_RE.match((form.grade or "").strip().upper())
    if not m:
        return DecisionResult(
            decision=Verdict.needs_more_info,
            rule_id="R04",
            reason=f"Unrecognized employee grade '{form.grade}' for train class check",
        )
    grade_num = int(m.group(1))
    if not bill.train_class or not bill.train_class.strip():
        return DecisionResult(
            decision=Verdict.needs_more_info,
            rule_id="R04",
            reason="Train class is missing",
        )
    raw_cls = bill.train_class.strip().upper()
    norm_cls = _TRAIN_CLASS_ALIASES.get(raw_cls, bill.train_class.strip())
    allowed = {"Sleeper", "3AC"} if grade_num <= 3 else {"Sleeper", "3AC", "2AC"}
    if norm_cls not in allowed:
        return DecisionResult(
            decision=Verdict.reject,
            rule_id="R04",
            reason=f"Train class {norm_cls} is not permitted for grade {form.grade}",
        )
    return None


def r05_required_fields(
    form: ClaimForm, bill: ExtractedBill, facts: CrossClaimFacts
) -> Optional[DecisionResult]:
    missing: list[str] = []
    if not (bill.vendor and bill.vendor.strip()):
        missing.append("vendor")
    if bill.bill_date is None:
        missing.append("bill_date")
    if bill.amount is None or bill.amount <= 0:
        missing.append("amount")
    if not (bill.gst_number and bill.gst_number.strip()):
        missing.append("gst_number")
    if bill.category is None:
        missing.append("category")
    if missing:
        return DecisionResult(
            decision=Verdict.needs_more_info,
            rule_id="R05",
            reason=f"Missing required field(s): {', '.join(missing)}",
        )
    return None


def r06_duplicate_bill(
    form: ClaimForm, bill: ExtractedBill, facts: CrossClaimFacts
) -> Optional[DecisionResult]:
    if facts.is_duplicate:
        ref = f" ({facts.duplicate_of})" if facts.duplicate_of else ""
        return DecisionResult(
            decision=Verdict.reject,
            rule_id="R06",
            reason=f"Duplicate bill matching earlier claim{ref}",
        )
    return None


def r07_submission_window(
    form: ClaimForm, bill: ExtractedBill, facts: CrossClaimFacts
) -> Optional[DecisionResult]:
    if bill.bill_date is None:
        return None
    days = (form.submitted_on - bill.bill_date).days
    if days < 0:
        return DecisionResult(
            decision=Verdict.needs_more_info,
            rule_id="R07",
            reason=f"Bill date {bill.bill_date} is after submission date {form.submitted_on}",
        )
    if days > MAX_SUBMISSION_DAYS:
        return DecisionResult(
            decision=Verdict.reject,
            rule_id="R07",
            reason=f"Claim submitted {days} days after bill date (limit {MAX_SUBMISSION_DAYS} days)",
        )
    return None


def r08_within_trip_dates(
    form: ClaimForm, bill: ExtractedBill, facts: CrossClaimFacts
) -> Optional[DecisionResult]:
    if bill.bill_date is None:
        return None
    if not (form.trip_start <= bill.bill_date <= form.trip_end):
        return DecisionResult(
            decision=Verdict.needs_more_info,
            rule_id="R08",
            reason=(
                f"Bill date {bill.bill_date} is outside trip dates "
                f"{form.trip_start} to {form.trip_end}"
            ),
        )
    return None


def r09_total_consistent(
    form: ClaimForm, bill: ExtractedBill, facts: CrossClaimFacts
) -> Optional[DecisionResult]:
    if bill.total_consistent is not True or bill.amount is None:
        return DecisionResult(
            decision=Verdict.needs_more_info,
            rule_id="R09",
            reason="Bill total is unreadable or line items do not match stated total",
        )
    return None


def r10_restricted_items(
    form: ClaimForm, bill: ExtractedBill, facts: CrossClaimFacts
) -> Optional[DecisionResult]:
    if bill.has_restricted_items:
        return DecisionResult(
            decision=Verdict.reject,
            rule_id="R10",
            reason="Bill contains non-reimbursable alcohol or personal items",
        )
    return None


def r11_high_value_manager_note(
    form: ClaimForm, bill: ExtractedBill, facts: CrossClaimFacts
) -> Optional[DecisionResult]:
    if bill.amount is None or bill.amount <= HIGH_VALUE_THRESHOLD:
        return None
    if not (form.manager_note and form.manager_note.strip()):
        return DecisionResult(
            decision=Verdict.needs_more_info,
            rule_id="R11",
            reason=(
                f"Claim amount Rs {bill.amount:.2f} exceeds "
                f"Rs {HIGH_VALUE_THRESHOLD:.2f} without manager approval note"
            ),
        )
    return None


RuleFn = Callable[[ClaimForm, ExtractedBill, CrossClaimFacts], Optional[DecisionResult]]

RULES: list[RuleFn] = [
    r06_duplicate_bill,
    r10_restricted_items,
    r07_submission_window,
    r01_meal_daily_cap,
    r02_cab_time_or_airport,
    r04_train_class_by_grade,
    r09_total_consistent,
    r05_required_fields,
    r08_within_trip_dates,
    r03_hotel_nightly_cap,
    r11_high_value_manager_note,
]


# ---- Precedence (policy/policy.md) -------------------------------------------------------------------------------

_REJECT_ORDER = {"R06": 0, "R10": 1, "R07": 2, "R01": 3, "R02": 4, "R04": 5}
_INFO_ORDER = {"R09": 0, "R05": 1, "R08": 2, "R03": 3, "R11": 4, "R07": 5, "R02": 6, "R04": 7}


def _precedence_key(res: DecisionResult) -> tuple[int, int]:
    if res.decision == Verdict.reject:
        return (0, _REJECT_ORDER.get(res.rule_id, 99))
    if res.decision == Verdict.needs_more_info:
        return (1, _INFO_ORDER.get(res.rule_id, 99))
    return (2, 99)


def decide(form: ClaimForm, bill: ExtractedBill, facts: CrossClaimFacts) -> DecisionResult:
    fired = [res for rule in RULES if (res := rule(form, bill, facts)) is not None]
    if not fired:
        return DecisionResult(
            decision=Verdict.approve,
            rule_id="NONE",
            reason="No policy rule violated",
        )
    return min(fired, key=_precedence_key)


# ---- Explanation ------------------------------------------------------------------------------------------------


def explain(result: DecisionResult, bill: ExtractedBill, policy_context: list[dict]) -> Optional[str]:
    """LLM-worded explanation. The decision/rule are never changed here. Returns None if Ollama is down."""
    # Only the rule that decided the claim: neighbouring rules made the 3B model cite rules that did not apply.
    decided = [p for p in policy_context if p["rule_id"] == result.rule_id]
    rule_text = decided[0]["body"] if decided else "No policy rule was violated; the claim meets every applicable rule."
    summary = (f"vendor={bill.vendor}, category={bill.category.value if bill.category else None}, "
               f"date={bill.bill_date}, amount={bill.amount}")
    prompt = prompts.explain_prompt(result.decision.value, result.rule_id, result.reason, summary,
                                    "; ".join(bill.extraction_notes) or "none", rule_text)
    return llm.generate_text(prompt, system=prompts.EXPLAIN_SYSTEM)


# ---- Entry point --------------------------------------------------------------------------------------------------


class ClaimReview(BaseModel):
    decision: Verdict
    rule_id: str
    reason: str
    explanation: Optional[str] = None
    extracted_bill: ExtractedBill
    used_llm: bool
    retrieved_rules: list[str]
    policy_context: list[dict]
    facts: CrossClaimFacts


def review_claim(
    form: ClaimForm,
    bill_text: str,
    facts_for: Callable[[ExtractedBill], CrossClaimFacts],
    policy_store,
    extractor_mode: Optional[str] = None,
) -> ClaimReview:
    """Decide one claim.

    facts_for(bill) -> CrossClaimFacts is provided by the caller (the database layer stores the bill and computes the
    daily meal total + duplicate check in SQL). policy_store provides search_policy/get_policy for retrieval.
    """
    bill, used_llm = extract_bill_with_llm_fallback(bill_text, mode=extractor_mode)
    facts = facts_for(bill)
    result = decide(form, bill, facts)
    context = retrieve_policy_context(policy_store, bill, result.rule_id)
    explanation = explain(result, bill, context) if llm.LLM_EXPLAIN else None
    return ClaimReview(
        decision=result.decision,
        rule_id=result.rule_id,
        reason=result.reason,
        explanation=explanation,
        extracted_bill=bill,
        used_llm=used_llm,
        retrieved_rules=retrieve_rules(bill.category),
        policy_context=context,
        facts=facts,
    )
