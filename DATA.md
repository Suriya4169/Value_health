# DATA

All data in this repository is 100% synthetic (no real people, companies, GSTINs, or bills).

## 1. Scaled & Boundary Claims (`data/generated/`)
- **Boundary generator** ([scripts/generate_boundary_claims.py](scripts/generate_boundary_claims.py)):
  - Generates **38** boundary claims (`boundary_claims.jsonl`, `boundary_labels.csv`) covering `under`, `at`, and `over` triples for every rule `R01`–`R11` using `POLICY_THRESHOLDS` (single threshold config derived from `policy/policy.md` v1.0).
- **Scaled realistic generator** ([scripts/generate_claims.py](scripts/generate_claims.py)):
  - **Seed**: `SEED=42` (`SCALED_CLAIMS=2000` default).
  - **Size**: **2,000** claims (`claims_scaled.jsonl`, `labels_scaled.csv`) across 45 synthetic vendors per category (180 vendors total), 4 bill layout templates per category, Indian currency/date/time formats (`₹`/`Rs`, `dd/mm/yyyy`, `dd-Mon-yy`, `12h`/`24h`), CGST/SGST/rounding lines, and ~15% controlled OCR-style noise.
  - **Class balance**: `approve` 40.5% (809), `reject` 32.6% (653), `needs_more_info` 26.9% (538).
  - **Fields**: `claim_id`, `form` (`ClaimForm`), `bill_text`, `expected_decision`, `expected_rule`, `label_source`, `scenario`.
- **`label_source` meaning**:
  - `"by_construction"`: assigned from an independent expected-outcome table in the generator based on `policy/policy.md` (never by importing `claimchecker.policy` or `claimchecker.decide`).
  - `"human"`: reserved for human-verified labels. **Only the sealed test set (`data/test_sealed/`) and the 15% human review sample (`data/generated/human_review_sample.csv`, 300 claims) are for human verification.**

## 2. Assumed Relationships, Gaps & Biases
- **Employee & trip consistency**: 200 scaled employees (`ES001`–`ES200`) assigned grades `G1`–`G9`; clean claims have `trip_start <= bill_date <= trip_end <= submitted_on`, while `R07`/`R08` edge cases intentionally violate submission window or trip dates.
- **Fraud/edge patterns**: Includes two-meal same-day split-bill cap dodging (`R01`), exact/near-duplicates (`R06`), ~15% OCR noise, missing GST (`R05`), unreadable/mismatched totals (`R09`), and alcohol items (`R10`).
- **Known gaps & biases**: Scaled bills are template-rendered text rather than scanned real-world receipts; `by_construction` labels assume the generator's scenario mapping matches `policy/policy.md` until human-verified via `human_review_sample.csv`.

## 3. Leakage Check (`scripts/validate_dataset.py`)
- Validated against `data/test_sealed/claims_test.jsonl` (`n=39`) using:
  1. Normalised text SHA-256 hash comparison (`0` overlaps).
  2. `(lower(vendor), amount, bill_date)` tuple comparison (`0` overlaps).
- Scaled claims use dates `2025-01-01`–`2025-08-31` and `EC-`/`ES` employee IDs so they remain disjoint from the `2025-10`–`2025-11` sealed test set.

## 4. Claims History (`scripts/generate_history.py`, `scripts/load_db.py`)
- **Seed**: `SEED=42`, `--rows` flag (default `50,000`, optional `500,000` for index/partition evidence) -> `data/history.csv` (gitignored).
- **Distributions**: 250 employees (`E001`–`E250`) with per-employee spending multipliers (`0.75–1.35`), weekday seasonality (weekends at 25% rate), skewed vendor popularity, 5 deterministic `PLANTED_DUPLICATES`, and planted cap-hugging meals (`780–799`) + near-duplicates logged to `data/generated/history_planted_patterns.csv`.

## 5. Sealed Test Set (`data/test_sealed/`)
- Stratified split (`n=39`) locked by `data/sealed_manifest.json` and verified by `tests/test_sealed_integrity.py`. Never modified or tuned on.
