"""VoiceLab ulanishini tekshirish (kalit, ovoz, sintez va ijro).

Nima tekshiriladi:
  1) `.env` dagi VOICELAB_API_KEY o'qiladi;
  2) rasmiy katalog (`/v1/tts/languages`, `/v1/voices`) orqali tanlangan
     voice_id va "uz" tili qo'llab-quvvatlanishi;
  3) qisqa o'zbekcha matn sintez qilinadi (WAV);
  4) fayl saqlanadi va (ixtiyoriy) ijro etiladi - talaffuzni quloq bilan
     tekshirish uchun.

Ishga tushirish (loyiha ildizidan):
    python scripts\\voicelab_check.py
    python scripts\\voicelab_check.py --no-play
    python scripts\\voicelab_check.py --text "Salom, men Yuna." --out sample.wav

Faqat o'qish/sintez - bazaga, Telegram yoki Android'ga tegmaydi.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import config  # noqa: E402
from tools import voicelab_tts  # noqa: E402

DEFAULT_TEXT = (
    "Salom, men Yuna. Bu VoiceLab o'zbek ovozi bilan aytilgan sinov gap. "
    "Talaffuz tabiiy va tushunarlimi?"
)


def _walk(value):
    """JSON ichidagi barcha dict'larni aylanib chiqadi."""
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def _language_found(data, code: str) -> bool:
    code = code.lower()
    for item in _walk(data):
        for field in ("code", "language", "lang", "id", "iso"):
            value = item.get(field)
            if isinstance(value, str) and value.lower() == code:
                return True
    return False


def _voice_found(data, voice_id: str) -> bool:
    for item in _walk(data):
        for field in ("voice_id", "id", "uuid"):
            value = item.get(field)
            if isinstance(value, str) and value == voice_id:
                return True
        # Ba'zi kataloglarda ovoz faqat nomi bilan keladi.
        if voice_id in json.dumps(item, ensure_ascii=False):
            return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser(
        description="VoiceLab TTS ulanishini va o'zbek ovozini tekshirish")
    parser.add_argument("--text", default=DEFAULT_TEXT,
                        help="sinov matni (standart: qisqa o'zbekcha gap)")
    parser.add_argument("--out", default=str(ROOT / "memory" / "voicelab_sample.wav"),
                        help="saqlanadigan WAV yo'li")
    parser.add_argument("--no-play", action="store_true",
                        help="faylni ijro etmaslik (faqat saqlash)")
    parser.add_argument("--speed", type=float, default=None,
                        help="tezlik 0.5-2.0 (standart: config'dan)")
    args = parser.parse_args()

    key = config.voicelab_api_key
    voice = config.voicelab_voice_id
    language = config.voicelab_language
    speed = config.tts_speed if args.speed is None else args.speed

    print("VoiceLab tekshiruvi")
    print(f"  provider : {config.tts_provider}")
    print(f"  kalit    : {'...' + key[-4:] if key else 'YO`Q'}")
    print(f"  voice_id : {voice}")
    print(f"  til      : {language}")
    print(f"  tezlik   : {speed}")
    print(f"  balandlik: {config.tts_volume}")

    if not key:
        print("\nXATO: VOICELAB_API_KEY .env faylida yo'q.")
        print("  .env ga qo'shing:  VOICELAB_API_KEY=<kalit>")
        print("  yoki: python scripts\\key_setup.py")
        return 1

    # 1) Katalog: til va ovoz mavjudligini tasdiqlash.
    try:
        languages = voicelab_tts.list_languages(key)
        print("\n[1/3] Til katalogi olindi.")
        if _language_found(languages, language):
            print(f"      '{language}' tili qo'llab-quvvatlanadi.")
        else:
            print(f"      OGOHLANTIRISH: '{language}' katalogda topilmadi - "
                  "sintez baribir urinib ko'riladi.")
    except Exception as exc:  # noqa: BLE001
        print(f"\n[1/3] Til katalogi olinmadi: {exc}")
        print("      Kalit to'g'riligini va internetni tekshiring.")
        return 2

    try:
        voices = voicelab_tts.list_voices(
            key, language=language, model_id=config.voicelab_model_id)
        print("[2/3] Ovozlar katalogi olindi.")
        if _voice_found(voices, voice):
            print(f"      voice_id topildi: {voice}")
        else:
            print(f"      OGOHLANTIRISH: {voice} katalogda topilmadi. "
                  "Ovoz ID yoki model_id'ni tekshiring.")
    except Exception as exc:  # noqa: BLE001
        print(f"[2/3] Ovozlar katalogi olinmadi: {exc}")

    # 2) Sintez.
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        print(f"\n[3/3] Sintez qilinmoqda: {args.text[:60]}...")
        result = voicelab_tts.synthesize_to_file(
            args.text, str(out_path), speed=speed)
    except Exception as exc:  # noqa: BLE001
        print(f"      XATO: {exc}")
        return 3

    size_kb = Path(result).stat().st_size / 1024
    print(f"      OK: {result} ({size_kb:.1f} KB)")

    if args.no_play:
        print("\nTayyor. Faylni qo'lda tinglang.")
        return 0

    try:
        from tools.audio_player import play

        print("      Ijro etilmoqda...")
        ok = play(result, volume=config.tts_volume)
        if not ok:
            print("      OGOHLANTIRISH: ijro qurilmasi javob bermadi - "
                  "faylni qo'lda ochib ko'ring.")
    except Exception as exc:  # noqa: BLE001
        print(f"      OGOHLANTIRISH: ijro xatosi: {exc}")

    print("\nTayyor. Talaffuzni tekshiring; yoqmasa .env dagi "
          "VOICELAB_VOICE_ID yoki VOICELAB_SPEED ni o'zgartiring.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
