"""Deterministik Core Engine (AI-Free).

Modullar:
  - matching_engine   : matn normallashtirish va o'xshashlik
  - intent_engine     : buyruq niyatlarini aniqlash (qoidalar)
  - entity_engine     : parametrlarni ajratish
  - context_engine    : suhbat holati va kontekst
  - knowledge_engine  : FAQ va bilim qidiruvi
  - conversation_engine: tayyor suhbat javoblari
  - response_engine   : yakuniy javobni shakllantirish
  - decision_engine   : to'liq qaror oqimi
"""
from intelligence.decision_engine import Decision, decide

__all__ = ["Decision", "decide"]
