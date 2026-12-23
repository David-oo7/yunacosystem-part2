# YUNA PROJECT — CLEANUP & RESTRUCTURING REPORT

Sana: 2026-12-23. Tarmoq: `ai-android-removal`. Baza commit: `6c05dbe`.

## 1. Eski papka strukturasi (asosiy qism)

```
YUNA/
├── providers/            # 11 AI/LLM modul (OpenRouter, Gemini, Groq, vision, factory...)
├── yuna_skydive/         # 13 modul Gemini vision bilan ekran boshqaruvi
├── bot/                  # image_explainer.py (vision) + telegram_handler.py
├── userbot/              # manager.py (AI provider orqali javob)
├── companion_desktop/    # companion.py (AI/Whisper/edge-tts/face lock/skydive)
├── core/                 # orchestrator.py (LLM tool-calling), config.py (AI kalitlari)
├── server/               # app.py, service.py (LLM chat/vision endpointlari)
├── tools/                # voice_ops.py, voiceprint_ops.py, face_ops.py, tts_ops.py (edge-tts)
├── memory/               # layered_memory.py (LLM summary)
├── data/, supabase/, scripts/, tests/, docs/
├── Yuna_loyiha_AI_uchun.zip
└── main.py, config.yaml, requirements*.txt, render.yaml, pyproject.toml
```

## 2. Yangi papka strukturasi

```
YUNA/
├── intelligence/         # AI-free deterministik yadro (8 modul)
│   ├── matching_engine.py, intent_engine.py, entity_engine.py
│   ├── context_engine.py, knowledge_engine.py, response_engine.py
│   ├── conversation_engine.py, decision_engine.py
├── knowledge/            # commands.json, faq.json, synonyms.json, knowledge_metadata.json
├── speech/               # AI-free TTS: audio kutubxona -> kesh -> Windows SAPI
│   ├── audio_library.py, audio_library/{manifest.json, README.txt}
│   ├── audio_cache.py, tts_manager.py, speech_engine.py, voice_profiles.py
│   └── platform/{windows_tts.py, telegram_audio.py}
├── core/                 # orchestrator.py (to'liq deterministik), tools_* , config.py
├── server/               # deterministik chat/agent API, WebSocket
├── bot/, userbot/        # AI-free Telegram bot va userbot
├── companion_desktop/    # deterministik suhbat + SAPI ovoz + parol qulfi
├── tools/, memory/, data/, supabase/, scripts/, tests/, docs/
├── main.py, config.yaml, requirements*.txt, render.yaml, pyproject.toml
└── .gitignore, .env.example, README.md, DOCUMENTATION.md
```

Mavjud ishlayotgan modullar nomini o'zgartirish uchun ko'chirilmadi.

## 3. Ko'chirilgan / qo'shilgan fayllar

- `speech/audio_library.py` — tiklandi (yo'qolgan edi), `find()`, `load_manifest()`, `stats()`.
- `speech/audio_library/manifest.json`, `speech/audio_library/README.txt` — yaratildi.
- `intelligence/` va `knowledge/` — yangi deterministik modullar.
- `speech/platform/windows_tts.py` — Windows SAPI (System.Speech) o'rami.

## 4. O'chirilgan fayllar va sabablar

| Yo'l | Sabab |
| --- | --- |
| `providers/` (11) | AI/LLM provayderlari; AI-free talab |
| `yuna_skydive/` (13) | Gemini vision bilan ekran boshqaruvi |
| `bot/image_explainer.py` | Rasmni vision model bilan tahlil qilish |
| `tools/voice_ops.py` | Groq Whisper transkripsiya |
| `tools/voiceprint_ops.py` | resemblyzer ML ovoz embedding |
| `tools/face_ops.py` | insightface ML yuz embedding |
| `tools/tts_ops.py` ichidagi edge-tts | Online neural TTS; SAPI delegatsiyasiga almashtirildi |
| `Yuna_loyiha_AI_uchun.zip`, `uv.lock` | Eski arxiv va eskirgan lock fayl |
| AI testlari (ai_router, gemini_model, image_explainer, model_router, provider_loop_guard, skydive_*, voice_lock, backend_url) | O'chirilgan modullarga tegishli |
| `yuna_skydive/` bo'sh papkalari | `git rm` dan keyin qolgan bo'sh kataloglar |

## 5. Saqlab qolingan fayllar

- Windows tool'lari (`tools/*`), fayl/terminal/brauzer/musiqa, eslatma, rejalashtirish.
- Xotira: `memory/`, `data/local_responses/` LRN bank (4000+ javob), `memory/agent.db` (tegilmadi).
- Telegram bot va userbot (`bot/`, `userbot/`), `laptop_agent/`, `cloud/`, `migrations/`, `supabase/`.
- `tools/system_audio.py`, `ListenWorker` (musiqa animatsiyasi).
- `.env` (tegilmadi), `secrets/`, git tarixi va repo konfiguratsiyasi.
- `Yuna_Start.exe`, `Yuna_Stop.exe` (lokal build artefaktlari).

## 6. Birlashtirilgan modullar

- `core/orchestrator.py` — LLM tool-calling o'rniga `intelligence/` deterministik yadro; `confirm_action` LLM'siz.
- `server/service.py` — `openai_chat` / `describe_image` olib tashlandi, faqat deterministik chat.
- `userbot/manager.py` — faqat lokal engine + LRN.
- `memory/layered_memory.py` — LLM summary o'rniga `_deterministic_merge_summary`.
- `tools/tts_ops.py` — edge-tts o'rniga `speech/tts_manager.py` (SAPI).

## 7. O'zgartirilgan importlar va konfiguratsiya

- `speech/__init__.py`, `tts_manager.py`, `speech_engine.py` — yangi `speech` paketiga.
- `companion_desktop/companion.py` — provider/vision/Whisper/edge-tts/skydive importlari olib tashlandi.
- `bot/telegram_handler.py` — `image_explainer`, `router_command`, `analyze_screen_command` olib tashlandi.
- `core/config.py`, `config.yaml`, `.env.example`, `render.yaml`, `requirements*.txt`, `pyproject.toml` — AI kalit/paketlari tozalandi; `SPEECH_LIBRARY_DIR` `.env.example` ga qo'shildi.
- `.gitignore` — `Yuna_ai_android_free.zip`, `memory/intelligence_context.json`, `memory/audio_cache/` qo'shildi.

## 8. Topilgan va tuzatilgan xatolar

1. `speech/audio_library.py` yo'qligi sababli circular import (`ImportError: cannot import name 'audio_library' from partially initialized module 'speech'`) — modul qayta yaratildi.
2. `tests/test_android_removal.py` eski `.gitignore` nomlarini kutardi — yangi yozuvlarga moslashtirildi.
3. `companion_desktop/.companion_locked` qulf fayli `test_orchestrator.py` 3 testini buzardi — olib tashlandi, testlar o'tdi.
4. `SPEECH_LIBRARY_DIR` `.env.example` da yo'q edi — qo'shildi.
5. `yuna_skydive/` bo'sh papkalari diskda qolgan edi — o'chirildi.

## 9. Test natijalari

- `pytest tests -q`: **537 passed**, 1 failed, 2 xato oldin tuzatilgan.
- Qolgan yagona xato: `tests/test_power_wake.py::TestWindowsIntegration::test_timers_state_labels_are_read` —
  muhitga bog'liq (`RTCWAKE` AC registri o'qilmadi), AI/Android tozalashiga aloqasi yo'q (baseline).
- Maqsadli tekshiruv: `test_env_example.py`, `test_android_removal.py`, `test_speech_ai_free.py`,
  `test_voice_reply.py`, `test_orchestrator.py` — 31 passed.
- `test_ai_free.py`, `test_intelligence.py` — 9 passed.
- `import speech` va `voice_status()` ishlaydi: `provider=windows-sapi`, 0 clips, 0 cache fayl.

## 10. Tekshirilmagan funksiyalar

- Render deployment (`yuna-cloud` suspended; `yuna-backend`, `yuna-userbot` holati dashboard'da tekshirilishi kerak).
- Telegram jonli ulanishi (tashqi API, token ishlatilmadi).
- Jonli Windows SAPI sintezi va audio pleyer (testlarda mock qilindi).
- `.env` haqiqiy kalitlar bilan ishga tushirish (maxfiylik sababli tegilmadi).

## 11. Hali mavjud muammolar

- O'zbekcha Windows SAPI ovozi o'rnatilmagan (`Microsoft Irina` ru-RU, `Microsoft Zira` en-US).
  O'zbekcha matn uchun `VoiceUnavailableError` qaytadi; `speech/audio_library/` ga WAV qo'shish kerak.
- `companion_desktop/config.json` dagi eski neural ovoz nomi (`uz-UZ-...`) SAPI'da topilmaydi;
  sozlamalarda mavjud ovozni tanlash kerak.
- `test_power_wake.py` dagi Windows RTCWAKE testi muhitga bog'liq.
- Render `yuna-cloud` xizmatini faqat foydalanuvchi dashboard'dan qayta yoqishi mumkin.
- `Yuna_ai_android_free.zip` lokal arxiv fayli `.gitignore` da, commit qilinmagan.
