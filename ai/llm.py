"""Local LLM client (Ollama): structured generation, free text, embeddings. Never raises: failures return None.

Settings come from the environment (see .env.example). Run `python -m ai.llm` to load the model into memory.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any, Optional

import httpx
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger("ai.llm")

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5:3b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "60"))
EXTRACTOR_MODE = os.getenv("EXTRACTOR_MODE", "hybrid")  # regex | llm | hybrid (see ai/extractor.py)
LLM_EXPLAIN = os.getenv("LLM_EXPLAIN", "true").lower() == "true"


def _post(path: str, payload: dict) -> Optional[dict]:
    try:
        resp = httpx.post(OLLAMA_URL.rstrip("/") + path, json=payload, timeout=OLLAMA_TIMEOUT)
        resp.raise_for_status()
        return resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("ollama %s failed: %s", path, type(exc).__name__)
        return None


def generate_json(prompt: str, schema: dict[str, Any], system: str = "") -> Optional[dict]:
    """Structured generation: Ollama constrains decoding to `schema`; temperature 0 for repeatability."""
    body = _post("/api/generate", {
        "model": LLM_MODEL, "system": system, "prompt": prompt, "format": schema, "stream": False,
        "options": {"temperature": 0, "seed": 42},
    })
    if body is None:
        return None
    try:
        data = json.loads(body.get("response", ""))
    except json.JSONDecodeError:
        logger.warning("ollama returned non-JSON output")
        return None
    return data if isinstance(data, dict) else None


def generate_text(prompt: str, system: str = "") -> Optional[str]:
    body = _post("/api/generate", {
        "model": LLM_MODEL, "system": system, "prompt": prompt, "stream": False,
        "options": {"temperature": 0, "seed": 42, "num_predict": 120},
    })
    text = (body or {}).get("response", "").strip()
    return text or None


def embed(texts: list[str]) -> Optional[list[list[float]]]:
    body = _post("/api/embed", {"model": EMBED_MODEL, "input": texts})
    vectors = (body or {}).get("embeddings")
    if not vectors or len(vectors) != len(texts):
        return None
    return vectors


def is_up() -> bool:
    try:
        return httpx.get(OLLAMA_URL.rstrip("/") + "/api/version", timeout=2.0).status_code == 200
    except httpx.HTTPError:
        return False


if __name__ == "__main__":
    if is_up():
        # load the model into memory so the first claim is not slow
        ok = generate_text("ready") is not None
        print(f"ollama reachable at {OLLAMA_URL}; {LLM_MODEL} " + ("warmed up" if ok else "did not answer (check `ollama ps`)"))
    else:
        print(f"WARNING: ollama not reachable at {OLLAMA_URL} - regex extraction only, no explanations")
