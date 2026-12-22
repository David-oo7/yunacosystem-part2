# Yuna Local Response Network (LRN)

Yuna Telegram Userbot, Companion va backend uchun mustaqil, tezkor va
kontekstni tushunadigan lokal javoblar tizimi. Oddiy kundalik xabarlarga
AI API talab qilmaydi; AI fallback va xavfsizlik filtri saqlanadi.

## 1. Javoblar bazasi

- Asl fayl: `data/local_responses/Yuna_Local_Response_4000plus.txt` (o'zgartirilmagan).
- Import qilingan bazaviy JSON: `data/local_responses/lrn_responses.json`.
- Import skripti: `python scripts/import_lrn_responses.py`.

Natija:

| Ko'rsatkich | Qiymat |
|---|---|
| Jami javob | 4000 |
| Kategoriya | 20 |
| Har kategoriyada | 200 |
| Yagona ID | 4000 (`0001`..`4000`) |
| Yagona matn | 4000 |
| Exact dublikat | 0 |
| Near-duplicate (0.95+, belgilangan) | 20 juftlik / 40 javob |
| Til | o'zbekcha (asosiy baza) |

Near-duplicate juftliklar o'chirilmaydi: ular matn jihatdan noyob, faqat
tuzilishi o'xshash variantlar (masalan, "Hey!" va "Heey!"). Har bir yozuvda
`id`, `category`, `intent`, `lang`, `tone`, `length`, `words`, `emoji`,
`time_hint`, `near_duplicate` metadata mavjud.

## 2. 20 kategoriya

| Kategoriya | Intent | Kategoriya | Intent |
|---|---|---|---|
| SALOMLASHISH | greeting | HAYRAT | surprise |
| XAYRLASHISH | farewell | XURSANDCHILIK | joy |
| HOL-AHVOL | wellbeing | ZERIKISH | boredom |
| MINNATDORCHILIK | thanks | YORDAM | help |
| KECHIRIM | apology | SUHBATNI DAVOM ETTIRISH | continue_conversation |
| MAQTOV | praise | SUHBAT BOSHLASH | start_conversation |
| HAZIL | humor | JAVOB KUTISH | waiting_answer |
| ODDIY SAVOLLAR | simple_questions | TUSHUNMOVCHILIK | misunderstanding |
| TASDIQLASH | confirmation | KUNDALIK SUHBAT | daily_chat |
| RAD ETISH | refusal | EMOTSIONAL QO'LLAB-QUVVATLASH | emotional_support |

## 3. Modul arxitekturasi

| Komponent | Fayl | Vazifa |
|---|---|---|
| Message Analyzer | `core/local_reply/analyzer.py` | normalizatsiya, til (uz/ru/en), xabar turi, uslub, emoji, vaqt mintaqasi |
| Intent Detector | `core/local_reply/lrn_intents.py` | 20 intent, ibora + fuzzy o'xshashlik |
| Context Manager + Memory + Style Learning | `core/local_reply/lrn_context.py` | foydalanuvchi profili, javob tarixi, takrorlanishni oldini olish |
| Response Selector + Personality Filter | `core/local_reply/lrn_selector.py` | static / dynamic / contextual qatlamlar, shaxs shakli va emoji moslashuvi |
| Response Router | `core/local_reply/lrn.py` | lokal javob yoki AI fallback tanlovi |
| Bank | `core/local_reply/lrn_selector.py` (`ResponseBank`) | 4000 javobni yuklash va cache |

Integratsiya: `core/local_reply/engine.py` (userbot va companion uchun umumiy
dvigatel). Mavjud bank javoblari (`userbot/local_replies/uz.json`, `ru.json`,
`companion_desktop/local_replies/uz.json`) saqlanadi va ustuvor qoladi; LRN
yangi intentlar, ingliz tili va kengaytirilgan kontekst uchun ishlaydi.

## 4. Hybrid Response System

1. **Static Responses** — 4000 ta o'zbekcha javob (JSON bank, takrorlanmas ID).
2. **Dynamic Templates** — o'zbek, rus va ingliz tillarida 20 intent uchun
   shablonlar; salomlashishda vaqt qismi (morning/day/evening/night) hisobga olinadi.
3. **Contextual Responses** — oldingi intent va suhbat tarixiga mos javob
   (masalan, maqtovdan keyin quvonch, zerikishdan keyin suhbatni davom ettirish).

Tanlov tartibi: static → dynamic → contextual. Ketma-ket bir xil intent
kelganda contextual qatlam ishlatiladi.

## 5. Xotira va uslub o'rganish

- Har bir foydalanuvchi (`peer_id`) uchun alohida profil:
  til tanlovi, o'rtacha xabar uzunligi, emoji odati, rasmiy/norasmiy uslub.
- Javob xotirasi: `intent`, `response_id`, `category`, `lang`, `style`,
  `layer`, `ts`. Oxirgi 30 javob takrorlanmaydi.
- Saqlash: `memory/lrn_context.json` (`LRN_MEMORY_PATH` bilan o'zgartiriladi),
  atomik yozuv, 2 soniyalik throttle, 5000 foydalanuvchi chegarasi.
- Maxfiy suhbatlarni o'rganishdan chiqarish: `LRN_LEARN_PRIVATE=0` yoki
  `LRN_PRIVATE_PEERS=123,456`.

## 6. Vaqt va ko'p tillilik

- Standart vaqt mintaqasi: `Asia/Tashkent` (UTC+5), `LRN_DEFAULT_TZ` bilan
  `UTC+N` shaklida ham sozlanadi.
- Tillar: o'zbek (asosiy 4000 baza), rus (dinamik shablonlar + mavjud ru bank),
  ingliz (dinamik shablonlar). Til noaniq bo'lsa, suhbatning oldingi tili ishlatiladi.

## 7. AI fallback

LRN quyidagi holatda `None` qaytaradi va mavjud AI oqimi ishlaydi:

- intent ishonchi `0.84` dan past bo'lsa;
- savol murakkab yoki fakt talab qilsa ("nima uchun", "hisobla", "taqqosla",
  "why", "explain", "pochemu" va h.k.);
- matn bo'sh bo'lsa.

Mavjud guard (pul, parol, tahdid, o'z-o'ziga zarar, fraud, prompt-injection),
profil faktlari va circuit breaker o'zgarishsiz ishlaydi.

## 8. Sozlamalar (.env)

```
LRN_ENABLED=1
LRN_BANK_PATH=
LRN_MEMORY_PATH=memory/lrn_context.json
LRN_DEFAULT_TZ=Asia/Tashkent
LRN_LEARN_PRIVATE=1
LRN_PRIVATE_PEERS=
```

## 9. Testlar

`tests/test_lrn.py` quyidagilarni tekshiradi:

- import: 4000 javob, 20x200, yagona ID/matn, dublikat yo'qligi;
- analyzer: til, tur, uslub, vaqt qismi;
- intent: 20 kategoriya + noma'lum matn;
- kontekst: profil, uslub o'rganish, maxfiy istisno, faylga saqlash;
- selektor: static/dynamic/contextual, vaqt, shaxs shakli, emoji;
- router: lokal va AI fallback;
- integratsiya: userbot dvigateli, rus/ingliz, takrorlanmaslik;
- parallel foydalanuvchilar va tezlik.

Ishga tushirish:

```
python -m pytest tests/test_lrn.py tests/test_local_reply.py tests/test_userbot_local_replies.py tests/test_companion_local_reply.py -q
```

## 10. Qolgan muammolar / cheklovlar

- 4000 statik javob faqat o'zbekcha; rus va ingliz tillari dinamik shablonlar
  (keyingi bosqichda har bir til uchun alohida sifat nazorati bilan kengaytirilishi mumkin).
- `yuna-cloud` Render xizmati egasi tomonidan to'xtatilgan — bu LRN ga aloqador emas.
