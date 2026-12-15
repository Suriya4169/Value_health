"""Evaluation harness: compares full system against majority and amount-threshold baselines.

Writes predictions/test_predictions.csv (claim_id,decision,rule_id) and prints metrics.
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

from claimchecker.db.repo import InMemoryRepo
from claimchecker.decide.engine import decide
from claimchecker.eval.baselines import majority_decision, predict_amount_threshold
from claimchecker.extract.extractor import extract_bill
from claimchecker.schemas import ClaimForm

DEV_CLAIMS = Path("data/dev/claims_dev.jsonl")
DEV_LABELS = Path("data/dev/labels_dev.csv")
TEST_CLAIMS = Path("data/test_sealed/claims_test.jsonl")
TEST_LABELS = Path("data/test_sealed/labels_test.csv")
HISTORY_CSV = Path("data/history.csv")
PRED_OUT = Path("predictions/test_predictions.csv")

VERDICTS = ("approve", "reject", "needs_more_info")


def _load_split(claims_path: Path, labels_path: Path) -> list[dict]:
    claims = [
        json.loads(line)
        for line in claims_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    with labels_path.open("r", encoding="utf-8") as f:
        labels = {row["claim_id"]: row for row in csv.DictReader(f)}
    merged = []
    for c in claims:
        lbl = labels[c["claim_id"]]
        merged.append({**c, **lbl})
    return merged


def _load_history_dups() -> set[tuple]:
    dups: set[tuple] = set()
    if HISTORY_CSV.exists():
        with HISTORY_CSV.open("r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                dups.add(
                    (
                        row["vendor"].strip().lower(),
                        row["bill_number"].strip(),
                        date.fromisoformat(row["claim_date"]),
                        Decimal(row["amount"]),
                    )
                )
    return dups


def _evaluate_split(rows: list[dict], maj_label: str, repo: InMemoryRepo) -> dict:
    total = len(rows)
    maj_correct = 0
    amt_correct = 0
    sys_correct = 0
    rule_correct = 0
    conf: Counter[tuple[str, str]] = Counter()
    errors: list[dict] = []
    preds: list[dict] = []

    for row in rows:
        form = ClaimForm(**row["form"])
        bill = extract_bill(row["bill_text"])
        cid = repo.insert_claim(form, split="eval")
        bid = repo.insert_bill(cid, bill)
        facts = repo.cross_claim_facts(cid, bill)
        if bid is None and not facts.is_duplicate:
            facts = facts.model_copy(update={"is_duplicate": True, "duplicate_of": "batch_dup"})
        res = decide(form, bill, facts)

        exp_dec = row["expected_decision"]
        exp_rule = row["expected_rule"]
        pred_dec = res.decision.value
        pred_rule = res.rule_id

        if maj_label == exp_dec:
            maj_correct += 1
        amt_dec, _ = predict_amount_threshold(bill)
        if amt_dec == exp_dec:
            amt_correct += 1
        if pred_dec == exp_dec:
            sys_correct += 1
        if pred_rule == exp_rule:
            rule_correct += 1
        conf[(exp_dec, pred_dec)] += 1

        if pred_dec != exp_dec or pred_rule != exp_rule:
            errors.append(
                {
                    "claim_id": row["claim_id"],
                    "expected": f"{exp_dec}/{exp_rule}",
                    "predicted": f"{pred_dec}/{pred_rule}",
                    "reason": res.reason,
                }
            )
        preds.append({"claim_id": row["claim_id"], "decision": pred_dec, "rule_id": pred_rule})

    return {
        "total": total,
        "majority_acc": maj_correct / total if total else 0.0,
        "amount_acc": amt_correct / total if total else 0.0,
        "system_acc": sys_correct / total if total else 0.0,
        "rule_acc": rule_correct / total if total else 0.0,
        "confusion": conf,
        "errors": errors,
        "preds": preds,
    }


def main() -> None:
    dev_rows = _load_split(DEV_CLAIMS, DEV_LABELS)
    test_rows = _load_split(TEST_CLAIMS, TEST_LABELS)
    maj_label = majority_decision([r["expected_decision"] for r in dev_rows])
    hist_dups = _load_history_dups()

    dev_res = _evaluate_split(dev_rows, maj_label, InMemoryRepo(history_duplicates=hist_dups))
    test_res = _evaluate_split(test_rows, maj_label, InMemoryRepo(history_duplicates=hist_dups))

    PRED_OUT.parent.mkdir(parents=True, exist_ok=True)
    with PRED_OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["claim_id", "decision", "rule_id"])
        w.writeheader()
        w.writerows(test_res["preds"])

    for name, r in (("DEV", dev_res), ("SEALED TEST", test_res)):
        print(f"\n=== {name} (n={r['total']}) ===")
        print(f"Majority baseline ({maj_label}) : {r['majority_acc']:.1%}")
        print(f"Amount-threshold baseline   : {r['amount_acc']:.1%}")
        print(f"Full system decision acc    : {r['system_acc']:.1%}")
        print(f"Full system rule-ID acc     : {r['rule_acc']:.1%}")
        print("Confusion (expected -> predicted):")
        for exp in VERDICTS:
            counts = "  ".join(f"{pred}:{r['confusion'][(exp, pred)]}" for pred in VERDICTS)
            print(f"  {exp:<16} -> {counts}")
        if r["errors"]:
            print(f"Mismatches ({len(r['errors'])}):")
            for err in r["errors"][:10]:
                print(f"  {err['claim_id']}: exp={err['expected']} got={err['predicted']} ({err['reason']})")

    print(f"\nWrote {PRED_OUT}")


if __name__ == "__main__":
    main()
