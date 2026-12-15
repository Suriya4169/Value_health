"""Evaluation harness: compares the full system against majority and amount-threshold baselines.

  python -m evaluation.evaluate                       dev + sealed test; writes predictions/test_predictions.csv
  python -m evaluation.evaluate --dev-only            dev only (use while tuning: never look at the sealed set)
  python -m evaluation.evaluate --dev-only --scaled N also score N generated messy claims (OCR noise, layouts)
  python -m evaluation.evaluate --retrieval           RAG recall@k on dev (needs DATABASE_URL + Ollama)
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

from ai import llm
from ai.decision_engine import decide
from ai.extractor import extract_bill, extract_bill_with_llm_fallback
from ai.retriever import build_query
from ai.schemas import ClaimForm
from database.queries import InMemoryRepo, PgRepo
from evaluation.baseline import majority_decision, predict_amount_threshold

DEV_CLAIMS = Path("data/dev/claims_dev.jsonl")
DEV_LABELS = Path("data/dev/labels_dev.csv")
TEST_CLAIMS = Path("data/test_sealed/claims_test.jsonl")
TEST_LABELS = Path("data/test_sealed/labels_test.csv")
SCALED_CLAIMS = Path("data/generated/claims_scaled.jsonl")  # messy layouts + OCR noise (data/generate_claims.py)
SCALED_LABELS = Path("data/generated/labels_scaled.csv")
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
    if not HISTORY_CSV.exists():  # gitignored; regenerate (seeded) so R06 duplicates are checked against history
        subprocess.run([sys.executable, "data/generate.py"], check=True)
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


def _evaluate_split(rows: list[dict], maj_label: str, repo: InMemoryRepo, extractor: str) -> dict:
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
        bill, _ = extract_bill_with_llm_fallback(row["bill_text"], mode=extractor)
        cid = repo.insert_claim(form, split="eval")
        bid = repo.insert_bill(cid, bill)
        facts = repo.cross_claim_facts(cid, bill)
        if bid is None and not facts.is_duplicate:
            facts = facts.model_copy(update={"is_duplicate": True, "duplicate_of": "batch_dup"})
        res = decide(form, bill, facts)
        repo.save_decision(cid, res, extractor, {})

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


def evaluate_retrieval(k: int) -> None:
    """For dev claims that violate a rule: is that rule in the top-k chunks retrieved from the bill alone?"""
    from database.connection import DATABASE_URL

    rows = [r for r in _load_split(DEV_CLAIMS, DEV_LABELS) if r["expected_rule"] != "NONE"]
    pg, mem = PgRepo(DATABASE_URL), InMemoryRepo()
    hits = {"keyword (no DB)": 0, "full-text": 0, "pgvector": 0, "pgvector + scope": 0}
    for row in rows:
        bill = extract_bill(row["bill_text"])
        query = build_query(bill)
        cat = bill.category.value if bill.category else None
        vec = llm.embed([f"search_query: {query}"])
        vec = vec[0] if vec else None
        results = {
            "keyword (no DB)": mem.search_policy(query, None, k),
            "full-text": pg.search_policy(query, None, k),
            "pgvector": pg.search_policy(query, vec, k),
            "pgvector + scope": pg.search_policy(query, vec, k, cat),
        }
        for name, res in results.items():
            hits[name] += row["expected_rule"] in {r["rule_id"] for r in res}
    print(f"Dev claims with a violated rule: n={len(rows)}; recall@{k} (expected rule retrieved):")
    for name, h in hits.items():
        print(f"  {name:<18} {h / len(rows):.1%}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate baselines vs the full system.")
    parser.add_argument("--extractor", choices=["regex", "llm", "hybrid"], default="regex",
                        help="bill extraction mode (llm/hybrid need Ollama running)")
    parser.add_argument("--dev-only", action="store_true",
                        help="score dev only; use while tuning so the sealed test set is never looked at")
    parser.add_argument("--scaled", type=int, default=0, metavar="N",
                        help="also score the first N generated messy claims (extraction robustness; tunable)")
    parser.add_argument("--retrieval", action="store_true", help="RAG recall@k on dev instead of decisions")
    parser.add_argument("--k", type=int, default=3, help="top-k for --retrieval")
    args = parser.parse_args()
    if args.retrieval:
        evaluate_retrieval(args.k)
        return

    dev_rows = _load_split(DEV_CLAIMS, DEV_LABELS)
    maj_label = majority_decision([r["expected_decision"] for r in dev_rows])
    hist_dups = _load_history_dups()

    results = [("DEV", _evaluate_split(dev_rows, maj_label, InMemoryRepo(history_duplicates=hist_dups), args.extractor))]
    if args.scaled:
        scaled_rows = _load_split(SCALED_CLAIMS, SCALED_LABELS)[: args.scaled]
        scaled = _evaluate_split(scaled_rows, maj_label, InMemoryRepo(history_duplicates=hist_dups), args.extractor)
        results.append((f"GENERATED MESSY (first {len(scaled_rows)})", scaled))
    if not args.dev_only:
        test_rows = _load_split(TEST_CLAIMS, TEST_LABELS)
        test_res = _evaluate_split(test_rows, maj_label, InMemoryRepo(history_duplicates=hist_dups), args.extractor)
        results.append(("SEALED TEST", test_res))
        PRED_OUT.parent.mkdir(parents=True, exist_ok=True)
        with PRED_OUT.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["claim_id", "decision", "rule_id"])
            w.writeheader()
            w.writerows(test_res["preds"])

    print(f"Extractor mode: {args.extractor}")
    for name, r in results:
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
            for err in r["errors"][:15]:
                print(f"  {err['claim_id']}: exp={err['expected']} got={err['predicted']} ({err['reason']})")

    if not args.dev_only:
        print(f"\nWrote {PRED_OUT}")


if __name__ == "__main__":
    main()
