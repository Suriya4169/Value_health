#!/bin/sh
# App container entrypoint. Each step is idempotent, so restarts are safe.
set -e
python -m database.load_data      # Member 2: wait for db, apply schema + functions, load 50k history
python -m ai.retriever index      # Member 1: embed policy rules into pgvector (skips unchanged rules)
python -m ai.llm                  # Member 1: warm up the local model (warns and continues if Ollama is down)
uvicorn backend.main:app --host 0.0.0.0 --port 8000 &
exec streamlit run frontend/app.py --server.address 0.0.0.0 --server.port 8501 --server.headless true
