"""LLM extraction guards: grounding, code-side arithmetic, hybrid merge, and Ollama-down fallback (Ollama mocked)."""
from __future__ import annotations

from datetime import date, time
from decimal import Decimal

from ai import llm, prompts
from ai.extractor import extract_bill_with_llm_fallback, llm_extract

MESSY = (
    "Vendor: Rapid Rides Co\n"
    "Bill #: SC-00003\n"
    "Date: 10-May-25\n"
    "Category: cab\n"
    "Time: l0:30\n"
    "Drop: Airport Terminal 2\n"
    "Total Amount: Rs l047.56\n"
    "GSTIN: 24AABCU9603R1ZM\n"
)


def _llm_answer(**overrides) -> dict:
    base = {
        "vendor": "Rapid Rides Co", "bill_number": "SC-00003", "bill_date": "2025-05-10", "bill_time": "10:30",
        "category": "cab", "gst_number": "24AABCU9603R1ZM", "total": "Rs 1047.56", "line_items": [],
        "subtotal": None, "tax": None, "airport_trip": True, "nights": None, "train_class": None,
    }
    return {**base, **overrides}


def _mock_llm(monkeypatch, answer: dict | None, restricted: list[str] | None = None):
    def fake_generate_json(prompt, schema, system=""):
        if schema is prompts.RESTRICTED_SCHEMA:
            return {"items": [{"item": i, "restricted": True} for i in (restricted or [])]}
        return answer
    monkeypatch.setattr(llm, "generate_json", fake_generate_json)


def test_llm_repairs_ocr_digits(monkeypatch):
    # "l047.56" / "l0:30" are OCR noise the regex cannot parse; the LLM's 1047.56 is grounded after l->1.
    _mock_llm(monkeypatch, _llm_answer())
    bill = llm_extract(MESSY)
    assert bill.amount == Decimal("1047.56")
    assert bill.bill_date == date(2025, 5, 10)
    assert bill.bill_time == time(10, 30)


def test_llm_copied_ocr_total_is_repaired(monkeypatch):
    text = MESSY.replace("Rs l047.56", "Rs 63O.00")
    _mock_llm(monkeypatch, _llm_answer(total="Rs 63O.00"))
    assert llm_extract(text).amount == Decimal("630.00")


def test_llm_number_not_on_bill_is_dropped(monkeypatch):
    _mock_llm(monkeypatch, _llm_answer(total="Rs 999.00"))
    bill = llm_extract(MESSY)
    assert bill.amount is None
    assert bill.total_consistent is False


def test_llm_hallucinated_vendor_and_bad_gst_dropped(monkeypatch):
    _mock_llm(monkeypatch, _llm_answer(vendor="Uber India", gst_number="NOT-A-GST"))
    bill = llm_extract(MESSY)
    assert bill.vendor is None
    assert bill.gst_number is None
    assert any("not found in bill text" in n for n in bill.extraction_notes)


def test_total_consistency_computed_in_code_not_trusted(monkeypatch):
    text = "Vendor: Bistro Verde\nCategory: meal\n- Red Wine Glass 420.00\n- Pasta 200.00\nTotal: Rs 520.00\n"
    answer = _llm_answer(vendor="Bistro Verde", total="Rs 520.00", subtotal=520.0, tax=0.0,
                         line_items=[{"description": "Red Wine Glass", "amount": 420.0},
                                     {"description": "Pasta", "amount": 200.0}])
    _mock_llm(monkeypatch, answer, restricted=["Red Wine Glass"])
    bill = llm_extract(text)
    assert bill.amount == Decimal("520.00")
    assert bill.total_consistent is False  # 420 + 200 != 520, even though the LLM "agreed" via subtotal
    assert bill.has_restricted_items is True


def test_hybrid_fills_gaps_keeps_regex_and_unions_restricted(monkeypatch):
    text = "Vendor: Bar One\nCategory: meal\nBill No: B-1\nDate: 2025-11-02\nGSTIN: 29ABCDE1234F1Z5\n" \
           "- Kingfisher Pint 350.00\nTotal: Rs 350.00\n"
    _mock_llm(monkeypatch, _llm_answer(vendor="Bar One", bill_number="B-1", bill_date="2025-11-02",
                                       category="meal", gst_number="29ABCDE1234F1Z5", total="Rs 350.00",
                                       bill_time=None, airport_trip=False,
                                       line_items=[{"description": "Kingfisher Pint", "amount": 350.0}]),
              restricted=["Kingfisher Pint"])
    bill, used_llm = extract_bill_with_llm_fallback(text, mode="hybrid")
    assert used_llm is True
    assert bill.vendor == "Bar One"
    assert bill.has_restricted_items is True  # brand name the keyword regex does not know


def test_ollama_down_falls_back_to_regex():
    # conftest points Ollama at a closed port
    bill, used_llm = extract_bill_with_llm_fallback("Vendor: X\nCategory: meal\nTotal: Rs 100.00\n", mode="hybrid")
    assert used_llm is False
    assert bill.amount == Decimal("100.00")
    assert any("LLM unavailable" in n for n in bill.extraction_notes)


def test_hybrid_skips_full_llm_when_regex_complete(monkeypatch):
    calls = []

    def fake_generate_json(prompt, schema, system=""):
        calls.append(schema is prompts.RESTRICTED_SCHEMA)
        return {"items": [{"item": "Old Monk large", "restricted": True}]}
    monkeypatch.setattr(llm, "generate_json", fake_generate_json)
    text = "Vendor: Bar One\nCategory: meal\nBill No: B-2\nDate: 2025-11-02\nGSTIN: 29ABCDE1234F1Z5\n" \
           "- Old Monk large 300.00\nTotal: Rs 300.00\n"
    bill, used_llm = extract_bill_with_llm_fallback(text, mode="hybrid")
    assert calls == [True]  # only the narrow restricted-item call, no full extraction
    assert used_llm is True and bill.has_restricted_items is True
