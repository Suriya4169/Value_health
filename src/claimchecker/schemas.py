"""SHARED CONTRACT. Frozen by 11:00. Changes only via PR approved by all 3 members."""
from __future__ import annotations
from datetime import date, time
from decimal import Decimal
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field

class Category(str, Enum):
    meal = "meal"
    cab = "cab"
    hotel = "hotel"
    train = "train"


class Verdict(str, Enum):
    approve = "approve"
    reject = "reject"
    needs_more_info = "needs_more_info"

class ExtractedBill(BaseModel):          # M2 produces
    vendor: Optional[str] = None
    bill_number: Optional[str] = None
    bill_date: Optional[date] = None
    bill_time: Optional[time] = None
    amount: Optional[Decimal] = None
    category: Optional[Category] = None
    gst_number: Optional[str] = None
    airport_trip: bool = False
    nights: Optional[int] = None
    train_class: Optional[str] = None
    total_consistent: Optional[bool] = None   # False/None => R09
    has_restricted_items: bool = False        # True => R10 (alcohol / personal items)
    extraction_notes: list[str] = Field(default_factory=list)

class ClaimForm(BaseModel):
    employee_id: str
    grade: str
    trip_purpose: Optional[str] = None
    trip_start: date
    trip_end: date
    submitted_on: date
    prior_approval_ref: Optional[str] = None
    manager_note: Optional[str] = None        # kickoff rule candidate

class CrossClaimFacts(BaseModel):         # M1 computes in SQL, M3 consumes
    meal_total_that_day: Decimal = Decimal(0)   # includes this bill
    is_duplicate: bool = False
    duplicate_of: Optional[str] = None

class DecisionResult(BaseModel):          # M3 produces
    decision: Verdict
    rule_id: str                           # e.g. "R01" or "NONE"
    reason: str                            # one line
