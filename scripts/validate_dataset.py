"""Dataset validation, leakage check against data/test_sealed/, and human-review sampling."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import random
import re
import sys
from collections import Counter
from pathlib import Path

from claimchecker.extract.extractor import extract_bill
from claimchecker.schemas import ClaimForm, ExtractedBill

SEED = int(os.getenv("SEED", 42))
SCALED_CLAIMS = Path("data/generated/claims_scaled.jsonl")
SCALED_LABELS = Path("data/generated/labels_scaled.csv")
BOUNDARY_CLAIMS = Path("data/generated/boundary_claims.jsonl")
BOUNDARY_LABELS = Path("data/generated/boundary_labels.csv")
SEALED_CLAIMS = Path("data/test_sealed/claims_test.jsonl")
HUMAN_SAMPLE_OUT = Path("data/generated/human_review_sample.csv")


def _norm_hash(text: str) -> str:
    norm = re.sub(r"\s+", " ", text.strip().lower())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def _load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> None:
    errors: list[str] = []

    scaled = _load_jsonl(SCALED_CLAIMS)
    boundary = _load_jsonl(BOUNDARY_CLAIMS)
    with SCALED_LABELS.open("r", encoding="utf-8") as f:
        scaled_lbls = {r["claim_id"]: r for r in csv.DictReader(f)}

    all_recs = scaled + boundary
    # 1. Duplicate ID check
    ids = [r["claim_id"] for r in all_recs]
    if len(ids) != len(set(ids)):
        errors.append("Duplicate claim_id detected!")

    # 2. Schema validity & label_source counts
    label_sources: Counter[str] = Counter()
    for rec in all_recs:
        try:
            ClaimForm(**rec["form"])
            bill = extract_bill(rec["bill_text"])
            if not isinstance(bill, ExtractedBill):
                errors.append(f"Invalid ExtractedBill for {rec['claim_id']}")
        except Exception as exc:
            errors.append(f"Schema validation failed for {rec['claim_id']}: {exc}")
        ls = rec.get("label_source")
        if ls not in ("by_construction", "human"):
            errors.append(f"Invalid label_source={ls!r} on {rec['claim_id']}")
        label_sources[str(ls)] += 1

    # 3. Class balance & per-rule counts on scaled dataset
    dec_counts: Counter[str] = Counter()
    rule_counts: Counter[str] = Counter()
    scenario_counts: Counter[str] = Counter()
    for rec in scaled:
        lbl = scaled_lbls[rec["claim_id"]]
        dec_counts[lbl["expected_decision"]] += 1
        rule_counts[lbl["expected_rule"]] += 1
        scenario_counts[rec.get("scenario", "unknown")] += 1

    n_scaled = len(scaled)
    print(f"=== DATASET VALIDATION (scaled={n_scaled}, boundary={len(boundary)}) ===")
    print("\nClass balance (scaled):")
    for cls in ("approve", "reject", "needs_more_info"):
        cnt = dec_counts[cls]
        pct = (cnt / n_scaled) * 100 if n_scaled else 0.0
        print(f"  {cls:<16}: {cnt:4d} ({pct:5.1f}%)")
        if pct < 15.0:
            errors.append(f"Class {cls} under 15% ({pct:.1f}%)")

    maj_cls, maj_cnt = dec_counts.most_common(1)[0]
    maj_acc = (maj_cnt / n_scaled) * 100 if n_scaled else 0.0
    print(f"\nTrivial majority-class baseline ({maj_cls}): {maj_acc:.1f}% (non-trivial dataset)")

    print("\nPer-rule counts (scaled):")
    for rule_id in sorted(rule_counts):
        print(f"  {rule_id:<6}: {rule_counts[rule_id]:4d}")

    messy_keys = [k for k in scenario_counts if k != "clean_approve"]
    messy_total = sum(scenario_counts[k] for k in messy_keys)
    print(f"\nMessy / edge-case share (scaled): {messy_total}/{n_scaled} ({messy_total / n_scaled * 100:.1f}%)")
    print(f"label_source counts: {dict(label_sources)}")

    # 4. Leakage check against data/test_sealed
    sealed = _load_jsonl(SEALED_CLAIMS)
    sealed_hashes = {_norm_hash(r["bill_text"]) for r in sealed}
    sealed_tuples: set[tuple] = set()
    for r in sealed:
        b = extract_bill(r["bill_text"])
        if b.vendor and b.amount is not None and b.bill_date is not None:
            sealed_tuples.add((b.vendor.strip().lower(), str(b.amount), b.bill_date.isoformat()))

    hash_leaks = 0
    tuple_leaks = 0
    for rec in all_recs:
        if _norm_hash(rec["bill_text"]) in sealed_hashes:
            hash_leaks += 1
        b = extract_bill(rec["bill_text"])
        if b.vendor and b.amount is not None and b.bill_date is not None:
            if (b.vendor.strip().lower(), str(b.amount), b.bill_date.isoformat()) in sealed_tuples:
                tuple_leaks += 1

    print(f"\nLeakage check vs {SEALED_CLAIMS} (n={len(sealed)}):")
    print(f"  Normalised text hash overlaps : {hash_leaks}")
    print(f"  (vendor, amount, date) overlaps: {tuple_leaks}")
    if hash_leaks > 0 or tuple_leaks > 0:
        errors.append(f"Leakage detected: hash={hash_leaks}, tuple={tuple_leaks}")

    # 5. Export 15% random sample for human verification
    rng = random.Random(SEED)
    sample_size = round(n_scaled * 0.15)
    sample_recs = rng.sample(scaled, sample_size)
    HUMAN_SAMPLE_OUT.parent.mkdir(parents=True, exist_ok=True)
    with HUMAN_SAMPLE_OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "claim_id",
                "expected_decision",
                "expected_rule",
                "label_source",
                "scenario",
                "human_verified_decision",
                "human_verified_rule",
                "bill_text_preview",
            ],
        )
        w.writeheader()
        for rec in sample_recs:
            lbl = scaled_lbls[rec["claim_id"]]
            w.writerow(
                {
                    "claim_id": rec["claim_id"],
                    "expected_decision": lbl["expected_decision"],
                    "expected_rule": lbl["expected_rule"],
                    "label_source": rec["label_source"],
                    "scenario": rec.get("scenario", ""),
                    "human_verified_decision": "",
                    "human_verified_rule": "",
                    "bill_text_preview": rec["bill_text"].replace("\n", " | ")[:160],
                }
            )
    print(f"\nExported {sample_size} claims (15%) for human review -> {HUMAN_SAMPLE_OUT}")

    if errors:
        print("\nVALIDATION FAILED:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        raise SystemExit(1)

    print("\nVALIDATION PASSED.")


if __name__ == "__main__":
    main()
