"""Knowledge Engine: FAQ va bilim bazasidan deterministik qidiruv.

Qidiruv turlari: exact, keyword, synonym (matching_engine), fuzzy.
Har bir natijada manba va ishonchlilik saqlanadi.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from intelligence.matching_engine import normalize, similarity

BASE_DIR = Path(__file__).resolve().parent.parent
FAQ_PATH = BASE_DIR / "knowledge" / "faq" / "faq.json"
THRESHOLD = 0.80


@dataclass(frozen=True)
class KnowledgeHit:
    id: str
    text: str
    source: str
    confidence: float = 0.0


def _load_faq() -> list[dict]:
    try:
        data = json.loads(FAQ_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    items = data.get("items", [])
    return [item for item in items if isinstance(item, dict) and item.get("responses")]


class KnowledgeEngine:
    def __init__(self, faq_items: list[dict] | None = None, threshold: float = THRESHOLD):
        self._items = faq_items if faq_items is not None else _load_faq()
        self.threshold = threshold

    def search(self, text: str) -> KnowledgeHit | None:
        norm = normalize(text)
        if not norm:
            return None
        best: tuple[float, dict] | None = None
        for item in self._items:
            patterns = item.get("patterns") or []
            for pattern in patterns:
                pat = normalize(pattern)
                if not pat:
                    continue
                if norm == pat:
                    score = 1.0
                elif f" {pat} " in f" {norm} ":
                    score = 0.96
                else:
                    score = similarity(norm, pat)
                if score >= self.threshold and (best is None or score > best[0]):
                    best = (score, item)
        if best is None:
            return None
        score, item = best
        responses = item.get("responses") or []
        if not responses:
            return None
        return KnowledgeHit(
            id=str(item.get("id", "faq")),
            text=str(responses[0]),
            source=str(item.get("source") or "knowledge/faq/faq.json"),
            confidence=round(float(score), 3),
        )

    def stats(self) -> dict:
        return {"faq_items": len(self._items), "threshold": self.threshold}


_engine: KnowledgeEngine | None = None


def get_knowledge() -> KnowledgeEngine:
    global _engine
    if _engine is None:
        _engine = KnowledgeEngine()
    return _engine
