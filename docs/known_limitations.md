# Known Limitations

1. **Synthetic data**: All bills, employees, GST numbers, and 50,000 history rows are synthetically generated (`SEED=42`); real-world vendor/receipt layouts vary more widely.
2. **Image-only PDFs**: `extract_text_from_pdf` uses `pdfplumber`, which extracts embedded text from PDFs. Scanned image-only PDFs without OCR text are not supported without an external OCR/vision step.
3. **Optional LLM fallback**: `src/claimchecker/extract/llm_extractor.py` is disabled when `LLM_API_KEY` is blank and runs in deterministic rules-only mode.
4. **PostgreSQL runtime**: `PgRepo` and `db/migrations/001_indexes.sql` require a running PostgreSQL instance (`docker compose up -d db`). When `DATABASE_URL` is unset, the API and evaluation harness fall back to `InMemoryRepo` and `test_db_constraints.py` is skipped.
5. **Cross-split evaluation**: Stratified splitting (`scripts/split_testset.py`) can separate a same-day meal pair across `dev` and `test_sealed` (observed once on `C058`).
