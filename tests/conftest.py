"""Tests never depend on a running Ollama: point it at a closed port (connection refused, instantly)."""
from __future__ import annotations

import pytest

from ai import llm


@pytest.fixture(autouse=True)
def _no_ollama(monkeypatch):
    monkeypatch.setattr(llm, "OLLAMA_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(llm, "EXTRACTOR_MODE", "hybrid")
    monkeypatch.setattr(llm, "LLM_EXPLAIN", True)
