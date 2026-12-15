"""Optional LLM-assisted second pass for bill extraction (disabled when LLM_API_KEY is blank)."""
from __future__ import annotations

import json
import os
import re
from typing import Tuple

import httpx
from pydantic import ValidationError

from claimchecker.extract.extractor import extract_bill
from claimchecker.schemas import ExtractedBill


def _strip_json_fences(raw: str) -> str:
    cleaned = raw.strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if m:
        return m.group(1)
    return cleaned


def extract_bill_with_llm_fallback(text: str) -> Tuple[ExtractedBill, bool]:
    """Run regex extraction first; if LLM_API_KEY is set and fields are missing, try LLM.

    Supports Groq (gsk_*) and OpenAI-compatible endpoints via LLM_BASE_URL / LLM_MODEL.
    Returns (ExtractedBill, used_llm). Never raises.
    """
    base = extract_bill(text)
    api_key = os.getenv("LLM_API_KEY", "").strip()
    if not api_key:
        return base, False

    is_groq = api_key.startswith("gsk_")
    base_url = os.getenv("LLM_BASE_URL", "").strip() or (
        "https://api.groq.com/openai/v1" if is_groq else "https://api.openai.com/v1"
    )
    default_model = "llama-3.1-8b-instant" if is_groq else "gpt-4o-mini"
    model = os.getenv("LLM_MODEL", "").strip() or default_model

    missing_core = any(
        getattr(base, f) is None for f in ("vendor", "bill_date", "amount", "gst_number", "category")
    )
    if not missing_core:
        return base, False

    prompt = (
        "Extract bill fields as a single JSON object with keys: vendor, bill_number, "
        "bill_date (YYYY-MM-DD), bill_time (HH:MM), amount (number), "
        "category (meal|cab|hotel|train), gst_number, airport_trip (bool), nights (int), "
        "train_class, has_restricted_items (bool). Return JSON only, null if unknown.\n\n"
        "BILL TEXT:\n" + text[:3000]
    )
    try:
        resp = httpx.post(
            f"{base_url.rstrip('/')}/chat/completions",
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
        data = json.loads(_strip_json_fences(content))
        updates = {}
        for key, value in data.items():
            if (
                key not in ExtractedBill.model_fields
                or getattr(base, key) is not None
                or value is None
            ):
                continue
            try:
                validated = ExtractedBill.model_validate({key: value})
            except ValidationError:
                continue
            updates[key] = getattr(validated, key)
        if updates:
            merged = base.model_copy(update=updates)
            merged.extraction_notes.append("Filled missing fields via LLM fallback")
            return merged, True
    except Exception as exc:
        base.extraction_notes.append(f"LLM fallback skipped: {type(exc).__name__}")
    return base, False
