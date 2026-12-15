"""FastAPI service for Expense Claim Checker."""
from __future__ import annotations

import logging
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, field_validator, model_validator

from claimchecker import config
from claimchecker.db.repo import ClaimRepository, InMemoryRepo, PgRepo
from claimchecker.decide.engine import decide
from claimchecker.extract.llm_extractor import extract_bill_with_llm_fallback
from claimchecker.policy.retriever import retrieve_rules
from claimchecker.schemas import ClaimForm, DecisionResult, ExtractedBill, Verdict

logger = logging.getLogger("claimchecker.api")

app = FastAPI(title="Expense Claim Checker", version=config.GIT_SHA)

_FALLBACK_REPO = InMemoryRepo()


def get_repo() -> ClaimRepository:
    if config.DATABASE_URL.strip():
        return PgRepo(config.DATABASE_URL.strip())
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


class ClaimDecisionResponse(BaseModel):
    claim_id: int
    decision: Verdict
    rule_id: str
    reason: str
    extracted_bill: ExtractedBill
    retrieved_rules: list[str]


@app.get("/")
def root() -> dict[str, str]:
    return {
        "service": "Expense Claim Checker",
        "docs": "/docs",
        "health": "/health",
        "version": "/version",
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/version")
def version() -> dict[str, str]:
    return {"commit_sha": config.GIT_SHA, "model_version": config.MODEL_VERSION}


@app.post("/claims", response_model=ClaimDecisionResponse, status_code=201)
def submit_claim(
    req: ClaimSubmitRequest,
    repo: ClaimRepository = Depends(get_repo),
) -> ClaimDecisionResponse:
    bill, used_llm = extract_bill_with_llm_fallback(req.bill_text)
    claim_id = repo.insert_claim(req.form, split=req.split)
    bill_id = repo.insert_bill(claim_id, bill)
    facts = repo.cross_claim_facts(claim_id, bill)
    if bill_id is None and not facts.is_duplicate:
        facts = facts.model_copy(update={"is_duplicate": True, "duplicate_of": "bills unique index"})

    applicable_rules = retrieve_rules(bill.category)
    result: DecisionResult = decide(req.form, bill, facts)
    evidence = {
        "bill_id": bill_id,
        "used_llm": used_llm,
        "retrieved_rules": applicable_rules,
        "facts": facts.model_dump(mode="json"),
        "extraction_notes": bill.extraction_notes,
    }
    repo.save_decision(claim_id, result, config.MODEL_VERSION, evidence)
    logger.info("claim_id=%s decision=%s rule_id=%s", claim_id, result.decision.value, result.rule_id)

    return ClaimDecisionResponse(
        claim_id=claim_id,
        decision=result.decision,
        rule_id=result.rule_id,
        reason=result.reason,
        extracted_bill=bill,
        retrieved_rules=applicable_rules,
    )


@app.get("/claims/{claim_id}")
def get_claim(
    claim_id: int,
    repo: ClaimRepository = Depends(get_repo),
) -> dict:
    record = repo.get_claim(claim_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Claim {claim_id} not found")
    return record
