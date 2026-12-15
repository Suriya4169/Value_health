"""FastAPI app: service endpoints (health, readiness, version) + the claim and policy routes (backend/routes.py).

Run: uvicorn backend.main:app --port 8000   (OpenAPI docs at /docs)
"""
from __future__ import annotations

import logging
import os

from fastapi import Depends, FastAPI, HTTPException

from ai import llm
from backend.routes import get_repo, router
from database.queries import ClaimRepository, PgRepo

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("backend")

GIT_SHA = os.getenv("GIT_SHA", "dev")
MODEL_VERSION = os.getenv("MODEL_VERSION", f"rules-v1.0+{llm.LLM_MODEL}+{llm.EMBED_MODEL}")

app = FastAPI(
    title="Expense Claim Checker",
    version=GIT_SHA,
    description="Checks expense bills against the reimbursement policy (policy/policy.md).",
)
app.include_router(router)


@app.get("/", tags=["service"])
def root() -> dict[str, str]:
    return {
        "service": "Expense Claim Checker",
        "docs": "/docs",
        "health": "/health",
        "ready": "/ready",
        "version": "/version",
        "dashboard": "http://localhost:8501",
    }


@app.get("/health", tags=["service"])
def health() -> dict[str, str]:
    """Liveness: the process is up."""
    return {"status": "ok"}


@app.get("/ready", tags=["service"])
def ready(repo: ClaimRepository = Depends(get_repo)) -> dict:
    """Readiness: can we reach the db container and the local LLM? Ollama down = degraded (regex-only)."""
    db_ok = True
    if isinstance(repo, PgRepo):
        try:
            db_ok = repo.ping()
        except Exception as exc:
            logger.warning("db not ready: %s", type(exc).__name__)
            db_ok = False
    llm_ok = llm.is_up()
    status = "ok" if db_ok and llm_ok else ("degraded" if db_ok else "down")
    if status == "down":
        raise HTTPException(status_code=503, detail={"database": db_ok, "ollama": llm_ok})
    return {"status": status, "database": db_ok, "ollama": llm_ok}


@app.get("/version", tags=["service"])
def version() -> dict[str, str]:
    return {"commit_sha": GIT_SHA, "model_version": MODEL_VERSION}
