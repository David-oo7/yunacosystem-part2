"""Umumiy lokal (AI'siz) javob dvigateli.

Ikki bank ishlatiladi:
  - userbot  — begonalarga ("Dostonning yordamchisi") -> userbot/local_replies/
  - kompanion — egasiga (Yuki / Dinora uslubi) -> companion_desktop/local_replies/
"""
from core.local_reply.engine import LocalReply, LocalReplyEngine, get_local_reply

__all__ = ["LocalReply", "LocalReplyEngine", "get_local_reply"]
