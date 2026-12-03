"""Vercel file-based function fallback.

Framework preset `tool.vercel.entrypoint` orqali `server.app:app` ni yuklaydi;
bu fayl eski /api uslubidagi loyihalar uchun zaxira yo'l.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from server.app import app  # noqa: E402,F401
