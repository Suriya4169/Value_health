"""Policy chunking + retrieval fallbacks (no Ollama, no DB)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from database.queries import InMemoryRepo
from ai.retriever import load_chunks
from ai.retriever import build_query, retrieve_policy_context
from ai.schemas import Category, ExtractedBill


def test_chunks_cover_all_active_rules_and_skip_reserved():
    ids = [c.rule_id for c in load_chunks()]
    assert ids == [f"R{i:02d}" for i in range(1, 12)] + ["PRECEDENCE"]
    assert all("airport trip" in c.body for c in load_chunks() if c.rule_id == "R02")


def test_retrieval_pins_decided_rule_first_without_embeddings():
    bill = ExtractedBill(category=Category.cab, amount=Decimal("450"), bill_date=date(2025, 11, 2))
    ctx = retrieve_policy_context(InMemoryRepo(), bill, "R02", k=3)
    assert ctx[0]["rule_id"] == "R02" and ctx[0]["method"] == "decided_rule"
    assert len({c["rule_id"] for c in ctx}) == len(ctx)


def test_query_describes_bill():
    q = build_query(ExtractedBill(category=Category.hotel, nights=2, amount=Decimal("9000")))
    assert "hotel" in q and "2 hotel nights" in q
