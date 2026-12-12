================================================================================
 LAPTOP AGENT — CLOUD BOTNING QO'L QISMI
================================================================================

Nima bu: cloud'dagi bot (Render, 24/7) sendagi kompyuterni boshqaradi. Agent
laptopda ishlaydi, cloud'ga O'ZI ulanadi (WebSocket). Router, port ochish yoki
ngrok kerak emas — ulanish laptopdan chiqadi.

Nima uchun kerak: cloud (Linux) mss/cv2/pycaw kabi Windows kutubxonalarini
ko'tara olmaydi. Shuning uchun vositalar (47 ta) laptopda qoladi, bot esa
cloud'da ishlayveradi. Laptop o'chsa userbot va bot ishlashda davom etadi,
faqat kompyuter buyruqlariga "Kompyuter oflayn" javobi qaytadi.


--------------------------------------------------------------------------------
 1. SOZLASH (.env, laptop)
--------------------------------------------------------------------------------

    YUNA_AGENT_URL=https://yuna-cloud.onrender.com
    AGENT_TOKEN=<cloud'dagi AGENT_TOKEN bilan bir xil>
    AGENT_SECRET=<cloud'dagi AGENT_SECRET bilan bir xil>
    AGENT_TOOL_TIMEOUT=120

Ixtiyoriy — faqat ba'zi vositalarni ochish:

    AGENT_ALLOWED_TOOLS=get_system_stats,power_ops,screenshot_ops...


--------------------------------------------------------------------------------
 2. ISHGA TUSHIRISH
--------------------------------------------------------------------------------

    Qo'lda (konsol ko'rinadi):   scripts/laptop_agent_start.bat
    Buyruq bilan:                python -m laptop_agent

Kirishda avtomatik (konsolsiz):

    powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install_agent_autostart.ps1

O'chirish:  scripts/uninstall_agent_autostart.ps1

Ikkinchi nusxa ochilmaydi: memory/.agent.lock band bo'lsa, agent chiqib ketadi.


--------------------------------------------------------------------------------
 3. PROTOKOL
--------------------------------------------------------------------------------

    Cloud -> agent:  {v, type:"tool", id, tool, args, ts, sig}
    Agent -> cloud:  {v, type:"result", id, ok, result, ts, sig}

    - sig = HMAC-SHA256(AGENT_SECRET, kalitlari tartiblangan JSON)
    - ts 90 soniyadan eski bo'lsa agent so'rovni rad etadi
    - agent faqat ruxsat ro'yxatidagi vositalarni bajaradi
    - bir vaqtda bitta agent ulanadi (ikkinchisi 1013 bilan yopiladi)


--------------------------------------------------------------------------------
 4. TEKSHIRISH TARTIBI
--------------------------------------------------------------------------------

    1) Cloud /health:  "agent": {"online": true, "name": "<kompyuter nomi>"}
    2) Telegram'dan:   "batareya qancha"          -> haqiqiy javob
    3) Agentni to'xtat -> "kompyuter holati"      -> "Kompyuter oflayn"
    4) Userbot begona akkauntdan yozadi           -> AI javob beradi
    5) Cloud'ni 20 daqiqa bo'sh qoldir            -> uxlab qolmasligi kerak


--------------------------------------------------------------------------------
 5. MUAMMOLAR
--------------------------------------------------------------------------------

    "Kompyuter oflayn"        -> agent ishlamayapti yoki token mos emas
    "So'rov rad etildi: imzo" -> AGENT_SECRET ikki tomonda bir xil emas
    "Ruxsat yo'q: <tool>"     -> AGENT_ALLOWED_TOOLS ro'yxatida bu vosita yo'q
    "ulanib bo'lmadi"         -> YUNA_AGENT_URL noto'g'ri yoki xizmat uxlagan

Log: memory/agent.log (setup_logging yozadi) va konsol.
================================================================================
