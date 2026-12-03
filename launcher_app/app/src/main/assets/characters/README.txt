YUNA QAHRAMONI RASM AKTIVLARI
=============================

Ushbu papka (app/src/main/assets/characters/) 2D Yuna qahramonining
rasm/sprite fayllari uchun mo'ljallangan. HOZIR BU YERDA KADRLAR BOR:
laptopdagi kampanion vizualidan (companion_desktop `paint_companion`)
yasalgan shaffof PNG - 7 holat x 4 kadr. Qayta generatsiya:

    python launcher_app/generate_companion_assets.py

NOMLASH QOIDASI
---------------
  <holat>_<kadr>.png        misol:  idle_01.png, happy_03.png

Holatlar (7 ta, domain/model/YunaState bilan bir xil):
  idle        - kutish
  happy       - xursand (ilova ochildi, savol javob topdi)
  thinking    - o'ylamoqda (AI so'rovi)
  speaking    - javob o'qilmoqda
  listening   - mikrofon tinglayapti
  sleepy      - jim/tinch holat
  surprised   - kutilmagan xato yoki savol

Talablar:
  * PNG, shaffof fonli (alpha kanalli);
  * tavsiya etilgan o'lcham: 512x512 px (kvadrat);
  * bitta holat uchun 1..8 kadr (kadr ko'payganiga qaramay ketma-ket
    01, 02, 03... tartibida);
  * kadrlar soni xohlangan FPS'ga mos: masalan speaking_01..06 = og'iz
    harakati animatsiyasi.

ISHLASH TARTIBI
---------------
character/CharacterAssets.kt `framesFor()` funksiyasi fayllarni shu
nomlash qoidasi bo'yicha qidiradi: mavjud bo'lmagan fayl uchun Canvas
o'rinbosari ishlatiladi, ya'ni ilova yo'q rasmni "bor" deb ko'rsatmaydi.
Rasm qo'shilganda qayta build talab qilinadi (assets APK ichiga joylanadi).
