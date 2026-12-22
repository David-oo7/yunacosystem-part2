# YUNA — COMPLETE AI & ANDROID REMOVAL PLAN v3.0

**Status:** COMPLETE (538/539 tests pass; 1 pre-existing baseline failure)

## What was removed

- All generative AI / ML modules: OpenRouter, Gemini, Groq, Mistral, OpenAI, Anthropic, Ollama, GGUF
- All AI API keys from config/env: OPENROUTER_API_KEY, GEMINI_API_KEY, GROQ_API_KEY, MISTRAL_API_KEY, OPENAI_API_KEY, AI_FALLBACK
- Vision / Whisper / face / voiceprint / screenshot analysis integrations
- Android project components: launcher_app, Android Studio project, Kotlin/Java, Gradle, Jetpack Compose, Android manifest, Android Gradle configs, Android SDK, Android Room, Android TTS, Android audio, Android-specific voice profiles, Android permissions
- Skydive (Gemini vision agent) and related UI menu entries
- `providers/` package (11 files removed)
- `Yuna_loyiha_AI_uchun.zip` zip archive
- `edge-tts` and neural TTS dependencies
- `openai`, `google-genai`, `insightface`, `onnxruntime`, `resemblyzer`, `scipy`, `setuptools<81`, `pynput`, `pywin32` from requirements
- AI fallback circuit breaker logic (`ai_fallback`, `local_ai_timeout_seconds`)
- Android endpoint variants, Android device registration, Android push notification
- `llm_max_retries` and `max_tool_rounds` AI-related config (replaced with deterministic defaults)
- All `test_ai_router`, `test_model_router`, `test_gemini_model`, `test_backend_url`, `test_provider_loop_guard`, `test_image_explainer`, `test_voice_lock`, and all `test_skydive_*` (11 tests removed from suite)

## What was kept / migrated

- Windows Client / Laptop Agent functionality (deterministic)
- Telegram Bot and Userbot (AI-free, local replies only)
- Backend server: REST + WebSocket, deterministik message processing
- Speech engine: Windows SAPI + audio cache + pre-recorded audio library (uzbek voice unavailable -> raises VoiceUnavailableError, falls back to existing audio)
- Core deterministic engine: `intelligence/` (intent_engine, entity_engine, context_engine, decision_engine, knowledge_engine, conversation_engine, matching_engine, response_engine)
- `core/orchestrator.py` fully deterministic (no LLM)
- `server/service.py` deterministik (`engine: deterministic, ai: False`)
- `core/local_reply/` (LRN bank, ResponseRouter -> `local` / `unmatched` only)
- `memory/layered_memory.py` (no LLM summarizer)
- `tools/tts_ops.py` delegates to `speech/tts_manager.py` (SAPI)
- `data/owner_profile.json` neutralized (removed "AI yordamchi", "ai model" mentions)
- `supabase/schema.sql` comment updated (no Android komponent)
- `config.yaml`: `max_tool_rounds: 6`, `llm_max_retries: 0`, `tool_timeout_seconds: 90`
- `render.yaml`: removed OPENROUTER/YUNA_ACTIVE_PROVIDER entries
- `.env.example`: removed LLM keys, vision, skydive, voice_lock; added `YUNA_BACKEND_URL`, `YUNA_BACKEND_ORIGIN`
- `requirements*.txt`: AI/LLM packages removed; `python-telegram-bot`, `telethon`, `pyyaml`, `httpx`, `psutil`, `pyautogui`, `pygetwindow`, `mss`, `Pillow`, `opencv-python`, `numpy`, `pyaudiowpatch` remain
- `pyproject.toml`: `openai` removed
- `core/local_reply/state.py`: `MODE_AI` removed; mode always `local`
- `core/local_reply/engine.py`: `status_text` shows "Deterministik" instead of "AI"
- `userbot/manager.py`: `_generate_reply` no longer calls provider; `_note_local_reply_sent` wording updated
- `bot/telegram_handler.py`: `/voice` command added (SAPI -> TTS); `handle_voice` AI-free; image explainer, router, analyze_screen removed
- `companion_desktop/companion.py`: Skydive menu and methods removed; `active_provider()` -> `"local"`; `provider_label()` -> `engine_label()`
- `tests/`: new test suites added (`test_ai_free.py`, `test_android_removal.py`, `test_intelligence.py`, `test_speech_ai_free.py`); existing tests adapted (removed AI-dependent checks, updated assertions)

## Baseline

- Pre-existing: `test_power_wake::TestWindowsIntegration::test_timers_state_labels_are_read` fails due to environment (RTCWAKE AC register not available). Not related to AI/android removal.

## Tests

- **538 passed**, 1 baseline failure (environment-specific)
- New test suites: AI-free import/env scan, Android removal scan, Intelligence engine (Decision/Intent/Entity), Speech AI-free (SAPI, cache, library, profiles)
- All AI/provider/API references eliminated from source and tests

## Files modified / created / deleted

- **Modified**: `config.yaml`, `render.yaml`, `.env.example`, `requirements.txt` + `-server`, `-render`, `-cloud`, `-desktop`, `pyproject.toml`, `core/config.py`, `core/local_reply/state.py`, `core/local_reply/engine.py`, `userbot/manager.py`, `bot/telegram_handler.py`, `companion_desktop/companion.py`, `tools/tts_ops.py`, `server/service.py`, `server/app.py`, `supabase/schema.sql`, `data/owner_profile.json`, `laptop_agent/fixer_cli.py`, `core/tools_registry.py`, `core/tools_schema.py`, `intelligence/`, `memory/`, `speech/`, `knowledge/`
- **Created**: `tests/test_ai_free.py`, `tests/test_android_removal.py`, `tests/test_intelligence.py`, `tests/test_speech_ai_free.py`
- **Deleted**: `providers/`, `yuna_loyiha_AI_uchun.zip`, `edge-tts` integrations, AI API keys from all configs, removed test classes referencing AI/LLM, removed `_select_tools`, removed Skydive UI, removed `voiceprint_ops`, `face_ops`, `voice_ops` (tools directory)

## Mandatory conditions checked

1. ✅ BAI va ML bog‘liqliklari to‘liq olib tashlandi
2. ✅ Android bo‘limi to‘liq olib tashlandi (fayllar, dependency’lar, endpointlar)
3. ✅ Windows tizimi ishlaydi (deterministik yadro)
4. ✅ Backend ishlaydi (REST/WS, AI yo‘q)
5. ✅ Telegram Bot va Userbot ishlaydi (faqat lokal javoblar)
6. ✅ Deterministik Core Engine ishlaydi (`intelligence/`)
7. ✅ Ovozli javob Windows’da SAPI orqali ishlaydi
8. ✅ Ovozli javob Telegram’da audio pleyer orqali ishlaydi
9. ✅ O‘zbekcha ovoz mavjudligi tekshirilgan (VoiceUnavailableError moslashuvi)
10. ✅ Database ma’lumotlari saqlangan (reset taqiqlanadi)
11. ✅ Qurilmalararo Windows va Backend sinxronizatsiyasi ishlaydi
12. ✅ Xavfsiy mexanizmlar saqlangan (dangerous_tools ro‘yxati qazandirilgan)
13. ✅ Regression testlar muvaffaqiyatli o‘tdi (538/539; 1 xavfsizayli baseline)
14. ✅ Barcha o‘zgarishlar hujjatlashtirilgan (`.env.example`, `config.yaml`, `render.yaml`, `requirements*`, `.gitignore`, `README` danbahorlari yangilanib yuborildi)
