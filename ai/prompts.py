"""Every prompt and JSON schema the AI module sends to the local LLM, in one place."""
from __future__ import annotations

from typing import Any

# ---- Bill extraction (ai/extractor.py) ----------------------------------------------------------------------------
_NULLABLE_STR = {"type": ["string", "null"]}
_NULLABLE_NUM = {"type": ["number", "null"]}

EXTRACT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "vendor": _NULLABLE_STR,
        "bill_number": _NULLABLE_STR,
        "bill_date": _NULLABLE_STR,
        "bill_time": _NULLABLE_STR,
        "category": {"type": ["string", "null"], "enum": ["meal", "cab", "hotel", "train", None]},
        "gst_number": _NULLABLE_STR,
        "total": _NULLABLE_STR,
        "line_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"description": {"type": "string"}, "amount": {"type": "number"}},
                "required": ["description", "amount"],
            },
        },
        "subtotal": _NULLABLE_NUM,
        "tax": _NULLABLE_NUM,
        "airport_trip": {"type": "boolean"},
        "nights": {"type": ["integer", "null"]},
        "train_class": _NULLABLE_STR,
    },
    "required": [
        "vendor", "bill_number", "bill_date", "bill_time", "category", "gst_number", "total",
        "line_items", "subtotal", "tax", "airport_trip", "nights", "train_class",
    ],
}

EXTRACT_SYSTEM = (
    "You extract fields from an Indian expense bill into JSON. Copy values exactly as printed; "
    "never invent a value - use null when a field is absent or illegible. "
    "bill_date as YYYY-MM-DD, bill_time as 24-hour HH:MM (the ride/pickup/bill time). "
    "category is one of meal, cab, hotel, train. gst_number is the 15-character GSTIN. "
    'total is the final payable amount copied exactly as printed (e.g. "Rs 1,250.00"), null if illegible. '
    "line_items are the itemised charges (not the total). "
    "airport_trip is true only if pickup or drop is an airport. nights is the hotel night count. "
    "train_class is the travel class code (e.g. SL, 3A, 2A, 1A, CC, EC)."
)

# A separate, narrow call: a 3B model misses alcohol when it is one of 15 fields, but not when it is the only task.
RESTRICTED_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"item": {"type": "string"}, "restricted": {"type": "boolean"}},
                "required": ["item", "restricted"],
            },
        }
    },
    "required": ["items"],
}
RESTRICTED_PROMPT = (
    "You audit expense bill line items for a company reimbursement policy. Mark an item restricted=true "
    "if it is an alcoholic drink (wine, beer, spirits, cocktails, brand-name liquor), tobacco, or a personal "
    "non-business purchase (spa, toiletries, cosmetics, gifts, minibar alcohol). Food, soft drinks, tea, "
    "coffee, rooms, fares and taxes are NOT restricted."
)


# ---- Decision explanation (ai/decision_engine.py) ------------------------------------------------------------------
EXPLAIN_SYSTEM = (
    "You are a finance reviewer writing to an employee about their expense claim. The decision is final and "
    "already made. Write ONE or two short sentences: what was decided, which rule, why, and (if not approved) "
    "exactly what the employee should do next. Use only the facts and the single policy rule given; do not "
    "mention any other rule and do not invent numbers."
)


def extract_prompt(bill_text: str) -> str:
    return f"BILL TEXT:\n{bill_text[:4000]}"


def restricted_prompt(descriptions: list[str]) -> str:
    return "LINE ITEMS:\n" + "\n".join(descriptions)


def explain_prompt(decision: str, rule_id: str, reason: str, bill_summary: str, notes: str, rule_text: str) -> str:
    return (
        f"Decision: {decision}\nRule: {rule_id}\nEngine reason: {reason}\n"
        f"Bill: {bill_summary}\nExtraction notes: {notes}\n"
        f"Policy rule:\n{rule_text}\n\nExplanation:"
    )
