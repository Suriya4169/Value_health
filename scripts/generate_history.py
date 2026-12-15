"""Seeded generator for synthetic claim_history -> data/history.csv (gitignored).

Supports --rows (default 50,000; e.g. 500,000 for index/partition evidence).
Includes per-employee spending habits, weekday seasonality, vendor skew,
and planted cap-hugging (780-799) + near-duplicate patterns logged to
data/generated/history_planted_patterns.csv.
"""
from __future__ import annotations

import argparse
import csv
import os
import random
from datetime import date, timedelta
from pathlib import Path

SEED = int(os.getenv("SEED", 42))
OUT_PATH = Path("data/history.csv")
PATTERNS_PATH = Path("data/generated/history_planted_patterns.csv")

VENDORS = {
    "meal": [
        "Spice Garden",
        "Cafe Horizon",
        "Bistro Verde",
        "South Tiffin House",
        "Urban Tandoor",
        "Daily Bowl Kitchen",
    ],
    "cab": [
        "Metro Cabs",
        "CityRide Mobility",
        "Airport Express Cabs",
        "QuickHop Taxi",
    ],
    "hotel": [
        "Grand Stay Inn",
        "Silver Oak Suites",
        "Harbor View Residency",
        "Crestline Business Hotel",
    ],
    "train": [
        "IRCTC Rail",
        "Southern Express Rail",
    ],
}
VENDOR_WEIGHTS = {
    "meal": [0.32, 0.24, 0.16, 0.12, 0.10, 0.06],
    "cab": [0.40, 0.25, 0.20, 0.15],
    "hotel": [0.35, 0.28, 0.22, 0.15],
    "train": [0.75, 0.25],
}

CATEGORIES = ["meal", "cab", "hotel", "train"]
CATEGORY_WEIGHTS = [0.45, 0.30, 0.15, 0.10]

PLANTED_DUPLICATES = [
    ("E001", "2025-11-10", "Spice Garden", "INV-HIST-1001", "450.00", "meal"),
    ("E007", "2025-11-14", "Metro Cabs", "CAB-HIST-2002", "680.00", "cab"),
    ("E012", "2025-11-18", "Grand Stay Inn", "HTL-HIST-3003", "3500.00", "hotel"),
    ("E019", "2025-11-22", "IRCTC Rail", "TRN-HIST-4004", "1250.00", "train"),
    ("E025", "2025-11-25", "Cafe Horizon", "INV-HIST-5005", "520.00", "meal"),
]


def _pick_weekday_biased_date(rng: random.Random, start_date: date, span_days: int) -> date:
    while True:
        d = start_date + timedelta(days=rng.randint(0, span_days))
        # Weekdays (0-4) accepted at 100%, weekends (5-6) at 25%
        if d.weekday() < 5 or rng.random() < 0.25:
            return d


def _random_amount(rng: random.Random, category: str, habit_mult: float) -> str:
    if category == "meal":
        val = rng.uniform(120, 760) * habit_mult
    elif category == "cab":
        val = rng.uniform(150, 1600) * habit_mult
    elif category == "hotel":
        val = rng.uniform(1800, 6800) * habit_mult
    else:
        val = rng.uniform(350, 2900) * habit_mult
    return f"{max(50.0, val):.2f}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic claim_history CSV.")
    parser.add_argument(
        "--rows",
        type=int,
        default=int(os.getenv("HISTORY_ROWS", 50_000)),
        help="Number of rows to generate (default: 50000, e.g. 500000 for scaling tests).",
    )
    args = parser.parse_args()
    num_rows = args.rows

    rng = random.Random(SEED)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    PATTERNS_PATH.parent.mkdir(parents=True, exist_ok=True)

    employees = [f"E{i:03d}" for i in range(1, 251)]
    emp_habits = {e: rng.uniform(0.75, 1.35) for e in employees}
    start_date = date(2024, 1, 1)
    span_days = 730

    planted_log: list[tuple[str, str, str, str, str, str, str]] = []

    with OUT_PATH.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["employee_id", "claim_date", "vendor", "bill_number", "amount", "category"])

        for row in PLANTED_DUPLICATES:
            writer.writerow(row)
            planted_log.append((*row, "planted_exact_duplicate_seed"))

        remaining = max(0, num_rows - len(PLANTED_DUPLICATES))
        near_dup_pool: list[tuple[str, str, str, str, str, str]] = []

        for idx in range(remaining):
            emp = rng.choice(employees)
            c_date = _pick_weekday_biased_date(rng, start_date, span_days).isoformat()

            # 0.5% cap-hugging meals (780-799) & 0.3% near-duplicates
            roll = rng.random()
            if roll < 0.005:
                cat = "meal"
                vendor = rng.choices(VENDORS[cat], weights=VENDOR_WEIGHTS[cat], k=1)[0]
                bill_no = f"CAP-{2024 + (idx % 2)}-{100000 + idx}"
                amount = f"{rng.randint(780, 799)}.00"
                row = (emp, c_date, vendor, bill_no, amount, cat)
                writer.writerow(row)
                if len(planted_log) < 500:
                    planted_log.append((*row, "cap_hugging_780_799"))
            elif roll < 0.008 and near_dup_pool:
                base = rng.choice(near_dup_pool)
                # Near-duplicate: same employee, vendor, amount, +1 day, slightly altered bill_no
                d_shift = (date.fromisoformat(base[1]) + timedelta(days=1)).isoformat()
                row = (base[0], d_shift, base[2], base[3] + "-R", base[4], base[5])
                writer.writerow(row)
                if len(planted_log) < 500:
                    planted_log.append((*row, "near_duplicate"))
            else:
                cat = rng.choices(CATEGORIES, weights=CATEGORY_WEIGHTS, k=1)[0]
                vendor = rng.choices(VENDORS[cat], weights=VENDOR_WEIGHTS[cat], k=1)[0]
                bill_no = f"{cat[:3].upper()}-{2024 + (idx % 2)}-{100000 + idx}"
                amount = _random_amount(rng, cat, emp_habits[emp])
                row = (emp, c_date, vendor, bill_no, amount, cat)
                writer.writerow(row)
                if len(near_dup_pool) < 200:
                    near_dup_pool.append(row)

    with PATTERNS_PATH.open("w", newline="", encoding="utf-8") as pf:
        pw = csv.writer(pf)
        pw.writerow(["employee_id", "claim_date", "vendor", "bill_number", "amount", "category", "pattern_type"])
        pw.writerows(planted_log)

    print(f"Generated {num_rows} rows in {OUT_PATH} (seed={SEED}); logged {len(planted_log)} planted patterns in {PATTERNS_PATH}")


if __name__ == "__main__":
    main()
