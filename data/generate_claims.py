"""Seeded generator for 2,000 realistic synthetic claims -> data/generated/.

Reads thresholds from POLICY_THRESHOLDS (single config derived from policy/policy.md).
Never imports ai.decision_engine (labels must not come from the system under test).
"""
from __future__ import annotations

import csv
import json
import os
import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate_boundary_claims import POLICY_THRESHOLDS  # noqa: E402

SEED = int(os.getenv("SEED", 42))
NUM_CLAIMS = int(os.getenv("SCALED_CLAIMS", 2000))
OUT_DIR = Path("data/generated")
OUT_CLAIMS = OUT_DIR / "claims_scaled.jsonl"
OUT_LABELS = OUT_DIR / "labels_scaled.csv"

# 45+ clearly synthetic vendors per category
_MEAL_PREFIXES = ["Saffron", "Banyan", "Copper", "Lotus", "Monsoon", "Pepper", "Mint", "Kaveri", "Deccan"]
_MEAL_SUFFIXES = ["Tiffin", "Bistro", "Kitchen", "Grill", "Canteen"]
MEAL_VENDORS = [f"{p} {s} Pvt" for p in _MEAL_PREFIXES for s in _MEAL_SUFFIXES]  # 45

_CAB_PREFIXES = ["Swift", "Metro", "Namma", "Highway", "Urban", "Silver", "Star", "Green", "Rapid"]
_CAB_SUFFIXES = ["Cabs", "Rides", "Taxi", "Shuttle", "Wheels"]
CAB_VENDORS = [f"{p} {s} Co" for p in _CAB_PREFIXES for s in _CAB_SUFFIXES]  # 45

_HOTEL_PREFIXES = ["Crest", "Harbor", "Palm", "Cedar", "Horizon", "Maple", "Quartz", "Amber", "Pearl"]
_HOTEL_SUFFIXES = ["Inn", "Suites", "Residency", "Lodge", "Stay"]
HOTEL_VENDORS = [f"{p} {s} Ltd" for p in _HOTEL_PREFIXES for s in _HOTEL_SUFFIXES]  # 45

_TRAIN_PREFIXES = ["Apex", "Bharat", "Coastal", "Dakshin", "Eastern", "Frontier", "Ganga", "konkan", "Vindhya"]
_TRAIN_SUFFIXES = ["Rail", "Express", "Transit", "Lines", "Booking"]
TRAIN_VENDORS = [f"{p.title()} {s}" for p in _TRAIN_PREFIXES for s in _TRAIN_SUFFIXES]  # 45

FAKE_GSTS = [
    "29FAKEZ1111A1Z5",
    "27FAKEZ2222B1Z3",
    "07FAKEZ3333C1Z8",
    "33FAKEZ4444D1Z2",
    "24FAKEZ5555E1Z9",
]


def _fmt_date(d: date, style: int) -> str:
    if style == 0:
        return d.isoformat()
    if style == 1:
        return d.strftime("%d/%m/%Y")
    return d.strftime("%d-%b-%y")


def _fmt_time(hh: int, mm: int, use_12h: bool) -> str:
    if not use_12h:
        return f"{hh:02d}:{mm:02d}"
    ampm = "AM" if hh < 12 else "PM"
    h12 = hh % 12 or 12
    return f"{h12:02d}:{mm:02d} {ampm}"


def _fmt_curr(val: float, use_rupee: bool) -> str:
    sym = "₹" if use_rupee else "Rs "
    return f"{sym}{val:.2f}"


def _apply_ocr_noise(text: str, rng: random.Random) -> str:
    lines = text.splitlines()
    noisy: list[str] = []
    for line in lines:
        if line.startswith(("Vendor:", "GSTIN:", "Date:", "Total:", "Category:")):
            noisy.append(line)
            continue
        s = line
        if rng.random() < 0.35:
            s = s.replace("0", "O", 1)
        if rng.random() < 0.35:
            s = s.replace("1", "l", 1)
        noisy.append(s)
    return "\n".join(noisy) + "\n"


def _render_bill(
    rng: random.Random,
    vendor: str,
    cat: str,
    bno: str,
    bdate: date,
    amount: float | None,
    gst: str | None,
    btime: tuple[int, int] | None = None,
    extra: list[str] | None = None,
    unreadable_total: bool = False,
    mismatch_total: bool = False,
    ocr_noise: bool = False,
) -> str:
    tmpl = rng.randint(0, 3)
    d_str = _fmt_date(bdate, rng.randint(0, 2))
    use_rupee = rng.random() < 0.45
    use_12h = rng.random() < 0.4
    t_str = _fmt_time(btime[0], btime[1], use_12h) if btime else None

    lines: list[str] = []
    if tmpl == 0:
        lines.extend([f"Vendor: {vendor}", f"Category: {cat}", f"Bill No: {bno}", f"Date: {d_str}"])
        if t_str:
            lines.append(f"Time: {t_str}")
        if gst:
            lines.append(f"GSTIN: {gst}")
    elif tmpl == 1:
        lines.extend(["TAX INVOICE", f"Merchant: {vendor}", f"Category: {cat}", f"Invoice No: {bno}"])
        if gst:
            lines.append(f"GSTIN: {gst}")
        lines.append(f"Date: {d_str}")
        if t_str:
            lines.append(f"Pickup: {t_str}")
    elif tmpl == 2:
        lines.extend([f"Operator: {vendor}", f"Receipt #: {bno}", f"Date: {d_str}", f"Category: {cat}"])
        if t_str:
            lines.append(f"Ride Time: {t_str}")
    else:
        lines.extend([f"Vendor: {vendor}", f"Bill #: {bno}", f"Date: {d_str}", f"Category: {cat}"])
        if t_str:
            lines.append(f"Time: {t_str}")

    if extra:
        lines.extend(extra)

    if unreadable_total or amount is None:
        lines.append("Total: ???")
    elif mismatch_total:
        item1 = round(amount * 0.4, 2)
        item2 = round(amount * 0.3, 2)
        lines.append(f"- Service Item A {item1:.2f}")
        lines.append(f"- Service Item B {item2:.2f}")
        lines.append(f"Grand Total: {_fmt_curr(amount, use_rupee)}")
    elif tmpl in (1, 3):
        sub = round(amount / 1.05, 2)
        tax = round(amount - sub, 2)
        cgst = round(tax / 2, 2)
        sgst = round(tax - cgst, 2)
        lines.append(f"Subtotal: {sub:.2f}")
        lines.append(f"CGST: {cgst:.2f} | SGST: {sgst:.2f}")
        lines.append(f"Tax: {tax:.2f}")
        lines.append("Rounding: 0.00")
        lines.append(f"Total Amount: {_fmt_curr(amount, use_rupee)}")
    else:
        lines.append(f"Total: {_fmt_curr(amount, use_rupee)}")

    if tmpl in (2, 3) and gst:
        lines.append(f"GSTIN: {gst}")

    txt = "\n".join(lines) + "\n"
    if ocr_noise:
        txt = _apply_ocr_noise(txt, rng)
    return txt


def main() -> None:
    rng = random.Random(SEED)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    employees = [(f"ES{i:03d}", f"G{((i - 1) % 9) + 1}") for i in range(1, 201)]
    # Date window 2025-01-01..2025-08-31 keeps zero overlap with 2025-10..2025-11 sealed set
    base_date = date(2025, 1, 1)

    scenarios = (
        ["clean_approve"] * 42
        + ["r01_meal_pair"] * 6
        + ["r01_single_over"] * 5
        + ["r02_day_cab"] * 6
        + ["r02_missing_time"] * 2
        + ["r03_hotel_no_ref"] * 5
        + ["r04_train_bad_cls"] * 5
        + ["r05_missing_gst"] * 8
        + ["r06_duplicate"] * 6
        + ["r07_late_sub"] * 4
        + ["r08_outside_trip"] * 5
        + ["r09_bad_total"] * 6
        + ["r10_alcohol"] * 5
        + ["r11_over_10k"] * 3
    )  # sum = 108 weights -> normalized sampling

    claims_out: list[dict] = []
    labels_out: list[dict] = []
    seen_dups: list[tuple[str, str, date, float, str, str]] = []
    idx = 1

    while len(claims_out) < NUM_CLAIMS:
        sc = rng.choice(scenarios)
        emp, grade = rng.choice(employees)
        g_num = int(grade[1:])
        bdate = base_date + timedelta(days=rng.randint(0, 220))
        gst = rng.choice(FAKE_GSTS)
        ocr = rng.random() < 0.15

        def make_form(
            days_after: int = 4,
            t_start_off: int = -1,
            t_end_off: int = 2,
            prior_ref: str | None = None,
            mgr_note: str | None = None,
        ) -> dict:
            return {
                "employee_id": emp,
                "grade": grade,
                "trip_purpose": "Scaled synthetic business trip",
                "trip_start": (bdate + timedelta(days=t_start_off)).isoformat(),
                "trip_end": (bdate + timedelta(days=t_end_off)).isoformat(),
                "submitted_on": (bdate + timedelta(days=days_after)).isoformat(),
                "prior_approval_ref": prior_ref,
                "manager_note": mgr_note,
            }

        if sc == "r01_meal_pair" and len(claims_out) + 2 <= NUM_CLAIMS:
            # Split-bill cap dodging pattern: two meals same employee same day summing > cap
            cap = POLICY_THRESHOLDS["meal_daily_cap"]
            a1 = round(rng.uniform(380, 480), 2)
            a2 = round(cap - a1 + rng.uniform(25, 180), 2)
            for part, amt, exp_d, exp_r in (("A", a1, "approve", "NONE"), ("B", a2, "reject", "R01")):
                cid = f"SCL-{idx:04d}"
                idx += 1
                v = rng.choice(MEAL_VENDORS)
                bno = f"SC-ML-{idx:05d}"
                bt = _render_bill(rng, v, "meal", bno, bdate, amt, gst, (12 if part == "A" else 20, 15), ocr_noise=ocr)
                claims_out.append({"claim_id": cid, "form": make_form(), "bill_text": bt, "label_source": "by_construction", "scenario": sc})
                labels_out.append({"claim_id": cid, "expected_decision": exp_d, "expected_rule": exp_r, "label_source": "by_construction"})
            continue

        cid = f"SCL-{idx:04d}"
        idx += 1
        exp_dec = "approve"
        exp_rule = "NONE"

        if sc == "clean_approve":
            cat = rng.choice(["meal", "cab", "hotel", "train"])
            if cat == "meal":
                v = rng.choice(MEAL_VENDORS)
                amt = round(rng.uniform(150, POLICY_THRESHOLDS["meal_daily_cap"] - 250), 2)
                bdate = bdate + timedelta(days=rng.randint(0, 5))
                emp = f"EC-{idx:04d}"  # avoid accidental same-day meal collision on clean_approve
                bt = _render_bill(rng, v, "meal", f"SC-{idx:05d}", bdate, amt, gst, (13, 20), ocr_noise=ocr)
                form = make_form()
            elif cat == "cab":
                v = rng.choice(CAB_VENDORS)
                amt = round(rng.uniform(220, 1400), 2)
                is_air = rng.random() < 0.5
                t_hm = (10, 30) if is_air else (21, rng.randint(5, 55))
                extra = ["Drop: Airport Terminal 2"] if is_air else ["Drop: Tech Park"]
                bt = _render_bill(rng, v, "cab", f"SC-{idx:05d}", bdate, amt, gst, t_hm, extra=extra, ocr_noise=ocr)
                form = make_form()
            elif cat == "hotel":
                v = rng.choice(HOTEL_VENDORS)
                nights = rng.choice([1, 2])
                rate = round(rng.uniform(1800, POLICY_THRESHOLDS["hotel_nightly_cap"]), 2)
                amt = round(rate * nights, 2)
                bt = _render_bill(rng, v, "hotel", f"SC-{idx:05d}", bdate, amt, gst, extra=[f"Nights: {nights}"], ocr_noise=ocr)
                form = make_form()
            else:
                v = rng.choice(TRAIN_VENDORS)
                cls_ok = rng.choice(POLICY_THRESHOLDS["train_g1_g3_allowed"] if g_num <= 3 else POLICY_THRESHOLDS["train_g4_plus_allowed"])
                amt = round(rng.uniform(450, 2800), 2)
                bt = _render_bill(rng, v, "train", f"SC-{idx:05d}", bdate, amt, gst, extra=[f"Class: {cls_ok}"], ocr_noise=ocr)
                form = make_form()
            seen_dups.append((v, f"SC-{idx:05d}", bdate, amt, cat, bt))

        elif sc == "r01_single_over":
            v = rng.choice(MEAL_VENDORS)
            amt = round(rng.uniform(POLICY_THRESHOLDS["meal_daily_cap"] + 15, 1600), 2)
            bt = _render_bill(rng, v, "meal", f"SC-{idx:05d}", bdate, amt, gst, (19, 45), ocr_noise=ocr)
            form = make_form()
            exp_dec, exp_rule = "reject", "R01"

        elif sc == "r02_day_cab":
            v = rng.choice(CAB_VENDORS)
            amt = round(rng.uniform(250, 900), 2)
            bt = _render_bill(rng, v, "cab", f"SC-{idx:05d}", bdate, amt, gst, (rng.randint(8, 20), 15), extra=["Drop: Client Office"], ocr_noise=ocr)
            form = make_form()
            exp_dec, exp_rule = "reject", "R02"

        elif sc == "r02_missing_time":
            v = rng.choice(CAB_VENDORS)
            amt = round(rng.uniform(250, 900), 2)
            bt = _render_bill(rng, v, "cab", f"SC-{idx:05d}", bdate, amt, gst, None, extra=["Drop: Client Office"], ocr_noise=ocr)
            form = make_form()
            exp_dec, exp_rule = "needs_more_info", "R02"

        elif sc == "r03_hotel_no_ref":
            v = rng.choice(HOTEL_VENDORS)
            amt = round(rng.uniform(POLICY_THRESHOLDS["hotel_nightly_cap"] + 200, 7500), 2)
            bt = _render_bill(rng, v, "hotel", f"SC-{idx:05d}", bdate, amt, gst, extra=["Nights: 1"], ocr_noise=ocr)
            form = make_form(prior_ref=None)
            exp_dec, exp_rule = "needs_more_info", "R03"

        elif sc == "r04_train_bad_cls":
            v = rng.choice(TRAIN_VENDORS)
            bad_cls = "2AC" if g_num <= 3 else "1AC"
            amt = round(rng.uniform(900, 3400), 2)
            bt = _render_bill(rng, v, "train", f"SC-{idx:05d}", bdate, amt, gst, extra=[f"Class: {bad_cls}"], ocr_noise=ocr)
            form = make_form()
            exp_dec, exp_rule = "reject", "R04"

        elif sc == "r05_missing_gst":
            v = rng.choice(MEAL_VENDORS)
            amt = round(rng.uniform(180, 650), 2)
            bt = _render_bill(rng, v, "meal", f"SC-{idx:05d}", bdate, amt, None, (13, 0), ocr_noise=ocr)
            form = make_form()
            exp_dec, exp_rule = "needs_more_info", "R05"

        elif sc == "r06_duplicate" and seen_dups:
            v, bno, d_old, amt, cat, orig_bt = rng.choice(seen_dups)
            bdate = d_old
            bt = orig_bt
            form = make_form()
            exp_dec, exp_rule = "reject", "R06"

        elif sc == "r07_late_sub":
            v = rng.choice(MEAL_VENDORS)
            amt = round(rng.uniform(200, 650), 2)
            bt = _render_bill(rng, v, "meal", f"SC-{idx:05d}", bdate, amt, gst, (13, 0), ocr_noise=ocr)
            form = make_form(days_after=POLICY_THRESHOLDS["max_submission_days"] + rng.randint(1, 20))
            exp_dec, exp_rule = "reject", "R07"

        elif sc == "r08_outside_trip":
            v = rng.choice(MEAL_VENDORS)
            amt = round(rng.uniform(200, 650), 2)
            bt = _render_bill(rng, v, "meal", f"SC-{idx:05d}", bdate, amt, gst, (13, 0), ocr_noise=ocr)
            form = make_form(t_start_off=2, t_end_off=5)
            exp_dec, exp_rule = "needs_more_info", "R08"

        elif sc == "r09_bad_total":
            v = rng.choice(MEAL_VENDORS)
            amt = round(rng.uniform(250, 650), 2)
            unreadable = rng.random() < 0.5
            bt = _render_bill(rng, v, "meal", f"SC-{idx:05d}", bdate, amt, gst, (13, 0), unreadable_total=unreadable, mismatch_total=not unreadable, ocr_noise=ocr)
            form = make_form()
            exp_dec, exp_rule = "needs_more_info", "R09"

        elif sc == "r10_alcohol":
            v = rng.choice(MEAL_VENDORS)
            amt = round(rng.uniform(350, 750), 2)
            item = rng.choice(["Craft Beer 300.00", "Red Wine 400.00", "Whisky Peg 350.00"])
            bt = _render_bill(rng, v, "meal", f"SC-{idx:05d}", bdate, amt, gst, (20, 30), extra=[f"- {item}"], ocr_noise=ocr)
            form = make_form()
            exp_dec, exp_rule = "reject", "R10"

        else:  # r11_over_10k (or fallback if seen_dups empty)
            v = rng.choice(HOTEL_VENDORS)
            amt = round(rng.uniform(POLICY_THRESHOLDS["high_value_threshold"] + 500, 15000), 2)
            bt = _render_bill(rng, v, "hotel", f"SC-{idx:05d}", bdate, amt, gst, extra=["Nights: 4"], ocr_noise=ocr)
            form = make_form(prior_ref="PA-SC-001", mgr_note=None)
            exp_dec, exp_rule = "needs_more_info", "R11"

        claims_out.append({"claim_id": cid, "form": form, "bill_text": bt, "label_source": "by_construction", "scenario": sc})
        labels_out.append({"claim_id": cid, "expected_decision": exp_dec, "expected_rule": exp_rule, "label_source": "by_construction"})

    with OUT_CLAIMS.open("w", encoding="utf-8") as f:
        for rec in claims_out:
            f.write(json.dumps(rec) + "\n")
    with OUT_LABELS.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["claim_id", "expected_decision", "expected_rule", "label_source"])
        w.writeheader()
        w.writerows(labels_out)
    print(f"Generated {len(claims_out)} realistic scaled claims -> {OUT_CLAIMS} and {OUT_LABELS} (seed={SEED})")


if __name__ == "__main__":
    main()
