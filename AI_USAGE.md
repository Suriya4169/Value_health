# AI usage
Tools used: Antigravity coding agent (for skeleton completion, test generation, dataset scaling, and CI debugging).

## 3 places the agent was wrong (or caught an issue)
| # | Member | What went wrong | How we caught it | Fix |
|---|---|---|---|---|
| 1 | Solo | Skeleton `ExtractedBill` in `src/claimchecker/schemas.py` had no field for `R10` (alcohol/personal items), so `r10_restricted_items` could not be a pure function of `(form, bill, facts)`. | Contract review against `policy/policy.md` in Phase 1. | Added `has_restricted_items: bool = False` to `ExtractedBill` and alcohol keyword detection to `extractor.py`. |
| 2 | Solo | `Makefile` `eval` target invoked `python -m claimchecker.eval.run_eval` without `PYTHONPATH=src`, raising `ModuleNotFoundError: No module named 'claimchecker'`. | Live run & debug of `make eval` / CLI commands. | Updated `Makefile` `eval` and `data-check` targets to set `PYTHONPATH=src`. |
| 3 | Solo | `scripts/split_testset.py` wrote CRLF line endings on Windows while Git committed LF, causing `tests/test_sealed_integrity.py` SHA-256 checks to fail on Ubuntu GitHub Actions CI. | Checked GitHub Actions run status (`failure` on `pytest`) and ran `git ls-files --eol data/test_sealed/`. | Added `.gitattributes` (`eol=lf`) and updated `split_testset.py` to write explicit LF bytes (`\n`). |
