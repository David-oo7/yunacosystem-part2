"""Ovoz profillari: til -> o'rnatilgan SAPI ovozi."""
from __future__ import annotations

from speech.platform import windows_tts

# Profil: til -> afzal xususiyatlar (aniq nom emas, o'rnatilganidan tanlanadi).
PROFILES = {
    "uz": {"culture": "uz", "gender": "female", "installed": False},
    "ru": {"culture": "ru", "gender": "female", "installed": None},
    "en": {"culture": "en", "gender": "female", "installed": None},
}


def list_profiles() -> list[dict]:
    """Har bir profil uchun o'rnatilgan ovoz mavjudligini qaytaradi."""
    voices = windows_tts.list_voices()
    result = []
    for lang, spec in PROFILES.items():
        culture = spec["culture"].lower()
        matches = [v for v in voices if str(v.get("culture", "")).lower().startswith(culture)]
        female = [v for v in matches if str(v.get("gender", "")).lower() == "female"]
        chosen = (female or matches or [None])[0]
        result.append(
            {
                "lang": lang,
                "installed": chosen is not None,
                "voice": chosen.get("name") if chosen else "",
            }
        )
    return result


def resolve(lang: str, requested: str = "") -> dict | None:
    return windows_tts.select_voice(requested, lang)
