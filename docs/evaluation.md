# Evaluation Results & Error Analysis

All numbers below were produced by running `python -m evaluation.evaluate` against the frozen dev (`n=81`) and sealed test (`n=39`) splits generated with `SEED=42`.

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
   - Because `evaluation/evaluate.py` evaluates `test_sealed` in an isolated `InMemoryRepo` (without `dev` claims pre-loaded), `C058`'s daily meal total in isolation was Rs 420.00 (`<= 800`), so the system returned `approve / NONE` instead of `reject / R01`.
   - In production (or when all claims are persisted in PostgreSQL), the SQL `SUM(amount)` query sees both meals.
2. **Extraction / OCR limitations**:
   - The regex extractor handles structured/semi-structured text and `pdfplumber` text PDFs, but scanned image-only PDFs without embedded text require OCR or an LLM vision pass.
3. **Precedence**:
   - No precedence errors observed on `dev` or `test_sealed`; `reject` beats `needs_more_info` beats `approve` as documented in `policy/policy.md`.

## RAG retrieval (dev, `python -m evaluation.evaluate --retrieval`)

Question: for dev claims that violate a rule (`n=44`), is that rule among the top-3 policy chunks retrieved from the bill alone? The decided rule is *not* pinned here.

| Method | Recall@3 |
|---|---|
| Keyword overlap (no DB) | 68.2% |
| Postgres full-text (`tsvector`) | 79.5% |
| pgvector cosine (`nomic-embed-text`) | 54.5% |
| **pgvector + category scope filter** (what the API uses) | **93.2%** |

Plain vector search did *worse* than full-text search. The rule chunks are short and look alike ("exceeds Rs …", "is missing"), so a cab bill's nearest neighbour was often the hotel rule. Filtering candidates to the bill's category + general rules before ranking fixes that, and only then does semantic matching beat keywords. All 3 remaining misses are R06 duplicates: whether a bill is a duplicate depends on history, not on its wording.
