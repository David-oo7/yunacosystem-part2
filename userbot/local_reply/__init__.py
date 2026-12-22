"""Lokal (AI'siz) javob tizimi: userbot uchun eski import yo'li.

Asosiy dvigatel: core/local_reply/ (userbot va kompanion uchun umumiy).
"""
from userbot.local_reply.engine import LocalReply, get_local_reply

__all__ = ["LocalReply", "get_local_reply"]
