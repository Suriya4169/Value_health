"""Tests for the optional LLM bill-extraction fallback."""
from __future__ import annotations

from datetime import date
from unittest.mock import Mock

from claimchecker.extract.llm_extractor import extract_bill_with_llm_fallback
from claimchecker.schemas import Category


def test_fallback_validates_fields_and_keeps_valid_values(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    response = Mock()
    response.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": (
                        '{"vendor":"Cafe","bill_date":"2025-11-02",'
                        '"amount":"not-an-amount","category":"meal"}'
                    )
                }
            }
        ]
    }
    monkeypatch.setattr(
        "claimchecker.extract.llm_extractor.httpx.post", Mock(return_value=response)
    )

    bill, used_llm = extract_bill_with_llm_fallback("")

    assert used_llm is True
    assert bill.vendor == "Cafe"
    assert bill.bill_date == date(2025, 11, 2)
    assert bill.amount is None
    assert bill.category == Category.meal