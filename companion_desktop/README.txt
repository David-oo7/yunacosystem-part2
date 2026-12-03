1. start.bat ni ikki marta bosing (birinchi marta PySide6 o'zi o'rnatiladi).
2. Kampanion ish stolingizda paydo bo'ladi.
3. Chap tugma: gapirtirish | sudrash: ko'chirish | o'ng tugma: menyu.
4. Chiqish: o'ng tugma > Chiqish (yoki tray'dagi belgi orqali).
5. OVOZ BILAN OCHISH (voiceprint, offline):
   - Bir marta ro'yxatdan o'ting: o'ng tugma > "🎙 Ovoz qulfiga yozilish"
     (yoki: pythonw companion_desktop\companion.py --enroll-voice).
     Chiqadigan oynada 3 ta namunani mikrofon oldida gapirib berasiz;
     har biri ~4.5 soniya, tugma o'zi to'xtatadi.
   - Bo'saga (.env: VOICE_LOCK_THRESHOLD) avtomatik taklif qilinadi.
   - Keyin qulf ekrani mikrofonni TINGLAYDI: odatiy bir gap aytsangiz,
     ovozingiz tanilib qulf ochiladi. "🎙 OVOZNI O'CHIRISH" tugmasi bilan
     vaqtincha o'chirish mumkin.
   - Parol (COMPANION_PASSCODE) doim ishlaydi - ovozli ochish faqat
     qo'shimcha yo'l. 3 ta xatodan keyin 60 soniya kutish.
   - Butunlay o'chirish: .env da VOICE_LOCK_ENABLED=0
     yoki bot/Telegram orqali: "ovoz bilan ochishni o'chir" (manage_voice_lock
     vositasi: status / enable / disable / set_threshold / add_samples / remove).
   - Ro'yxatga QO'SHIMCHA namuna (eski yozuvlar o'chirilmaydi, 5 tagacha):
     o'ng tugma > "🎙 Ovoz qulfiga qo'shimcha yozilish"
     (yoki: pythonw companion_desktop\companion.py --enroll-voice --append).
     Yorug'lik/bosh ovozga chidamlilik oshadi; 5 tadan oshsa eng eski namuna
     chiqarib tashlanadi.
6. KAMERA SIYOSATI (rasmga olish):
   - Kamera FAQAT parol (PIN) xato kiritilganda rasmga oladi (5 faslga qadar).
   - Ovoz tanilmasa HECH QANDAY rasmga olinmaydi - faqat status yozuvi.
   - Yuz qulfiga ega namunasi (bir marta): python companion_desktop\companion.py
     --enroll-face  (kamera oldida 3 ta namuna yig'iladi).
