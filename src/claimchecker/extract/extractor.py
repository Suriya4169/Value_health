"""Deterministic regex/heuristic bill extractor. Never raises on messy input."""
from __future__ import annotations

import re
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional

from claimchecker.schemas import Category, ExtractedBill

_GST_RE = re.compile(r"\b([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")
_VENDOR_LABEL_RE = re.compile(r"(?im)^(?:vendor|merchant|restaurant|hotel|operator)\s*[:\-]\s*(.+)$")
_BILL_NO_RE = re.compile(
    r"(?im)^(?:bill\s*(?:no|number|#)|invoice\s*(?:no|number|#)|inv\s*#|receipt\s*(?:no|#))\s*[:\-]?\s*([A-Z0-9\-/]+)"
)
_DATE_RE = re.compile(
    r"(?im)(?:date\s*[:\-]\s*)?(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4}|\d{2}-\d{2}-\d{4})"
)
_TIME_RE = re.compile(
    r"(?im)(?:time|pickup|ride\s*time)\s*[:\-]\s*(\d{1,2}:\d{2}(?:\s*[AP]M)?)"
)
_TOTAL_RE = re.compile(
    r"(?im)^(?:grand\s*total|total\s*amount|net\s*payable|total)\s*[:\-]\s*(?:Rs\.?|INR|₹)?\s*([^\r\n]+)$"
)
_SUBTOTAL_RE = re.compile(
    r"(?im)^(?:sub\s*total|subtotal|base\s*fare|room\s*charges)\s*[:\-]\s*(?:Rs\.?|INR|₹)?\s*([0-9,]+(?:\.[0-9]{1,2})?)"
)
_TAX_RE = re.compile(
    r"(?im)^(?:tax|gst|cgst\+sgst)\s*[:\-]\s*(?:Rs\.?|INR|₹)?\s*([0-9,]+(?:\.[0-9]{1,2})?)"
)
_LINE_ITEM_RE = re.compile(
    r"(?im)^\s*[-*]\s+.+?\s+(?:Rs\.?|INR|₹)?\s*([0-9,]+(?:\.[0-9]{1,2})?)\s*$"
)
_CATEGORY_LABEL_RE = re.compile(r"(?im)^category\s*[:\-]\s*(\w+)")
_NIGHTS_RE = re.compile(r"(?im)(?:nights\s*[:\-]\s*(\d+)|\b(\d+)\s+nights?\b)")
_TRAIN_CLASS_RE = re.compile(
    r"(?im)(?:class\s*[:\-]\s*|\b)(Sleeper|SL|3AC|3A|2AC|2A|1AC|1A|CC|EC)\b"
)
_RESTRICTED_RE = re.compile(
    r"(?i)\b(beer|wine|whisky|whiskey|vodka|rum|alcohol|liquor|cocktail|cigarette|tobacco|personal\s+items?|toiletries|spa)\b"
)
_AIRPORT_RE = re.compile(r"(?i)\b(airport|terminal\s*[1-4]?|t[1-3]\s+arrival|t[1-3]\s+departure)\b")


def _parse_date(raw: str) -> Optional[date]:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except ValueError:
            continue
    return None


def _parse_time(raw: str) -> Optional[time]:
    cleaned = raw.strip().upper()
    for fmt in ("%H:%M", "%I:%M %p", "%I:%M%p"):
        try:
            return datetime.strptime(cleaned, fmt).time()
        except ValueError:
            continue
    return None


def _parse_decimal(raw: str) -> Optional[Decimal]:
    cleaned = raw.replace(",", "").strip()
    m = re.match(r"^([0-9]+(?:\.[0-9]{1,2})?)$", cleaned)
    if not m:
        return None
    try:
        return Decimal(m.group(1))
    except InvalidOperation:
        return None



def _infer_category(text: str) -> Optional[Category]:
    aliases = {
        "meal": Category.meal,
        "meals": Category.meal,
        "food": Category.meal,
        "restaurant": Category.meal,
        "hotel": Category.hotel,
        "hotels": Category.hotel,
        "accommodation": Category.hotel,
        "cab": Category.cab,
        "cabs": Category.cab,
        "taxi": Category.cab,
        "train": Category.train,
        "trains": Category.train,
        "railway": Category.train,
    }

    # Prioritize explicitly provided categories.
    m = _CATEGORY_LABEL_RE.search(text)
    if m:
        val = m.group(1).strip().lower()
        if val in aliases:
            return aliases[val]

    low = text.lower()

    # Match complete words rather than substrings.
    def matches(keywords):
        return any(
            re.search(r"\b" + re.escape(k) + r"\b", low)
            for k in keywords
        )

    if matches(("irctc", "train", "pnr", "sleeper",
                "3ac", "2ac", "1ac")):
        return Category.train

    if matches(("nights", "night", "check-in",
                "room charges", "check-out")):
        return Category.hotel

    if matches(("cab", "taxi", "ride", "pickup",
                "drop", "uber", "ola")):
        return Category.cab

    if matches(("meal", "meals", "restaurant", "cafe",
                "tiffin", "lunch", "dinner",
                "breakfast", "food")):
        return Category.meal

    if matches(("hotel", "hotels", "residency",
                "suites", "inn")):
        return Category.hotel

    return None


def extract_text_from_pdf(pdf_path: str | Path) -> str:
    """Best-effort PDF text extraction using pdfplumber."""
    try:
        import pdfplumber

        with pdfplumber.open(str(pdf_path)) as pdf:
            return "\n".join((page.extract_text() or "") for page in pdf.pages)
    except Exception:
        return ""


def extract_bill(text: str) -> ExtractedBill:
    """Parse bill text into ExtractedBill using regex/heuristics. Never raises."""
    notes: list[str] = []
    if not isinstance(text, str) or not text.strip():
        return ExtractedBill(
            total_consistent=False,
            extraction_notes=["Empty or non-text bill input"],
        )

    vendor: Optional[str] = None
    vm = _VENDOR_LABEL_RE.search(text)
    if vm:
        vendor = vm.group(1).strip()
    else:
        for line in text.splitlines():
            s = line.strip()
            if s and not re.match(r"(?i)^(tax\s+invoice|invoice|receipt|bill)$", s):
                vendor = s[:80]
                break
    if not vendor:
        notes.append("Missing vendor")

    bm = _BILL_NO_RE.search(text)
    bill_number = bm.group(1).strip() if bm else None
    if not bill_number:
        notes.append("Missing bill_number")

    bill_date: Optional[date] = None
    for dm in _DATE_RE.finditer(text):
        bill_date = _parse_date(dm.group(1))
        if bill_date is not None:
            break
    if bill_date is None:
        notes.append("Missing or unparseable bill_date")

    bill_time: Optional[time] = None
    tm = _TIME_RE.search(text)
    if tm:
        bill_time = _parse_time(tm.group(1))

    gm = _GST_RE.search(text.upper())
    gst_number = gm.group(1) if gm else None
    if not gst_number:
        notes.append("Missing GST number")

    category = _infer_category(text)
    if category is None:
        notes.append("Could not infer category")

    amount: Optional[Decimal] = None
    total_consistent: Optional[bool] = None
    tot_matches = list(_TOTAL_RE.finditer(text))
    if tot_matches:
        raw_tot = tot_matches[-1].group(1).strip()
        if any(tok in raw_tot.lower() for tok in ("unreadable", "???", "n/a", "blur")):
            notes.append("Unreadable total")
            total_consistent = False
        else:
            amount = _parse_decimal(raw_tot)
            if amount is None:
                notes.append(f"Unparseable total: {raw_tot}")
                total_consistent = False
    else:
        notes.append("Missing total amount")
        total_consistent = False

    if amount is not None:
        line_vals = [_parse_decimal(m.group(1)) for m in _LINE_ITEM_RE.finditer(text)]
        valid_lines = [v for v in line_vals if v is not None]
        sub_m = _SUBTOTAL_RE.search(text)
        tax_m = _TAX_RE.search(text)
        if sub_m and tax_m:
            sub_v = _parse_decimal(sub_m.group(1))
            tax_v = _parse_decimal(tax_m.group(1))
            if sub_v is not None and tax_v is not None:
                if abs((sub_v + tax_v) - amount) <= Decimal("1.00"):
                    total_consistent = True
                else:
                    total_consistent = False
                    notes.append(f"Subtotal+Tax ({sub_v + tax_v}) != Total ({amount})")
        elif valid_lines:
            tax_v = _parse_decimal(tax_m.group(1)) if tax_m else Decimal("0")
            line_sum = sum(valid_lines, Decimal("0")) + (tax_v or Decimal("0"))
            if abs(line_sum - amount) <= Decimal("1.00"):
                total_consistent = True
            else:
                total_consistent = False
                notes.append(f"Line items sum ({line_sum}) != Total ({amount})")
        else:
            total_consistent = True

    nights: Optional[int] = None
    nm = _NIGHTS_RE.search(text)
    if nm:
        nights = int(nm.group(1) or nm.group(2))

    train_class: Optional[str] = None
    tcm = _TRAIN_CLASS_RE.search(text)
    if tcm:
        train_class = tcm.group(1)

    airport_trip = bool(_AIRPORT_RE.search(text))
    has_restricted_items = bool(_RESTRICTED_RE.search(text))
    if has_restricted_items:
        notes.append("Detected restricted alcohol/personal item keyword")

    return ExtractedBill(
        vendor=vendor,
        bill_number=bill_number,
        bill_date=bill_date,
        bill_time=bill_time,
        amount=amount,
        category=category,
        gst_number=gst_number,
        airport_trip=airport_trip,
        nights=nights,
        train_class=train_class,
        total_consistent=total_consistent,
        has_restricted_items=has_restricted_items,
        extraction_notes=notes,
    )
