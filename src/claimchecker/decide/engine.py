"""Deterministic decision engine applying Policy v1.0 precedence."""
from __future__ import annotations

from claimchecker.policy.rules import RULES
from claimchecker.schemas import ClaimForm, CrossClaimFacts, DecisionResult, ExtractedBill, Verdict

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
