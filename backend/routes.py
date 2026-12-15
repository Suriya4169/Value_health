"""Claim and policy endpoints. Glue between the AI module (ai/) and the database layer (database/).

Per claim: store the claim -> ai.decision_engine.review_claim (extraction, rules, RAG, explanation), which asks the
database for cross-claim facts via submit_bill -> store decision + audit in one transaction (record_decision).
"""
from __future__ import annotations

import json
import logging
import os
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, ValidationError, field_validator, model_validator

from ai import llm
from ai.decision_engine import ClaimReview, review_claim
from ai.extractor import extract_text_from_pdf_bytes
from ai.retriever import load_chunks
from ai.schemas import ClaimForm, DecisionResult, ExtractedBill
from database.connection import DATABASE_URL
from database.queries import ClaimRepository, InMemoryRepo, PgRepo

logger = logging.getLogger("backend.routes")
router = APIRouter()

_FALLBACK_REPO = InMemoryRepo()
MAX_UPLOAD_BYTES = 5 * 1024 * 1024


def get_repo() -> ClaimRepository:
    if DATABASE_URL:
        return PgRepo(DATABASE_URL)
    return _FALLBACK_REPO


class ClaimSubmitRequest(BaseModel):
    form: ClaimForm
    bill_text: str
    split: Literal["dev", "test", "prod"] = "prod"

    @field_validator("bill_text")
    @classmethod
    def _non_empty_bill(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("bill_text must not be empty")
        return v

    @model_validator(mode="after")
    def _validate_trip_dates(self) -> "ClaimSubmitRequest":
        if self.form.trip_end < self.form.trip_start:
            raise ValueError("trip_end must be >= trip_start")
        return self


class ClaimDecisionResponse(ClaimReview):
    claim_id: int


def _process(form: ClaimForm, bill_text: str, split: str, repo: ClaimRepository) -> ClaimDecisionResponse:
    claim_id = repo.insert_claim(form, split=split)
    stored: dict = {}

    def facts_for(bill: ExtractedBill):
        stored["bill_id"], facts = repo.submit_bill(claim_id, bill)  # db container: duplicate + meal total
        return facts

    review = review_claim(form, bill_text, facts_for, repo)
    result = DecisionResult(decision=review.decision, rule_id=review.rule_id, reason=review.reason)
    model_version = os.getenv("MODEL_VERSION", f"rules-v1.0+{llm.LLM_MODEL}+{llm.EMBED_MODEL}")
    evidence = {
        "bill_id": stored.get("bill_id"),
        "used_llm": review.used_llm,
        "extractor_mode": llm.EXTRACTOR_MODE,
        "retrieved_rules": review.retrieved_rules,
        "policy_context": [{"rule_id": p["rule_id"], "method": p.get("method"), "score": p.get("score")}
                           for p in review.policy_context],
        "facts": review.facts.model_dump(mode="json"),
        "extraction_notes": review.extracted_bill.extraction_notes,
        "explanation": review.explanation,
    }
    repo.save_decision(claim_id, result, model_version, evidence)
    logger.info("claim_id=%s decision=%s rule_id=%s used_llm=%s",
                claim_id, review.decision.value, review.rule_id, review.used_llm)
    return ClaimDecisionResponse(claim_id=claim_id, **review.model_dump())


@router.post("/claims", response_model=ClaimDecisionResponse, status_code=201, tags=["claims"])
def submit_claim(req: ClaimSubmitRequest, repo: ClaimRepository = Depends(get_repo)) -> ClaimDecisionResponse:
    return _process(req.form, req.bill_text, req.split, repo)


@router.post("/claims/file", response_model=ClaimDecisionResponse, status_code=201, tags=["claims"])
async def submit_claim_file(
    form_json: str = Form(..., description="ClaimForm as JSON"),
    bill: UploadFile = File(..., description="Bill as .txt or .pdf"),
    repo: ClaimRepository = Depends(get_repo),
) -> ClaimDecisionResponse:
    try:
        form = ClaimForm.model_validate(json.loads(form_json))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise HTTPException(status_code=422, detail=f"invalid form_json: {exc}") from exc
    if form.trip_end < form.trip_start:
        raise HTTPException(status_code=422, detail="trip_end must be >= trip_start")
    raw = await bill.read()
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="bill file larger than 5 MB")
    name = (bill.filename or "").lower()
    if name.endswith(".pdf") or raw[:5] == b"%PDF-":
        text = extract_text_from_pdf_bytes(raw)
    else:
        text = raw.decode("utf-8", errors="replace")
    if not text.strip():
        raise HTTPException(status_code=422, detail="could not read any text from the bill file")
    return _process(form, text, "prod", repo)


@router.get("/claims", tags=["claims"])
def list_claims(
    employee_id: Optional[str] = None,
    start: Optional[date] = None,
    end: Optional[date] = None,
    limit: int = Query(50, ge=1, le=500),
    repo: ClaimRepository = Depends(get_repo),
) -> list[dict]:
    return repo.list_claims(employee_id, start, end, limit)


@router.get("/claims/{claim_id}", tags=["claims"])
def get_claim(claim_id: int, repo: ClaimRepository = Depends(get_repo)) -> dict:
    record = repo.get_claim(claim_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Claim {claim_id} not found")
    return record


@router.get("/policy", tags=["policy"])
def list_policy() -> list[dict]:
    """All policy rules as indexed for retrieval."""
    return [{"rule_id": c.rule_id, "scope": c.scope, "body": c.body} for c in load_chunks()]


@router.get("/policy/search", tags=["policy"])
def search_policy(
    q: str = Query(..., min_length=2, max_length=500),
    category: Optional[Literal["meal", "cab", "hotel", "train"]] = None,
    k: int = Query(3, ge=1, le=12),
    repo: ClaimRepository = Depends(get_repo),
) -> list[dict]:
    """The RAG retrieval step on its own: pgvector (scoped to category) or full-text/keyword fallback."""
    vec = llm.embed([f"search_query: {q}"])
    return repo.search_policy(q, vec[0] if vec else None, k, category)
