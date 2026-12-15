.PHONY: setup up seed test run eval lint data-check
setup:
	python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
up:
	docker compose up -d db
seed:            ## M1: schema + 50k history; M2: claims + split
	python scripts/generate_history.py && python scripts/generate_claims.py && python scripts/load_db.py
test:
	pytest -q
run:
	uvicorn claimchecker.api.main:app --reload --app-dir src
eval:
	PYTHONPATH=src python -m claimchecker.eval.run_eval
lint:
	ruff check src tests scripts
data-check:
	PYTHONPATH=src python scripts/generate_boundary_claims.py && PYTHONPATH=src python scripts/generate_claims.py && PYTHONPATH=src python scripts/validate_dataset.py
