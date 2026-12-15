"""Boundary-test claim generator for Policy v1.0 rules R01-R11.

Defines POLICY_THRESHOLDS as the single source of truth derived from policy/policy.md.
Never imports ai.decision_engine (labels must not come from the system under test).
"""
from __future__ import annotations

import csv
import json
import os
from datetime import date, timedelta
from pathlib import Path

SEED = int(os.getenv("SEED", 42))
OUT_DIR = Path("data/generated")
OUT_CLAIMS = OUT_DIR / "boundary_claims.jsonl"
OUT_LABELS = OUT_DIR / "boundary_labels.csv"

# Single threshold config derived from policy/policy.md v1.0
POLICY_THRESHOLDS = {
    "meal_daily_cap": 800,
    "cab_night_hour": 21,
    "hotel_nightly_cap": 4000,
    "train_g1_g3_allowed": ("Sleeper", "3AC"),
    "train_g4_plus_allowed": ("Sleeper", "3AC", "2AC"),
    "max_submission_days": 30,
    "high_value_threshold": 10000,
}

FAKE_GST = "29FAKEZ1234A1Z5"


def _form(
    emp: str,
    grade: str = "G3",
    bdate: date = date(2025, 9, 10),
    days_after: int = 3,
    trip_start_off: int = -1,
    trip_end_off: int = 2,
    prior_ref: str | None = None,
    manager_note: str | None = None,
) -> dict:
    return {
        "employee_id": emp,
        "grade": grade,
        "trip_purpose": "Boundary test trip",
        "trip_start": (bdate + timedelta(days=trip_start_off)).isoformat(),
        "trip_end": (bdate + timedelta(days=trip_end_off)).isoformat(),
        "submitted_on": (bdate + timedelta(days=days_after)).isoformat(),
        "prior_approval_ref": prior_ref,
        "manager_note": manager_note,
    }


def _bill(
    vendor: str,
    cat: str,
    bno: str,
    bdate: date,
    total: str,
    gst: str | None = FAKE_GST,
    btime: str | None = None,
    extra: list[str] | None = None,
) -> str:
    lines = [
        f"Vendor: {vendor}",
        f"Category: {cat}",
        f"Bill No: {bno}",
        f"Date: {bdate.isoformat()}",
    ]
    if btime:
        lines.append(f"Time: {btime}")
    if gst:
        lines.append(f"GSTIN: {gst}")
    if extra:
        lines.extend(extra)
    lines.append(f"Total: {total}")
    return "\n".join(lines) + "\n"


def build_boundary_cases() -> list[dict]:
    cases: list[dict] = []
    idx = 1

    def add(
        rule_target: str,
        btype: str,
        form: dict,
        bill_text: str,
        exp_dec: str,
        exp_rule: str,
    ) -> None:
        nonlocal idx
        cid = f"BND-{idx:03d}"
        idx += 1
        cases.append(
            {
                "claim_id": cid,
                "form": form,
                "bill_text": bill_text,
                "expected_decision": exp_dec,
                "expected_rule": exp_rule,
                "label_source": "by_construction",
                "boundary_type": btype,
                "rule_target": rule_target,
            }
        )

    cap = POLICY_THRESHOLDS["meal_daily_cap"]
    # R01: single meal 799 / 800 / 801
    for btype, amt, dec, rule in (
        ("under", cap - 1, "approve", "NONE"),
        ("at", cap, "approve", "NONE"),
        ("over", cap + 1, "reject", "R01"),
    ):
        d = date(2025, 9, 1)
        add(
            "R01",
            btype,
            _form(f"EB-R01-{btype}", bdate=d),
            _bill("Boundary Spice Kitchen", "meal", f"BND-R01-{btype}", d, f"Rs {amt}.00"),
            dec,
            rule,
        )

    # R01: multi-bill daily sums (400 + 399 = 799, 400 + 400 = 800, 400 + 401 = 801)
    for btype, second_amt, dec, rule in (
        ("under", 399, "approve", "NONE"),
        ("at", 400, "approve", "NONE"),
        ("over", 401, "reject", "R01"),
    ):
        d = date(2025, 9, 2)
        emp = f"EB-R01M-{btype}"
        add(
            "R01",
            "under",
            _form(emp, bdate=d),
            _bill("Boundary Cafe A", "meal", f"BND-R01M-A-{btype}", d, "Rs 400.00"),
            "approve",
            "NONE",
        )
        add(
            "R01",
            btype,
            _form(emp, bdate=d),
            _bill("Boundary Cafe B", "meal", f"BND-R01M-B-{btype}", d, f"Rs {second_amt}.00"),
            dec,
            rule,
        )

    # R02: cab 20:59 / 21:00 / 21:01 + airport at 10:00
    d = date(2025, 9, 3)
    for btype, t_str, dec, rule in (
        ("under", "20:59", "reject", "R02"),
        ("at", "21:00", "approve", "NONE"),
        ("over", "21:01", "approve", "NONE"),
    ):
        add(
            "R02",
            btype,
            _form(f"EB-R02-{btype}", bdate=d),
            _bill("Boundary Metro Cab", "cab", f"BND-R02-{btype}", d, "Rs 420.00", btime=t_str),
            dec,
            rule,
        )
    add(
        "R02",
        "at",
        _form("EB-R02-AIR", bdate=d),
        _bill(
            "Boundary Airport Cab",
            "cab",
            "BND-R02-AIR",
            d,
            "Rs 650.00",
            btime="10:00",
            extra=["Drop: Airport Terminal 1"],
        ),
        "approve",
        "NONE",
    )

    # R03: hotel 3999 / 4000 / 4001 without and with prior_approval_ref
    hcap = POLICY_THRESHOLDS["hotel_nightly_cap"]
    d = date(2025, 9, 4)
    for btype, amt, dec, rule in (
        ("under", hcap - 1, "approve", "NONE"),
        ("at", hcap, "approve", "NONE"),
        ("over", hcap + 1, "needs_more_info", "R03"),
    ):
        add(
            "R03",
            btype,
            _form(f"EB-R03-{btype}", bdate=d),
            _bill(
                "Boundary Inn",
                "hotel",
                f"BND-R03-{btype}",
                d,
                f"Rs {amt}.00",
                extra=["Nights: 1"],
            ),
            dec,
            rule,
        )
    add(
        "R03",
        "over",
        _form("EB-R03-REF", bdate=d, prior_ref="PA-BND-001"),
        _bill(
            "Boundary Inn",
            "hotel",
            "BND-R03-REF",
            d,
            f"Rs {hcap + 1}.00",
            extra=["Nights: 1"],
        ),
        "approve",
        "NONE",
    )

    # R04: train class vs grade G3 / G4
    d = date(2025, 9, 5)
    for btype, grade, cls_str, dec, rule in (
        ("at", "G3", "3AC", "approve", "NONE"),
        ("over", "G3", "2AC", "reject", "R04"),
        ("at", "G4", "2AC", "approve", "NONE"),
        ("over", "G4", "1AC", "reject", "R04"),
    ):
        add(
            "R04",
            btype,
            _form(f"EB-R04-{grade}-{cls_str}", grade=grade, bdate=d),
            _bill(
                "Boundary Rail",
                "train",
                f"BND-R04-{grade}-{cls_str}",
                d,
                "Rs 1200.00",
                extra=[f"Class: {cls_str}"],
            ),
            dec,
            rule,
        )

    # R05: complete vs missing GST
    d = date(2025, 9, 6)
    add(
        "R05",
        "at",
        _form("EB-R05-OK", bdate=d),
        _bill("Boundary Bistro", "meal", "BND-R05-OK", d, "Rs 300.00"),
        "approve",
        "NONE",
    )
    add(
        "R05",
        "under",
        _form("EB-R05-NOGST", bdate=d),
        _bill("Boundary Bistro", "meal", "BND-R05-NOGST", d, "Rs 300.00", gst=None),
        "needs_more_info",
        "R05",
    )

    # R06: unique vs duplicate
    d = date(2025, 9, 7)
    dup_bt = _bill("Boundary Dup Cafe", "meal", "BND-R06-1", d, "Rs 250.00")
    add("R06", "under", _form("EB-R06-1", bdate=d), dup_bt, "approve", "NONE")
    add("R06", "over", _form("EB-R06-2", bdate=d), dup_bt, "reject", "R06")

    # R07: late submission day 29 / 30 / 31
    max_days = POLICY_THRESHOLDS["max_submission_days"]
    d = date(2025, 9, 8)
    for btype, days_after, dec, rule in (
        ("under", max_days - 1, "approve", "NONE"),
        ("at", max_days, "approve", "NONE"),
        ("over", max_days + 1, "reject", "R07"),
    ):
        add(
            "R07",
            btype,
            _form(f"EB-R07-{btype}", bdate=d, days_after=days_after),
            _bill("Boundary Diner", "meal", f"BND-R07-{btype}", d, "Rs 310.00"),
            dec,
            rule,
        )

    # R08: bill date vs trip dates (inside vs 1 day outside)
    d = date(2025, 9, 9)
    add(
        "R08",
        "at",
        _form("EB-R08-IN", bdate=d, trip_start_off=0, trip_end_off=0),
        _bill("Boundary Diner", "meal", "BND-R08-IN", d, "Rs 320.00"),
        "approve",
        "NONE",
    )
    add(
        "R08",
        "over",
        _form("EB-R08-OUT", bdate=d, trip_start_off=1, trip_end_off=3),
        _bill("Boundary Diner", "meal", "BND-R08-OUT", d, "Rs 320.00"),
        "needs_more_info",
        "R08",
    )

    # R09: total consistent vs mismatch by Rs 2 (beyond Rs 1 tolerance) / Rs 1
    d = date(2025, 9, 10)
    add(
        "R09",
        "at",
        _form("EB-R09-OK", bdate=d),
        _bill(
            "Boundary Diner",
            "meal",
            "BND-R09-OK",
            d,
            "Rs 500.00",
            extra=["- Thali 350.00", "- Juice 150.00"],
        ),
        "approve",
        "NONE",
    )
    add(
        "R09",
        "over",
        _form("EB-R09-BAD", bdate=d),
        _bill(
            "Boundary Diner",
            "meal",
            "BND-R09-BAD",
            d,
            "Rs 502.00",
            extra=["- Thali 350.00", "- Juice 150.00"],
        ),
        "needs_more_info",
        "R09",
    )

    # R10: clean vs alcohol
    d = date(2025, 9, 11)
    add(
        "R10",
        "under",
        _form("EB-R10-OK", bdate=d),
        _bill("Boundary Lounge", "meal", "BND-R10-OK", d, "Rs 400.00", extra=["- Pasta 400.00"]),
        "approve",
        "NONE",
    )
    add(
        "R10",
        "over",
        _form("EB-R10-ALC", bdate=d),
        _bill("Boundary Lounge", "meal", "BND-R10-ALC", d, "Rs 400.00", extra=["- Beer 400.00"]),
        "reject",
        "R10",
    )

    # R11: 9999 / 10000 / 10001 without manager_note + 10001 with manager_note
    hv = POLICY_THRESHOLDS["high_value_threshold"]
    d = date(2025, 9, 12)
    for btype, amt, dec, rule in (
        ("under", hv - 1, "approve", "NONE"),
        ("at", hv, "approve", "NONE"),
        ("over", hv + 1, "needs_more_info", "R11"),
    ):
        add(
            "R11",
            btype,
            _form(f"EB-R11-{btype}", bdate=d, prior_ref="PA-BND-HV"),
            _bill(
                "Boundary Grand Hotel",
                "hotel",
                f"BND-R11-{btype}",
                d,
                f"Rs {amt}.00",
                extra=["Nights: 3"],
            ),
            dec,
            rule,
        )
    add(
        "R11",
        "over",
        _form("EB-R11-NOTE", bdate=d, prior_ref="PA-BND-HV", manager_note="Approved by VP"),
        _bill(
            "Boundary Grand Hotel",
            "hotel",
            "BND-R11-NOTE",
            d,
            f"Rs {hv + 1}.00",
            extra=["Nights: 3"],
        ),
        "approve",
        "NONE",
    )

    return cases


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cases = build_boundary_cases()
    with OUT_CLAIMS.open("w", encoding="utf-8") as f:
        for c in cases:
            f.write(json.dumps(c) + "\n")
    with OUT_LABELS.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "claim_id",
                "expected_decision",
                "expected_rule",
                "label_source",
                "boundary_type",
                "rule_target",
            ],
        )
        w.writeheader()
        for c in cases:
            w.writerow(
                {
                    "claim_id": c["claim_id"],
                    "expected_decision": c["expected_decision"],
                    "expected_rule": c["expected_rule"],
                    "label_source": c["label_source"],
                    "boundary_type": c["boundary_type"],
                    "rule_target": c["rule_target"],
                }
            )
    print(f"Generated {len(cases)} boundary claims -> {OUT_CLAIMS} and {OUT_LABELS}")


if __name__ == "__main__":
    main()
