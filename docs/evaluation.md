# Evaluation Results & Error Analysis

All numbers below were produced by running `python -m claimchecker.eval.run_eval` (with `PYTHONPATH=src`) against the frozen dev (`n=81`) and sealed test (`n=39`) splits generated with `SEED=42`.

## Reproduce

From the repository root, run `make eval`. This evaluates the frozen dev and sealed test splits and rewrites `predictions/test_predictions.csv` with the sealed-test predictions. The majority baseline is selected from the dev labels and used for both splits; the amount-threshold baseline uses the fixed `$4,000` cutoff.

## Accuracy Summary

| Model / System | Dev Decision Acc (`n=81`) | Sealed Test Decision Acc (`n=39`) | Sealed Test Rule-ID Acc (`n=39`) |
|---|---|---|---|
| Majority-class baseline (`approve`) | 45.7% | 41.0% | — |
| Naive amount-threshold baseline (`> 4000 -> reject`) | 43.2% | 35.9% | — |
| **Full system (regex + rules + SQL/InMemory facts)** | **100.0%** | **97.4%** | **97.4%** |

Predictions on the sealed test set are saved in `predictions/test_predictions.csv`.

## Confusion Matrix (Sealed Test, `n=39`)

| Expected \\ Predicted | `approve` | `reject` | `needs_more_info` |
|---|---|---|---|
| `approve` | 16 | 0 | 0 |
| `reject` | 1 | 11 | 0 |
| `needs_more_info` | 0 | 0 | 11 |

## Error Buckets & Honest Failure Analysis

1. **Cross-claim split boundary (`1/39` on sealed test — `C058`)**:
   - `C058` is the second meal of a two-meal-same-day pair (`R01`), where the first meal was assigned to `dev` and `C058` was assigned to `test_sealed` by the stratified split.
   - Because `run_eval.py` evaluates `test_sealed` in an isolated `InMemoryRepo` (without `dev` claims pre-loaded), `C058`'s daily meal total in isolation was Rs 420.00 (`<= 800`), so the system returned `approve / NONE` instead of `reject / R01`.
   - In production (or when all claims are persisted in PostgreSQL), the SQL `SUM(amount)` query sees both meals.
2. **Extraction / OCR limitations**:
   - The regex extractor handles structured/semi-structured text and `pdfplumber` text PDFs, but scanned image-only PDFs without embedded text require OCR or an LLM vision pass.
3. **Precedence**:
   - No precedence errors observed on `dev` or `test_sealed`; `reject` beats `needs_more_info` beats `approve` as documented in `policy/policy.md`.
