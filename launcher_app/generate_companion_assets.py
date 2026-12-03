"""
Laptopdagi kampanion vizualini (companion_desktop/companion.py `paint_companion`,
protsedural cyberpunk render) launcher uchun SHAFFOF PNG kadrlarga aylantiradi.

Chiqish: launcher_app/app/src/main/assets/characters/<holat>_<kadr>.png
(7 holat x 4 kadr, 512x512, alpha kanalli - orqasida hech qanday binafsha yo'q).

Ishga tushirish (PySide6 o'rnatilgan muhitda):
    python launcher_app/generate_companion_assets.py

Eslatma: `companion` moduli faqat import qilinadi - GUI ishga tushmaydi
(hamma boshlanish `if __name__ == "__main__"` ichida).
"""
import math
import os
import sys

from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

HERE = os.path.dirname(os.path.abspath(__file__))
DESKTOP = os.path.join(os.path.dirname(HERE), "companion_desktop")
OUT_DIR = os.path.join(HERE, "app", "src", "main", "assets", "characters")
sys.path.insert(0, DESKTOP)

import companion  # noqa: E402  (paint_companion + rang konstantalari)

SIZE = 512          # chiqarish o'lchami (200x200 koordinota 2.56x masshtab)
FRAMES = 4

# Launcher YunaState -> desktop hissiyoti (paint_companion `emotion` parametri)
STATE_EMO = {
    "idle": None,
    "happy": "happy",
    "thinking": None,
    "speaking": None,
    "listening": None,
    "sleepy": "sleep",
    "surprised": "surprised",
}


def make_state(emotion, frame, total):
    """paint_companion uchun s dict.

    Kadr POZAsi STATIK (dy=0, look=0) - tana harakati (nafas oshi, tebranish)
    endi launcher tomonida Compose graphicsLayer'da 90/120 Hz silliq
    bajariladi. `t` faqat vizor skaner chizig'i va HUD halqasining mayda
    harakati uchun o'zgaradi.
    """
    t = frame / total * 3.4 + 0.2              # skaner/HUD holati (0..3.4 sikl)
    return {
        "t": t, "dy": 0.0, "rot": 0.0, "sx": 1.0, "sy": 1.0,
        "look": (0.0, 0.0), "blink": 1.0, "lid": 0.0,
        "emotion": emotion, "love_age": 0.0,
    }


def main():
    app = QApplication.instance() or QApplication(sys.argv)  # QPixmap uchun kerak
    os.makedirs(OUT_DIR, exist_ok=True)
    scale = SIZE / 200.0
    written = 0
    for state, emotion in STATE_EMO.items():
        for i in range(FRAMES):
            img = QImage(SIZE, SIZE, QImage.Format_ARGB32_Premultiplied)
            img.fill(0x00000000)               # to'liq shaffof fon
            p = QPainter(img)
            p.scale(scale, scale)
            companion.paint_companion(p, make_state(emotion, i, FRAMES))
            p.end()
            name = f"{state}_{i + 1:02d}.png"
            if not img.save(os.path.join(OUT_DIR, name)):
                raise SystemExit(f"PNG saqlanbadi: {name}")
            written += 1
    print(f"OK: {written} ta kadr -> {OUT_DIR}")


if __name__ == "__main__":
    main()
