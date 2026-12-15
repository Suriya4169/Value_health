"""Optional LLM-assisted second pass for bill extraction (disabled when LLM_API_KEY is blank)."""
from __future__ import annotations

import json
import os
from typing import Tuple

import httpx

from claimchecker.extract.extractor import extract_bill
from claimchecker.schemas import ExtractedBill


def extract_bill_with_llm_fallback(text: str) -> Tuple[ExtractedBill, bool]:
    """Run regex extraction first; if LLM_API_KEY is set and fields are missing, try LLM.

    Returns (ExtractedBill, used_llm). Never raises.
    """
    base = extract_bill(text)
    api_key = os.getenv("LLM_API_KEY", "").strip()
    model = os.getenv("LLM_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    if not api_key:
        return base, False

    missing_core = any(
        getattr(base, f) is None for f in ("vendor", "bill_date", "amount", "gst_number", "category")
    )
    if not missing_core:
        return base, False

    prompt = (
        "Extract bill fields as JSON with keys: vendor, bill_number, bill_date (YYYY-MM-DD), "
        "bill_time (HH:MM), amount (number), category (meal|cab|hotel|train), gst_number, "
        "airport_trip (bool), nights (int), train_class, has_restricted_items (bool). "
        "Use null if unknown.\n\nBILL TEXT:\n" + text[:3000]
    )
    try:
        resp = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0,
            },
            timeout=10.0,
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        data = json.loads(content)
        updates = {
            k: v
            for k, v in data.items()
            if k in ExtractedBill.model_fields and getattr(base, k) is None and v is not None
        }
        if updates:
            merged = base.model_copy(update=updates)
            merged.extraction_notes.append("Filled missing fields via LLM fallback")
            return merged, True
    except Exception as exc:
        base.extraction_notes.append(f"LLM fallback skipped: {type(exc).__name__}")
    return base, False
