# ANDROID REMOVAL AUDIT (Phase 0)

Sana: 2026-12-22.

## Asosiy repo (`master`, `247` fayl)

- Kotlin `.kt`: 0 ta.
- Java `.java`: 0 ta.
- Gradle (`*.gradle`, `gradlew`): 0 ta.
- `launcher_app/`, `AndroidManifest.xml`, Android UI/Compose/Room/ADB kodlari: 0 ta.
- Android uchun maxsus backend endpointlari: 0 ta.
- Android build pipeline / workflow: 0 ta.
- `supabase/schema.sql` dagi izohda "Android telefon" so'zi bor (faqat izoh, kod emas).
- `data/owner_profile.json` dagi matnlarda Android eslatmasi bor (foydalanuvchi profili javoblari; auditdan keyin Android yozuvlari tozalanadi).

Xulosa: asosiy loyihada Android ilovasi avvalgi bosqichda olib tashlangan. Kod darajasida Android
komponenti qolmagan.

## Topilgan Android qoldiqlari

| Joy | Nima | Qaror |
| --- | --- | --- |
| `Yuna_loyiha_AI_uchun.zip` (4.2 MB arxiv) | Ichida `Yuna/launcher_app/` (Android Kotlin/Gradle loyihasi) | Repo'dan olib tashlanadi va `.gitignore` ga qo'shiladi |
| `docs/`, `README.md`, `DOCUMENTATION.md` | Eski Android haqidagi matnlar | Yangilanadi |
| `data/owner_profile.json` | Profil javoblarida "Android" | Android iboralari neytral matnga almashtiriladi |
| `supabase/schema.sql` | Izohda "Android" | Izoh tozalanadi |
| `tests/test_layered_memory.py` | `origin="android"` testi | Umumiy `origin="api"` bilan almashtiriladi |

## Ma'lumotlar

Database reset qilinmaydi. `users`, `conversations`, `messages`, `memories`, `preferences`,
`devices`, `scheduled_tasks`, `device_tasks` jadvallari saqlanadi. Android qurilmalari yozuvi
bo'lsa, o'chirish o'rniga `devices` jadvalida `platform` maydoni bilan belgilanadi (migratsiya talab
qilinmaydi). Mavjud SQL migratsiyalar (`migrations/001..004`) o'zgartirilmaydi.
