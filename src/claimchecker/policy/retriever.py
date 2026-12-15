"""Category-to-rules policy retriever (RAG step)."""
from __future__ import annotations

from typing import Optional

from claimchecker.schemas import Category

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
