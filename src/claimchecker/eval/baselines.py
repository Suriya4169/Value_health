"""Majority-class and naive amount-threshold baselines for evaluation."""
from __future__ import annotations

from collections import Counter
from decimal import Decimal

from claimchecker.schemas import ExtractedBill, Verdict


def majority_decision(train_decisions: list[str]) -> str:
    if not train_decisions:
        return Verdict.approve.value
    return Counter(train_decisions).most_common(1)[0][0]


def predict_amount_threshold(bill: ExtractedBill) -> tuple[str, str]:
    """Naive baseline: missing amount -> needs_more_info; > 4000 -> reject; else approve."""
    if bill.amount is None:
        return Verdict.needs_more_info.value, "NONE"
    if bill.amount > Decimal("4000"):
        return Verdict.reject.value, "NONE"
    return Verdict.approve.value, "NONE"
