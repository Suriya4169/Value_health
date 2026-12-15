.PHONY: setup up down data seed test lint run ui eval eval-dev eval-retrieval explain
export PYTHONPATH := .

setup:           ## local venv with pinned deps
	python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
up:              ## db + app containers (see docs/runbook.md for the Ollama host setup)
	docker compose up -d --build
down:
	docker compose down

# Member 2 - data + database
data:            ## 50k history + messy/boundary claims (seeded)
	python data/generate.py && python data/generate_boundary_claims.py && python data/generate_claims.py
seed:            ## schema + functions + history into the running db
	python -m database.load_data
explain:         ## before/after query plans -> database/explain/
	python -m database.queries explain

# Member 3 - app + evaluation
run:
	uvicorn backend.main:app --reload
ui:
	streamlit run frontend/app.py
eval:            ## dev + sealed test, writes predictions/test_predictions.csv
	python -m evaluation.evaluate
eval-dev:        ## dev only - use while tuning
	python -m evaluation.evaluate --dev-only
eval-retrieval:  ## RAG recall@3 on dev (needs DATABASE_URL + Ollama)
	python -m evaluation.evaluate --retrieval

test:
	pytest -q
lint:
	ruff check ai database data backend frontend evaluation tests
