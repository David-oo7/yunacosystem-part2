YUNA SKYDIVE - EKRANNI KO'RIB BOSHQARADIGAN AGENT
==================================================

Yuna Skydive ekranni ko'radi (skrinshot), Gemini vision modelidan bitta
harakat oladi va uni Windows'da bajaradi: bosish, yozish, scroll, oyna
faollashtirish va hokazo.

ASOSIY FAYLLAR
--------------
yuna_skydive/
    __init__.py   -> run_task, update_task, stop_task
    config.py     -> .env dan sozlamalar
    screen.py     -> skrinshot va koordinata moslash
    brain.py      -> Gemini bilan aloqa va JSON tekshiruvi
    actions.py    -> harakatlarni bajarish (klaviatura/sichqoncha)
    safety.py     -> STOP, pauza, tasdiq, taqiqlar
    overlay.py    -> ekran ustidagi holat paneli (PySide6)
    voice.py      -> ovozli buyruq (ixtiyoriy)
    agent.py      -> asosiy sikl
    prompts.py    -> modelga system prompt
    logger.py     -> log (logs/skydive_YYYY-MM-DD.log)
    cli.py        -> qo'lda test uchun buyruq qatori

SOZLAMALAR (.env)
-----------------
GEMINI_API_KEY             - majburiy (Google AI Studio kaliti)
SKYDIVE_MODEL              - standart: gemini-3.5-flash-lite
SKYDIVE_MAX_STEPS          - standart: 40
SKYDIVE_STEP_DELAY         - standart: 0.8 soniya
SKYDIVE_MOUSE_SPEED        - standart: 0.4 soniya
SKYDIVE_STOP_HOTKEY        - standart: ctrl+alt+q
SKYDIVE_REOPEN_HOTKEY      - standart: ctrl+alt+s
SKYDIVE_DRY_RUN            - standart: false (true - harakat bajarilmaydi)
SKYDIVE_REQUIRE_CONFIRM    - standart: true (xavfli amalda tasdiq)
SKYDIVE_MAX_IMAGE_SIDE     - standart: 1280
SKYDIVE_USER_NOTE          - ixtiyoriy doimiy ko'rsatma
SKYDIVE_MONITOR            - monitor indeksi (standart: 1 = asosiy)
SKYDIVE_DEBUG_SCREENSHOTS  - standart: false (true - skrinshot diskka ham)
SKYDIVE_CONFIRM_TIMEOUT    - standart: 60 soniya
SKYDIVE_VOICE              - standart: false (true - ovozli buyruq)
SKYDIVE_VOICE_HOTKEY       - standart: ctrl+alt+v

BARCHA SOZLAMALAR NAMUNASI: .env.example faylida.

QO'LDA ISHLATISH
----------------
1) Quruq sinov (hech narsa bosilmaydi):
   python -m yuna_skydive.cli --dry-run "Notepad och"

2) Oddiy vazifa:
   python -m yuna_skydive.cli "Notepad ochib 'salom' deb yoz"

3) Overlay siz (konsol):
   python -m yuna_skydive.cli --no-overlay "Kalkulyatorni och"

4) Interaktiv rejim:
   python -m yuna_skydive.cli --interactive

Chiqishda: holat, qadamlar soni, log fayli yo'li chiqadi.

QO'LDA TEST TARTIBI
-------------------
1) --dry-run "Notepad och" -> hech narsa bosilmasligi, log yozilishi.
2) "Notepad ochib 'salom' deb yoz" -> Notepad ochilib, matn yozilishi.
3) "Notepad ga 'o'zbekiston g'alaba' deb yoz" -> o', g' to'g'ri chiqishi.
4) Vazifa ketayotganda Ctrl+Alt+Q -> darhol to'xtashi (STOP).
5) Agent ishlayotganda sichqonchani siljitish -> pauza, "Davom ettirish".
6) Xavfli vazifa ("... 'yubor' so'zini yoz ...") -> tasdiq so'rashi,
   "Yo'q" javobida bajarilmasligi.
7) Brauzerda scroll vazifasi.
8) Overlay: panel, aylana/izoh, tasdiq oynasi ko'rinishi.
9) Vazifa o'rtasida yangi ko'rsatma (overlay/konsol orqali).
10) Ovoz (SKYDIVE_VOICE=true): Ctrl+Alt+V ushlab buyruq aytish.
11) Noto'g'ri GEMINI_API_KEY -> tushunarli xato bilan to'xtashi.
12) Yuna botidan: "ekranni boshqar: Notepad och" yoki
    "kompyuterda Notepad ochib salom yoz qil".

YUNA'GA ULASH
-------------
Kod tomonidan:
    from yuna_skydive import run_task, update_task, stop_task

    natija = run_task("Notepad ochib 'salom' deb yoz")
    # natija - qisqa o'zbekcha matn (masalan: "Bajarildi, 5 qadamda.")

    # ishlayotganda yo'nalishni o'zgartirish yoki to'xtatish:
    update_task("Endi brauzerni och")
    stop_task()

Bot orqali: "ekranni boshqar ..." yoki "kompyuterda ... qil" deb yozilsa,
Yuna `core/orchestrator.py` dagi yagona ulash nuqtasi orqali
`run_task` ni chaqiradi.

MUHIM OGOHLANTIRISH
--------------------
- Agent haqiqiy sichqoncha/klaviaturani boshqaradi. STOP: Ctrl+Alt+Q yoki
  sichqonchani ekran burchagiga olib borish (pyautogui failsafe).
- Skrinshotlar diskka saqlanmaydi (faqat DEBUG rejimida saqlanadi).
- Xavfli amallar oldidan tasdiq so'raladi. Taqiqlangan amallar (tizim
  fayllarini o'chirish, registry o'zgartirish, antivirusni o'chirish)
  tasdiq bilan ham bajarilmaydi.
- Muammo bo'lsa logs/ papkadagi eng so'nggi log faylini yuboring.
