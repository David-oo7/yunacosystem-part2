# AI REMOVAL AUDIT (Phase 0)

Sana: 2026-12-22. Holat: audit yakunlangan, olib tashlash boshlangan.

## Topilgan AI/ML komponentlar

| Joy | Nima | Qaror |
| --- | --- | --- |
| `providers/` (11 modul) | OpenRouter, Gemini, Groq, yuna_backend, ai_router, model_router, model_registry, vision, factory | To'liq olib tashlanadi |
| `core/orchestrator.py` | LLM system prompt, tool-calling sikli, `_chat_with_retry`, LLM summary | Deterministik `intelligence/` yadroga almashtiriladi |
| `server/service.py`, `server/app.py` | `/v1/chat/completions`, `/v1/models`, `/api/v1/vision`, cloud LLM | LLM endpointlar olib tashlanadi, `/api/v1/chat` deterministik qoladi |
| `bot/image_explainer.py` | Rasmni vision model bilan tushuntirish | Olib tashlanadi |
| `tools/voice_ops.py` | Groq Whisper transkripsiya | Olib tashlanadi (ovozli xabar -> matn AI'siz yo'q) |
| `tools/face_ops.py` | insightface ArcFace yuz embedding | Olib tashlanadi; qulf parol bilan qoladi |
| `tools/voiceprint_ops.py` | resemblyzer d-vector ovoz embedding | Olib tashlanadi; qulf parol bilan qoladi |
| `tools/camera_ops.py` | `analyze_camera` vision, `capture_camera_frame` oddiy | Kadr/video olib qoladi, `analyze_camera` olib tashlanadi |
| `tools/screenshot_ops.py` | `analyze_screenshot` vision, `capture_screenshot` oddiy | Skrinshot qoladi, tahlil olib tashlanadi |
| `yuna_skydive/` (13 modul) | Gemini vision bilan ekran boshqaruvi, Gemini ovozli buyruq | Butun paket olib tashlanadi; `tools/ui_control.py` kabi Windows tool'lari qoladi |
| `tools/tts_ops.py` | edge-tts (Microsoft neural TTS, internet) | AI-free Windows SAPI (System.Speech) + audio kesh + audio kutubxona |
| `core/local_reply/lrn.py` | `ResponseRouter` da AI fallback tushunchasi | AI fallback olib tashlanadi, LRN faqat lokal |
| `userbot/manager.py` | AI provider orqali javob, AI xatosi fallback'i | Faqat lokal engine + LRN |
| `memory/layered_memory.py` | Oylik xulosani LLM bilan birlashtirish | Deterministik birlashtirish |
| `companion_desktop/companion.py` | Provider/vision/Whisper/edge-tts/face lock/skydive | Deterministik suhbat, SAPI TTS, parol qulfi |
| `core/config.py`, `config.yaml`, `.env.example`, `render.yaml`, `requirements*.txt` | AI kalitlari, modellari, paketlari | Tozalanadi (`.env` ga tegilmaydi) |
| `core/tools_schema.py`, `core/tools_registry.py` | AI-only tool sxemalari: `analyze_screenshot`, `analyze_camera`, `manage_voice_lock` | Olib tashlanadi |

## Saqlanadigan AI'siz funksiyalar

Windows tool'lari, `execute_tool`, Telegram bot/userbot, laptop agent, fayl/terminal/brauzer/musiqa,
eslatma, rejalashtirish, xotira, REST API, WebSocket, ovozli javob (yangi AI-free TTS), xavfsizlik
tasdiqlari, 4000+ lokal javob (LRN), `resources/yuna_intents.json`, oddiy skrinshot/kamera surati.

## Testlar

- Baseline (o'zgarishdan oldin): 825 passed, 1 failed (`test_power_wake::TestWindowsIntegration::test_timers_state_labels_are_read`, avvaldan ma'lum).
- AI-only testlar (router, model, gemini, vision, whisper, skydive, voice-lock) olib tashlanadi yoki AI-free testlarga almashtiriladi.
