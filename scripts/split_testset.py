"""Stratified, seeded split -> data/test_sealed/ (>=30 claims) and data/dev/.

Writes data/sealed_manifest.json with sha256 of each sealed file.
Refuses to overwrite an existing sealed manifest unless --force is passed.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
from collections import defaultdict
from pathlib import Path

SEED = int(os.getenv("SEED", 42))
CLAIMS_ALL = Path("data/claims_all.jsonl")
LABELS_ALL = Path("data/labels_all.csv")
DEV_DIR = Path("data/dev")
SEALED_DIR = Path("data/test_sealed")
MANIFEST_PATH = Path("data/sealed_manifest.json")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description="Create stratified dev/sealed-test split.")
    parser.add_argument("--test-ratio", type=float, default=0.30)
    parser.add_argument("--force", action="store_true", help="Overwrite existing sealed manifest.")
    args = parser.parse_args()

    if MANIFEST_PATH.exists() and not args.force:
        existing = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        if "files" in existing:
            print("Sealed manifest already exists; refusing to overwrite (use --force to regenerate).")
            return

    claims = {
        json.loads(line)["claim_id"]: json.loads(line)
        for line in CLAIMS_ALL.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    with LABELS_ALL.open("r", encoding="utf-8") as f:
        labels = {row["claim_id"]: row for row in csv.DictReader(f)}

    by_stratum: dict[tuple[str, str], list[str]] = defaultdict(list)
    for cid, lbl in labels.items():
        by_stratum[(lbl["expected_decision"], lbl["expected_rule"])].append(cid)

    rng = random.Random(SEED)
    test_ids: set[str] = set()
    for stratum_ids in by_stratum.values():
        stratum_ids.sort()
        rng.shuffle(stratum_ids)
        n_test = max(1, round(len(stratum_ids) * args.test_ratio))
        if len(stratum_ids) == 1:
            n_test = 0
        test_ids.update(stratum_ids[:n_test])

    dev_ids = sorted(set(claims) - test_ids)
    test_ids_sorted = sorted(test_ids)

    DEV_DIR.mkdir(parents=True, exist_ok=True)
    SEALED_DIR.mkdir(parents=True, exist_ok=True)

    dev_claims_path = DEV_DIR / "claims_dev.jsonl"
    dev_labels_path = DEV_DIR / "labels_dev.csv"
    test_claims_path = SEALED_DIR / "claims_test.jsonl"
    test_labels_path = SEALED_DIR / "labels_test.csv"

    dev_claims_path.write_bytes(
        ("\n".join(json.dumps(claims[c]) for c in dev_ids) + "\n").encode("utf-8")
    )
    test_claims_path.write_bytes(
        ("\n".join(json.dumps(claims[c]) for c in test_ids_sorted) + "\n").encode("utf-8")
    )

    for path, ids in ((dev_labels_path, dev_ids), (test_labels_path, test_ids_sorted)):
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(
                f,
                fieldnames=["claim_id", "expected_decision", "expected_rule"],
                lineterminator="\n",
            )
            w.writeheader()
            for cid in ids:
                w.writerow(labels[cid])

    manifest = {
        "seed": SEED,
        "dev_count": len(dev_ids),
        "test_count": len(test_ids_sorted),
        "files": {
            "data/test_sealed/claims_test.jsonl": _sha256(test_claims_path),
            "data/test_sealed/labels_test.csv": _sha256(test_labels_path),
        },
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Split complete: dev={len(dev_ids)}, test_sealed={len(test_ids_sorted)}; manifest={MANIFEST_PATH}")


if __name__ == "__main__":
    main()
