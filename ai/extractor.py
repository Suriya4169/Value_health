"""Bill extraction: deterministic regex/heuristics, plus validated LLM extraction (local Ollama model).

Modes (ai.llm.EXTRACTOR_MODE):
  regex  - deterministic regex/heuristics only (extract_bill)
  llm    - LLM fields only (validated); regex is used only if Ollama is unreachable
  hybrid - regex first. Only if regex missed a field (or the total is unreadable) does the full LLM extraction run,
           filling the gaps; disagreements keep the regex value and are noted. A bill regex parsed completely
           only gets the narrow restricted-item check on its line items (if it has any). Most clean bills cost
           0 LLM calls.

The LLM never decides anything: it returns raw fields; arithmetic (total consistency) and format checks run in code.
Never raises on messy input."""
from __future__ import annotations

import re
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Optional, Tuple

from ai import llm, prompts
from ai.schemas import Category, ExtractedBill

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
    m = _CATEGORY_LABEL_RE.search(text)
    if m:
        val = m.group(1).strip().lower()
        for cat in Category:
            if val == cat.value:
                return cat
    low = text.lower()
    if any(k in low for k in ("irctc", "train", "pnr", "sleeper", "3ac", "2ac", "1ac")):
        return Category.train
    if any(k in low for k in ("hotel", "nights", "check-in", "residency", "suites", "inn")):
        return Category.hotel
    if any(k in low for k in ("cab", "taxi", "ride", "pickup", "drop", "uber", "ola")):
        return Category.cab
    if any(k in low for k in ("meal", "restaurant", "cafe", "tiffin", "lunch", "dinner", "food")):
        return Category.meal
    return None


def extract_text_from_pdf(pdf_path: str | Path) -> str:
    """Best-effort PDF text extraction using pdfplumber."""
    try:
        import pdfplumber

        with pdfplumber.open(str(pdf_path)) as pdf:
            return "\n".join((page.extract_text() or "") for page in pdf.pages)
    except Exception:
        return ""


def extract_text_from_pdf_bytes(data: bytes) -> str:
    """Best-effort text extraction from an uploaded PDF. Returns "" on any failure."""
    try:
        import io

        import pdfplumber

        with pdfplumber.open(io.BytesIO(data)) as pdf:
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


# ---- LLM extraction -----------------------------------------------------------------------------------------------

def _to_decimal(v: Any) -> Optional[Decimal]:
    if v is None or isinstance(v, bool):
        return None
    try:
        d = Decimal(str(v)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None
    return d if d >= 0 else None


_OCR_ONE = re.compile(r"(?<=[\d₹.,:])[lI|]|[lI|](?=[\d.,])")
_OCR_ZERO = re.compile(r"(?<=\d)[oO]|[oO](?=\d)")


def _ocr_digits(text: str) -> str:
    """Undo common OCR digit swaps next to digits: l/I/| -> 1, O -> 0."""
    return _OCR_ZERO.sub("0", _OCR_ONE.sub("1", text))


def _numbers_in(text: str) -> set[Decimal]:
    """All numbers printed on the bill (after OCR digit repair)."""
    text = _ocr_digits(text)
    return {d for d in (_to_decimal(m.replace(",", "")) for m in re.findall(r"\d[\d,]*(?:\.\d+)?", text)) if d is not None}


def _grounded_num(v: Any, numbers: set[Decimal]) -> Optional[Decimal]:
    """Hallucination guard for numbers: a 3B model will happily 'compute' a subtotal that is not on the bill."""
    d = _to_decimal(v)
    return d if d is not None and d in numbers else None


def _to_date(v: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(v)) if v else None
    except ValueError:
        return None


def _to_time(v: Any) -> Optional[time]:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(v or "").strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return time(int(m.group(1)), int(m.group(2)))


def _grounded(value: Optional[str], text: str) -> Optional[str]:
    """Hallucination guard: keep a copied string only if it actually appears in the bill."""
    if not value or not value.strip():
        return None
    return value.strip() if value.strip().lower() in text.lower() else None


def _total_consistent(total: Optional[Decimal], data: dict, numbers: set[Decimal]) -> bool:
    """Same tolerance as the regex extractor, but computed in code from the LLM's (grounded) raw numbers."""
    if total is None:
        return False
    sub, tax = _grounded_num(data.get("subtotal"), numbers), _grounded_num(data.get("tax"), numbers)
    if sub is not None and tax is not None and sub != total:
        return abs(sub + tax - total) <= Decimal("1.00")
    items = [a for a in (_grounded_num(i.get("amount"), numbers) for i in _items(data)) if a is not None]
    if items:
        return abs(sum(items, Decimal("0")) + (tax or Decimal("0")) - total) <= Decimal("1.00")
    return True


def _items(data: dict) -> list[dict]:
    return [i for i in data.get("line_items") or [] if isinstance(i, dict)]


def llm_restricted_items(descriptions: list[str]) -> Optional[list[str]]:
    """Line items the LLM classifies as alcohol/tobacco/personal; None if Ollama failed."""
    if not descriptions:
        return []
    out = llm.generate_json(prompts.restricted_prompt(descriptions), prompts.RESTRICTED_SCHEMA, prompts.RESTRICTED_PROMPT)
    if out is None:
        return None
    return [str(i.get("item")) for i in out.get("items", []) if isinstance(i, dict) and i.get("restricted") is True]


def llm_extract(text: str) -> Optional[ExtractedBill]:
    """Return a validated ExtractedBill from the LLM, or None if Ollama is unavailable."""
    data = llm.generate_json(prompts.extract_prompt(text), prompts.EXTRACT_SCHEMA, prompts.EXTRACT_SYSTEM)
    if data is None:
        return None
    notes: list[str] = []

    gst = _grounded(data.get("gst_number"), text)
    if gst and not _GST_RE.fullmatch(gst.upper()):
        notes.append(f"LLM GST '{gst}' failed format check")
        gst = None
    vendor = _grounded(data.get("vendor"), text)
    bill_number = _grounded(data.get("bill_number"), text)
    for name, raw, kept in (("vendor", data.get("vendor"), vendor), ("bill_number", data.get("bill_number"), bill_number)):
        if raw and not kept:
            notes.append(f"LLM {name} '{raw}' not found in bill text; dropped")

    try:
        category = Category(data["category"]) if data.get("category") else None
    except ValueError:
        category = None
    nights = data.get("nights")
    nights = nights if isinstance(nights, int) and not isinstance(nights, bool) else None
    numbers = _numbers_in(text)
    raw_total = str(data.get("total") or "")
    total = _grounded_num(re.sub(r"[^\d.]", "", _ocr_digits(raw_total).replace(",", "")) or None, numbers)
    if total is None:
        notes.append(f"LLM total '{raw_total}' unreadable or not on bill")
    restricted = llm_restricted_items([str(i.get("description", "")) for i in _items(data) if i.get("description")]) or []
    if restricted:
        notes.append(f"LLM flagged restricted items: {', '.join(restricted)}")

    return ExtractedBill(
        vendor=vendor,
        bill_number=bill_number,
        bill_date=_to_date(data.get("bill_date")),
        bill_time=_to_time(data.get("bill_time")),
        amount=total,
        category=category,
        gst_number=gst.upper() if gst else None,
        airport_trip=bool(data.get("airport_trip")),
        nights=nights,
        train_class=_grounded(data.get("train_class"), text),
        total_consistent=_total_consistent(total, data, numbers),
        has_restricted_items=bool(restricted),
        extraction_notes=notes,
    )


_MERGE_FIELDS = ("vendor", "bill_number", "bill_date", "bill_time", "amount", "category", "gst_number", "nights", "train_class")


def _merge(base: ExtractedBill, llm_bill: ExtractedBill) -> ExtractedBill:
    updates: dict[str, Any] = {}
    notes = list(base.extraction_notes)
    for f in _MERGE_FIELDS:
        b, m = getattr(base, f), getattr(llm_bill, f)
        if b is None and m is not None:
            updates[f] = m
            notes.append(f"{f} filled by LLM")
        elif b is not None and m is not None and str(b).lower() != str(m).lower():
            notes.append(f"{f}: regex '{b}' vs LLM '{m}' disagree; kept regex")
    # A total the regex could not read is not made consistent by the LLM unless it also produced the amount.
    if base.total_consistent is not True and "amount" in updates:
        updates["total_consistent"] = llm_bill.total_consistent
    # Restricted items: union. The LLM catches brand names (e.g. "Kingfisher Pint") the keyword list cannot.
    if llm_bill.has_restricted_items and not base.has_restricted_items:
        updates["has_restricted_items"] = True
    notes.extend(n for n in llm_bill.extraction_notes if n.startswith("LLM"))
    updates["extraction_notes"] = notes
    return base.model_copy(update=updates)


_ITEM_LINE_RE = re.compile(r"(?m)^\s*[-*•]\s+(.+?)\s+(?:Rs\.?|INR|₹)?\s*[\dlIO][\dlIO,]*(?:\.[\dlIO]{1,2})?\s*$")
_CATEGORY_FIELDS = {Category.hotel: "nights", Category.train: "train_class"}


def _regex_complete(bill: ExtractedBill) -> bool:
    core = ("vendor", "bill_number", "bill_date", "amount", "category", "gst_number")
    if any(getattr(bill, f) is None for f in core) or bill.total_consistent is not True:
        return False
    if bill.category == Category.cab and bill.bill_time is None and not bill.airport_trip:
        return False
    extra = _CATEGORY_FIELDS.get(bill.category)
    return extra is None or getattr(bill, extra) is not None


def _restricted_check_only(text: str, base: ExtractedBill) -> Tuple[ExtractedBill, bool]:
    items = [m.group(1).strip() for m in _ITEM_LINE_RE.finditer(text)]
    if not items or base.has_restricted_items:
        return base, False
    flagged = llm_restricted_items(items)
    if flagged is None:
        base.extraction_notes.append("LLM unavailable; used regex extraction")
        return base, False
    if not flagged:
        return base, True
    notes = [*base.extraction_notes, f"LLM flagged restricted items: {', '.join(flagged)}"]
    return base.model_copy(update={"has_restricted_items": True, "extraction_notes": notes}), True


def extract_bill_with_llm_fallback(text: str, mode: Optional[str] = None) -> Tuple[ExtractedBill, bool]:
    """Extract per `mode` (default ai.llm.EXTRACTOR_MODE). Returns (bill, used_llm). Never raises."""
    mode = (mode or llm.EXTRACTOR_MODE).lower()
    base = extract_bill(text)
    if mode == "regex" or not isinstance(text, str) or not text.strip():
        return base, False
    if mode == "hybrid" and _regex_complete(base):
        return _restricted_check_only(text, base)
    llm_bill = llm_extract(text)
    if llm_bill is None:
        base.extraction_notes.append("LLM unavailable; used regex extraction")
        return base, False
    if mode == "llm":
        return llm_bill, True
    return _merge(base, llm_bill), True
