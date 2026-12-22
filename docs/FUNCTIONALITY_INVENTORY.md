# FUNCTIONALITY INVENTORY (Phase 0)

Sana: 2026-12-22. Har bir funksiya AI'siz qanday saqlanishi ko'rsatilgan.

| Funksiya | Hozirgi joy | AI'siz yechim |
| --- | --- | --- |
| Windows boshqaruvi | `tools/*`, `core/tool_bridge.py` | O'zgarishsiz qoladi |
| `execute_tool` | `core/tools_registry.py` | AI-only tool'lar (skrinshot/kamera tahlili, voiceprint) chiqariladi |
| Telegram bot | `bot/telegram_handler.py` | `orchestrator.process_message` deterministik yadroga o'tadi |
| Telegram userbot | `userbot/manager.py` | Faqat `local_engine` + LRN javoblari |
| Laptop agent | `laptop_agent/*` | O'zgarishsiz (tool nomlari bo'yicha ishlaydi) |
| Fayl boshqaruvi | `tools/file_ops.py` | Intent qoidalari orqali (`find_file`, `read_file`, `list_dir`, ...) |
| Terminal | `tools/terminal_ops.py` | "terminal: ..." / "buyruq: ..." qoidasi, tasdiq bilan |
| Brauzer | `tools/browser_ops.py` | "saytni och ..." qoidasi |
| Onlayn qidiruv | `tools/web_search.py` | "internetdan qidir ..." qoidasi (LLM'siz xom natija) |
| Musiqa | `tools/music_ops.py` | "X ni qo'yib ber" -> qidiruv, keyingi raqam -> ijro (kontekst) |
| Eslatmalar | `bot/sleep_plan.py`, companion reminders | O'zgarishsiz |
| Rejalashtirish | `tools/power_ops.py` wake plan, `bot/sleep_plan.py` | Qoida orqali + mavjud menyular |
| Suhbatlar tarixi | `memory/db.py` | O'zgarishsiz |
| Foydalanuvchi sozlamalari | `config.yaml`, `companion_desktop/config.json` | AI sozlamalari chiqariladi |
| Xotira | `memory/db.py`, `memory/layered_memory.py`, LRN context | LLM xulosasi o'rniga deterministik birlashtirish |
| Qurilmalararo sinxronizatsiya | `cloud/agent_hub.py`, `laptop_agent/`, Supabase | O'zgarishsiz |
| REST API | `server/app.py` | `/api/v1/chat`, history, memory, confirm saqlanadi; LLM/vision endpointlari yo'q |
| WebSocket | `/ws/chat`, `/agent/ws` | O'zgarishsiz |
| Ovozli javob TTS | `tools/tts_ops.py`, companion `SpeakWorker`, bot | Windows SAPI (System.Speech), audio kesh, audio kutubxona |
| Telegram audio javobi | `/voice <matn>` bot buyrug'i | SAPI -> OGG (ffmpeg bo'lsa) yoki WAV audio |
| Ovozli xabar -> matn | `tools/voice_ops.py` | AI (Whisper) talab qiladi; olib tashlanadi, foydalanuvchiga xabar beriladi |
| Rasm/skrinshot tahlili | `image_explainer.py`, `analyze_*` | AI (vision) talab qiladi; olib tashlanadi, skrinshot/kamera surati qoladi |
| Yuz/ovoz qulfi | `face_ops.py`, `voiceprint_ops.py` | ML embedding; olib tashlanadi, parol qulfi qoladi |
| Skydive ekran agenti | `yuna_skydive/` | Gemini vision; olib tashlanadi, `ui_control` tool'lari qoladi |
| Xavfsizlik | `core/safety.py`, `core/local_reply/guard.py` | O'zgarishsiz |

## Windows SAPI ovozlari (tekshirildi)

Bu kompyuterda o'rnatilgan SAPI ovozlari:
- `Microsoft Irina Desktop` (ru-RU)
- `Microsoft Zira Desktop` (en-US)

O'zbekcha SAPI ovozi o'rnatilmagan. Shuning uchun:
- O'zbekcha matn uchun `speech/audio_library/` dagi oldindan yozilgan audio javob ishlatiladi (agar mavjud bo'lsa).
- Rus/ingliz matni SAPI ovozi bilan o'qiladi.
- O'zbekcha ovoz yo'qligi yashirilmaydi: `tts_ops.voice_status()` va `speech.tts_manager` aniq xabar qaytaradi.
