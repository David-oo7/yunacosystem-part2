"""Umumiy lokal (AI'siz) javob dvigateli.

Ikki bank ishlatiladi:
  - userbot  — begonalarga ("Dostonning yordamchisi") -> userbot/local_replies/
  - kompanion — egasiga (Yuki / Dinora uslubi) -> companion_desktop/local_replies/
"""
from core.local_reply.engine import LocalReply, LocalReplyEngine, get_local_reply
from core.local_reply.lrn import LRNEngine, LRNReply, get_lrn

__all__ = [
    "LocalReply", "LocalReplyEngine", "LRNEngine", "LRNReply",
    "get_local_reply", "get_lrn",
]
