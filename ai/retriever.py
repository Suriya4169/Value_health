"""Policy retrieval (RAG step) over policy/policy.md.

load_chunks: one chunk per rule (+ the precedence section).
index_policy: embed chunks with Ollama and upsert into the policy_chunks table (`python -m ai.retriever index`).

retrieve_rules: deterministic category -> applicable rule IDs (what the engine must check).
retrieve_policy_context: the rule *texts* shown to the reviewer and given to the LLM explainer:
  the rule that decided the claim (exact lookup) + top-k semantically similar rules (pgvector), falling back to
  Postgres full-text search when embeddings are unavailable.
"""
from __future__ import annotations

import hashlib
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from ai import llm
from ai.schemas import Category, ExtractedBill

# ---- Chunking ----------------------------------------------------------------------------------------------------

POLICY_PATH = Path(__file__).resolve().parents[1] / "policy" / "policy.md"
_ROW_RE = re.compile(r"^\|\s*(R\d{2})\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*$")


@dataclass(frozen=True)
class PolicyChunk:
    rule_id: str
    scope: str
    body: str

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.body.encode("utf-8")).hexdigest()


def _clean(md: str) -> str:
    return re.sub(r"[`*]", "", md).replace("_", " ").strip()


def load_chunks(path: Path = POLICY_PATH) -> list[PolicyChunk]:
    text = path.read_text(encoding="utf-8")
    chunks: list[PolicyChunk] = []
    for line in text.splitlines():
        m = _ROW_RE.match(line)
        if not m or "reserved" in m.group(2).lower():
            continue
        rule_id, scope, condition, outcome = (_clean(g) for g in m.groups())
        chunks.append(PolicyChunk(rule_id, scope, f"{rule_id} (applies to: {scope}). {condition} Outcome: {outcome}."))
    prec = text.split("## Precedence Order", 1)
    if len(prec) == 2:
        chunks.append(PolicyChunk("PRECEDENCE", "All", "Precedence order. " + _clean(prec[1])))
    return chunks


# ---- Retrieval ---------------------------------------------------------------------------------------------------

GENERAL_RULES = ["R05", "R06", "R07", "R08", "R09", "R10", "R11"]

CATEGORY_RULE_MAP: dict[str, list[str]] = {
    Category.meal.value: ["R01", *GENERAL_RULES],
    Category.cab.value: ["R02", *GENERAL_RULES],
    Category.hotel.value: ["R03", *GENERAL_RULES],
    Category.train.value: ["R04", *GENERAL_RULES],
}


def retrieve_rules(category: Optional[str | Category]) -> list[str]:
    """Return applicable policy rule IDs for a given bill category."""
    if category is None:
        return list(GENERAL_RULES)
    key = category.value if isinstance(category, Category) else str(category).strip().lower()
    return list(CATEGORY_RULE_MAP.get(key, GENERAL_RULES))


def build_query(bill: ExtractedBill) -> str:
    """Describe the bill in words, so semantic search can match it to rule text."""
    parts = [f"{bill.category.value if bill.category else 'unknown category'} expense bill"]
    if bill.amount is not None:
        parts.append(f"total amount Rs {bill.amount}")
    if bill.bill_time is not None:
        parts.append(f"ride time {bill.bill_time.strftime('%H:%M')}")
    if bill.airport_trip:
        parts.append("airport trip")
    if bill.nights:
        parts.append(f"{bill.nights} hotel nights")
    if bill.train_class:
        parts.append(f"train class {bill.train_class}")
    if bill.has_restricted_items:
        parts.append("contains alcohol or personal items")
    parts.extend(bill.extraction_notes)
    return "; ".join(parts)


def retrieve_policy_context(repo, bill: ExtractedBill, decided_rule: Optional[str], k: int = 3) -> list[dict]:
    """Return [{rule_id, body, method, score}] - decided rule first, then nearest neighbours. Never raises."""
    query = build_query(bill)
    vec = llm.embed([f"search_query: {query}"])
    try:
        hits = repo.search_policy(query, vec[0] if vec else None, k, bill.category.value if bill.category else None)
        pinned = repo.get_policy([decided_rule]) if decided_rule and decided_rule != "NONE" else []
    except Exception:  # retrieval is decoration around a deterministic decision; never fail the claim on it
        return []
    seen = {p["rule_id"] for p in pinned}
    return [*({**p, "method": "decided_rule", "score": None} for p in pinned), *(h for h in hits if h["rule_id"] not in seen)]


# ---- Indexing (python -m ai.retriever index) ------------------------------------------------------------------------


def index_policy(dsn: str) -> int:
    """Embed changed chunks and upsert them into policy_chunks. Idempotent; returns how many were (re)indexed.

    If Ollama is unreachable the text is still stored (embedding NULL) and retrieval falls back to full-text search.
    """
    import psycopg

    chunks = load_chunks()
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT rule_id, content_hash, embed_model, embedding IS NOT NULL FROM policy_chunks")
        current = {r[0]: r[1:] for r in cur.fetchall()}
        stale = [c for c in chunks if current.get(c.rule_id) != (c.content_hash, llm.EMBED_MODEL, True)]
        vectors = llm.embed([f"search_document: {c.body}" for c in stale]) if stale else []
        if stale and vectors is None:
            print("WARNING: Ollama embeddings unavailable; storing text only (full-text fallback).")
        for i, c in enumerate(stale):
            vec = vectors[i] if vectors else None
            cur.execute(
                """
                INSERT INTO policy_chunks (rule_id, scope, body, content_hash, embed_model, embedding)
                VALUES (%(rule_id)s, %(scope)s, %(body)s, %(hash)s, %(model)s, %(vec)s::vector)
                ON CONFLICT (rule_id) DO UPDATE SET scope = EXCLUDED.scope, body = EXCLUDED.body,
                  content_hash = EXCLUDED.content_hash, embed_model = EXCLUDED.embed_model,
                  embedding = EXCLUDED.embedding
                """,
                {"rule_id": c.rule_id, "scope": c.scope, "body": c.body, "hash": c.content_hash,
                 "model": llm.EMBED_MODEL if vec else None, "vec": str(vec) if vec else None},
            )
        cur.execute("DELETE FROM policy_chunks WHERE NOT (rule_id = ANY(%s))", ([c.rule_id for c in chunks],))
        conn.commit()
    return len(stale)


if __name__ == "__main__":
    from database.connection import DATABASE_URL

    if sys.argv[1:] != ["index"]:
        raise SystemExit("usage: python -m ai.retriever index")
    if not DATABASE_URL:
        raise SystemExit("DATABASE_URL is not set")
    n = index_policy(DATABASE_URL)
    print(f"policy_chunks: {len(load_chunks())} rules, {n} (re)indexed.")
