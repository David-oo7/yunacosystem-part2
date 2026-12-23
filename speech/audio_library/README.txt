O'zbekcha ovozli javoblar kutubxonasi (AI-free).

Bu papkaga qo'lda yozilgan WAV fayllarni qo'shing va manifest.json ga yozing:

{
  "clips": [
    {"text": "Salom, men Yuna.", "file": "salom.wav"}
  ]
}

TTS zanjiri: audio_library -> audio_cache -> Windows SAPI.
Matn manifestdagi matnga aynan mos kelsa, SAPI ishlamaydi va shu WAV ishlatiladi.
