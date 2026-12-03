"""
Cyberpunk qizbola kampanion - ish stoli (desktop) versiyasi.
Kutubxona: PySide6 (Qt 6)

Boshqaruv:
  - Chap tugma bosish  -> kampanion gapiradi
  - Chap tugma bilan sudrash -> ekranda istalgan joyga olib borish
  - O'ng tugma -> menyu (o'lcham, doim tepada, chiqish)
  - Ko'zlar kursorni BUTUN ekran bo'ylab kuzatadi
"""
import base64
import json
import math
import os
import random
import re
import subprocess
import sys
import time

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QThread, QTimer, Signal, QTime, QDate, QDateTime, QObject, QEvent, QUrl
from PySide6.QtGui import (QAction, QColor, QCursor, QFont, QFontMetrics, QIcon, QImage,
                           QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                           QPolygonF, QTextCursor)
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFileDialog,
                               QDoubleSpinBox, QFormLayout, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMenu, QMessageBox,
                               QPlainTextEdit, QPushButton, QSpinBox, QSystemTrayIcon,
                               QDateTimeEdit, QTextEdit, QTimeEdit, QVBoxLayout, QWidget)

# ---- Video fon uchun QtMultimedia (bo'lmasa - gradient fon ishlatiladi) ----
try:
    from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput, QVideoSink
    MULTIMEDIA_OK = True
except Exception:  # pragma: no cover - muhitga bog'liq
    MULTIMEDIA_OK = False

# ---- loyiha miyasiga ulanish (core/ va providers/ bitta pog'ona yuqorida) ----
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
ENV_PATH = os.path.join(PROJECT_ROOT, ".env")

# ---------------------------------------------------------------- sozlamalar
BASE_W, BASE_H = 260, 300          # oyna o'lchami (scale = 1 bo'lganda)
ART_X, ART_Y = 30, 94              # kampanion rasmi boshlanadigan joy
BUBBLE_TIME = 3.0                  # gap necha soniya turadi
CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
REMINDERS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reminders.json")
# Alohida screenlock jarayoni faoligining belgisi (ichida PID yoziladi)
LOCK_MARKER = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".lockscreen_active")

CYAN, PINK, MAGENTA, YELLOW = "#19f2ff", "#ff4fa3", "#ff2a8a", "#f5ee3b"


def C(hex_color, alpha=255):
    c = QColor(hex_color)
    c.setAlpha(int(max(0, min(255, alpha))))
    return c


def clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def vgrad(y0, y1, c0, c1):
    g = QLinearGradient(0, y0, 0, y1)
    g.setColorAt(0, QColor(c0))
    g.setColorAt(1, QColor(c1))
    return g


def glow_dot(p, cx, cy, r, color, f=1.0):
    p.setPen(Qt.NoPen)
    for extra, a in ((6, 40), (3, 85)):
        p.setBrush(C(color, a * f))
        p.drawEllipse(QPointF(cx, cy), r + extra, r + extra)
    p.setBrush(C(color, 255 * f))
    p.drawEllipse(QPointF(cx, cy), r, r)


def glow_path(p, path, color, width, f=1.0):
    p.setBrush(Qt.NoBrush)
    for extra, a in ((7, 28), (3.5, 60), (0, 255)):
        pen = QPen(C(color, a * f), width + extra)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.drawPath(path)


def glow_ellipse(p, cx, cy, rx, ry, color, k):
    p.setPen(Qt.NoPen)
    for extra, a in ((6, 35), (3, 70)):
        e = extra * max(k, 0.3)
        p.setBrush(C(color, a))
        p.drawEllipse(QPointF(cx, cy), rx + e, ry + e)
    p.setBrush(C(color))
    p.drawEllipse(QPointF(cx, cy), rx, ry)


def heart_path(cx, cy, r):
    path = QPainterPath()
    path.moveTo(cx, cy + r * 0.95)
    path.cubicTo(cx - r * 1.55, cy + r * 0.05, cx - r * 0.95, cy - r * 1.15, cx, cy - r * 0.35)
    path.cubicTo(cx + r * 0.95, cy - r * 1.15, cx + r * 1.55, cy + r * 0.05, cx, cy + r * 0.95)
    return path


def draw_heart(p, cx, cy, r, color, alpha=255, glow=True):
    path = heart_path(cx, cy, r)
    if glow:
        p.setBrush(Qt.NoBrush)
        for w, a in ((8, 30), (4, 60)):
            pen = QPen(C(color, a * alpha / 255), w)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.drawPath(path)
    p.setPen(Qt.NoPen)
    p.setBrush(C(color, alpha))
    p.drawPath(path)


def sparkle(p, cx, cy, r, color, alpha=255):
    path = QPainterPath()
    q = r * 0.16
    path.moveTo(cx, cy - r)
    path.quadTo(cx + q, cy - q, cx + r, cy)
    path.quadTo(cx + q, cy + q, cx, cy + r)
    path.quadTo(cx - q, cy + q, cx - r, cy)
    path.quadTo(cx - q, cy - q, cx, cy - r)
    p.setPen(Qt.NoPen)
    p.setBrush(C(color, alpha))
    p.drawPath(path)


# ------------------------------------------------------------------ chizish
def paint_companion(p, s):
    """200x200 koordinata tizimida kampanionni chizadi.

    s: t, dy, rot, sx, sy, look, blink, lid, emotion, love_age
    emotion: None | "happy" | "love" | "surprised" | "sleep"
    """
    t = s.get("t", 0.0)
    emo = s.get("emotion")
    sleeping = emo == "sleep"
    p.setRenderHint(QPainter.Antialiasing, True)

    # neon yer nuri
    p.setPen(Qt.NoPen)
    p.setBrush(C(CYAN, 22 if sleeping else 40))
    p.drawEllipse(QPointF(100, 190), 52, 5)

    p.save()
    p.translate(0, s.get("dy", 0.0))
    p.translate(100, 166)
    p.rotate(s.get("rot", 0.0))
    p.scale(s.get("sx", 1.0), s.get("sy", 1.0))
    p.translate(-100, -166)

    # yon qismlar: chap pushti, o'ng ko'k
    side = QRectF(20, 40, 160, 124)
    p.setPen(Qt.NoPen)
    p.setBrush(vgrad(40, 164, "#ff5fb0", "#a30f58"))
    p.drawRoundedRect(side, 56, 56)
    p.save()
    p.setClipRect(QRectF(100, 0, 100, 200))
    p.setBrush(vgrad(40, 164, "#4dfaff", "#0a6f94"))
    p.drawRoundedRect(side, 56, 56)
    p.restore()

    # quloq modullari (uxlaganda LED sekin "nafas oladi")
    led = 0.35 + 0.35 * math.sin(t * 1.4) if sleeping else 1.0
    for cx, col in ((27, "#ff3d9a"), (173, CYAN)):
        p.setPen(QPen(C(col), 2))
        p.setBrush(C("#120a20"))
        p.drawEllipse(QPointF(cx, 101), 10, 10)
        glow_dot(p, cx, 101, 3.2, YELLOW, led)

    # korpus
    p.setPen(QPen(C(CYAN, 140), 1.5))
    p.setBrush(vgrad(30, 162, "#2b1f40", "#090510"))
    p.drawRoundedRect(QRectF(34, 30, 132, 132), 52, 52)
    hl = QPainterPath()
    hl.moveTo(58, 40)
    hl.quadTo(100, 28, 142, 40)
    pen = QPen(C("#ffffff", 36), 3)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawPath(hl)

    # visor
    visor = QRectF(48, 62, 104, 78)
    p.setPen(QPen(C(CYAN, 102), 1))
    p.setBrush(vgrad(62, 140, "#201238", "#06020d"))
    p.drawRoundedRect(visor, 34, 34)
    vpath = QPainterPath()
    vpath.addRoundedRect(visor, 34, 34)
    p.save()
    p.setClipPath(vpath)
    p.setPen(Qt.NoPen)
    p.setBrush(C("#ffffff", 18))
    for y in range(62, 140, 4):                       # skaner chiziqlari
        p.drawRect(QRectF(48, y, 104, 1))
    if not sleeping:
        sy_ = 52 + ((t / 3.4) % 1.0) * 96             # yurib turuvchi yorqin chiziq
        p.setBrush(C(CYAN, 36))
        p.drawRect(QRectF(48, sy_, 104, 7))
    p.setBrush(C("#ffffff", 10))                      # shisha aksi
    p.drawPolygon(QPolygonF([QPointF(60, 66), QPointF(96, 66), QPointF(72, 138), QPointF(52, 138)]))
    p.restore()

    # yonoq (pulslanadi, quvonganda kattalashadi)
    cheeks = {"love": 1.0, "happy": 0.8, "surprised": 0.55, "sleep": 0.35}.get(emo, 0.45)
    pulse = 1 + 0.12 * math.sin(t * 2.6)
    p.setPen(Qt.NoPen)
    p.setBrush(C(MAGENTA, 255 * cheeks))
    rr = (8 if emo not in ("love", "happy") else 9.5) * pulse
    p.drawEllipse(QPointF(63, 124), rr, rr * 0.85)
    p.drawEllipse(QPointF(137, 124), rr, rr * 0.85)

    # og'iz
    mouth = QPainterPath()
    if emo == "surprised":
        mouth.addEllipse(QPointF(100, 127), 3.4, 4.6)
        glow_path(p, mouth, "#ff5fb0", 2.4)
    elif emo in ("love", "happy"):
        mouth.moveTo(90, 123)
        mouth.quadTo(100, 137, 110, 123)
        glow_path(p, mouth, "#ff5fb0", 3.2)
    elif sleeping:
        mouth.moveTo(96, 125)
        mouth.quadTo(100, 128, 104, 125)
        glow_path(p, mouth, "#ff5fb0", 2.6, 0.6)
    else:
        mouth.moveTo(92, 124)
        mouth.quadTo(100, 132, 108, 124)
        glow_path(p, mouth, "#ff5fb0", 3.2)

    # soch: asimmetrik popuk
    p.setPen(Qt.NoPen)
    gl = QLinearGradient(44, 38, 114, 90)
    gl.setColorAt(0, QColor("#ffffff"))
    gl.setColorAt(1, QColor("#ff3d9a"))
    left = QPainterPath()
    left.moveTo(44, 86)
    left.quadTo(42, 52, 74, 38)
    left.lineTo(114, 58)
    left.quadTo(78, 62, 54, 90)
    left.closeSubpath()
    p.setBrush(gl)
    p.drawPath(left)
    gr = QLinearGradient(160, 42, 118, 90)
    gr.setColorAt(0, QColor("#ffffff"))
    gr.setColorAt(1, QColor(CYAN))
    right = QPainterPath()
    right.moveTo(156, 82)
    right.quadTo(160, 54, 132, 42)
    right.lineTo(118, 58)
    right.quadTo(142, 64, 150, 90)
    right.closeSubpath()
    p.setBrush(gr)
    p.drawPath(right)
    clip = QPainterPath()                              # sariq soch qisqichi
    clip.moveTo(74, 38)
    clip.lineTo(88, 52)
    glow_path(p, clip, YELLOW, 3, 0.55 if sleeping else 1.0)

    # ------------------------------------------------------------ ko'zlar
    if emo == "sleep":
        for x0, col in ((80, CYAN), (120, PINK)):
            arc = QPainterPath()
            arc.moveTo(x0 - 11, 103)
            arc.quadTo(x0, 113, x0 + 11, 103)
            glow_path(p, arc, col, 3.4, 0.7)
    elif emo == "happy":
        for x0, col in ((69, CYAN), (109, PINK)):
            arc = QPainterPath()
            arc.moveTo(x0, 109)
            arc.quadTo(x0 + 11, 91, x0 + 22, 109)
            glow_path(p, arc, col, 5)
    elif emo == "love":
        beat = 1 + 0.14 * math.sin(t * 11)
        draw_heart(p, 80, 102, 11 * beat, PINK)
        draw_heart(p, 120, 102, 11 * beat, PINK)
    else:
        surprised = emo == "surprised"
        lx, ly = s.get("look", (0.0, 0.0))
        k = 1.0 if surprised else s.get("blink", 1.0)
        lid = 0.0 if surprised else s.get("lid", 0.0)
        rx, ry = (10.8, 15.2) if surprised else (9.5, 13.5)
        p.save()
        p.translate(lx, ly)
        if lid > 0:                                    # mudragan qovoq
            p.setClipRect(QRectF(60, 102 - ry + lid * 2 * ry * 0.9, 80, 60))
        glow_ellipse(p, 80, 102, rx, ry * k, CYAN, k)
        glow_ellipse(p, 120, 102, rx, ry * k, PINK, k)
        if k > 0.5:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#ffffff"))
            hr = 3.6 if surprised else 3.0
            for cx in (80, 120):
                p.drawEllipse(QPointF(cx + 3, 97), hr, hr)          # katta yaltirash
                p.setBrush(C("#ffffff", 200))
                p.drawEllipse(QPointF(cx - 3.2, 107), 1.6, 1.6)     # kichik yaltirash (yoqimtoy)
                p.setBrush(QColor("#ffffff"))
        if lid > 0:
            p.setClipping(False)
        for col, lines in ((CYAN, (((71, 92), (64, 87)), ((73, 88), (68, 81)))),
                           (PINK, (((129, 92), (136, 87)), ((127, 88), (132, 81))))):
            pen = QPen(C(col), 3)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            for a, b in lines:
                p.drawLine(QPointF(*a), QPointF(*b))
        # kiber ko'z HUD halqasi
        ring_pen = QPen(C(YELLOW, 230), 1.4)
        ring_pen.setDashPattern([3 / 1.4, 5 / 1.4])
        p.save()
        p.translate(120, 102)
        p.rotate((t / 9.0) * 360.0)
        p.setPen(ring_pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(0, 0), 19, 19)
        p.restore()
        p.setPen(QPen(C(YELLOW, 230), 1.4))
        for a, b in (((120, 80), (120, 84)), ((120, 120), (120, 124)),
                     ((98, 102), (102, 102)), ((138, 102), (142, 102))):
            p.drawLine(QPointF(*a), QPointF(*b))
        p.restore()

    # uxlaganda butun tana biroz xira
    if sleeping:
        p.setPen(Qt.NoPen)
        p.setBrush(C("#05020a", 80))
        p.drawRoundedRect(side, 56, 56)

    # hayron: "!" belgisi
    if emo == "surprised":
        ex = QPainterPath()
        ex.moveTo(100, 4)
        ex.lineTo(100, 17)
        glow_path(p, ex, YELLOW, 4)
        glow_dot(p, 100, 25, 2.4, YELLOW)

    p.restore()   # tana transformasi tugadi

    # ----------------------------------------------- tana tashqarisidagi effektlar
    if sleeping:                                       # Zzz
        font = QFont("Consolas")
        font.setStyleHint(QFont.Monospace)
        font.setBold(True)
        for i in range(3):
            ph = (t * 0.4 + i / 3.0) % 1.0
            font.setPixelSize(int(9 + ph * 11))
            p.setFont(font)
            p.setPen(C(CYAN, 230 * math.sin(ph * math.pi)))
            p.drawText(QPointF(146 + ph * 30 + math.sin(ph * 7) * 3, 46 - ph * 40), "z")

    if emo == "love":                                  # ko'tarilayotgan yuraklar
        age = s.get("love_age", 0.0)
        for i in range(6):
            a = age - i * 0.2
            if 0 < a < 1.5:
                x = 100 + (i - 2.5) * 15 + math.sin(a * 6 + i) * 5
                y = 52 - a * 42
                draw_heart(p, x, y, 4.5 + (i % 2) * 2, PINK, 255 * math.sin(clamp(a / 1.5) * math.pi), glow=False)

    if emo in ("happy", "love"):                       # chaqnayotgan yulduzchalar
        for i, (x, y, r) in enumerate(((28, 52, 6), (172, 60, 5), (152, 22, 4.5), (46, 24, 4))):
            tw = 0.5 + 0.5 * math.sin(t * 9 + i * 1.7)
            sparkle(p, x, y, r * (0.6 + 0.5 * tw), YELLOW if i % 2 else "#ffffff", 120 + 135 * tw)


def squash_stretch(s):
    """Sakrash vaqtidagi cho'zilish va yassilanish (sx, sy)."""
    if not 0 <= s < 1:
        return 1.0, 1.0
    st = math.sin(math.pi * s)
    sx, sy = 1 - 0.05 * st, 1 + 0.08 * st
    if s > 0.7:
        sq = math.sin(math.pi * (s - 0.7) / 0.3)
        sx += 0.08 * sq
        sy -= 0.10 * sq
    return sx, sy


def tinted(img, color):
    out = img.copy()
    q = QPainter(out)
    q.setCompositionMode(QPainter.CompositionMode_SourceIn)
    q.fillRect(out.rect(), color)
    q.end()
    return out


# ============================================================ PET RENDER (v2)
# Protsedural cyberpunk render (yuqoridagi paint_companion) — yagona vizual
# dvigatel. Eski sprite (Yuki/Dinora) dvigateli olib tashlandi.
BASE = os.path.dirname(os.path.abspath(__file__))

# ---------- hissiyotlar ----------
# AI hissiyot kalitlari -> v2 protsedural vizual holat (paint_companion).
EMOTIONS = {
    "neutral":   dict(label="Oddiy",        vis=None),
    "happy":     dict(label="Xursand",      vis="happy"),
    "love":      dict(label="Sevgi",        vis="love"),
    "shy":       dict(label="Uyalgan",      vis="love"),
    "angry":     dict(label="Jahldor",      vis="surprised"),
    "sad":       dict(label="Xafa",         vis=None),
    "surprised": dict(label="Hayron",       vis="surprised"),
    "sleepy":    dict(label="Uyqu",         vis="sleep"),
    "laugh":     dict(label="Kulgan",       vis="happy"),
    "thinking":  dict(label="O'ylanmoqda",  vis=None),
    "music":     dict(label="Musiqa",       vis="happy"),
    "wink":      dict(label="Ko'z qirpish", vis="happy"),
}


# ------------------------------------------------- tizim bo'yicha bo'sh turish
# v2 mexanikasi: foydalanuvchi butun KOMPYUTERDA (faqat petda emas) harakat
# qilsa pet uyg'oq qoladi; tizim javo bo'lsa - mudraydi, keyin uyquga ketadi.
if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    try:
        ctypes.windll.kernel32.GetTickCount.restype = wintypes.DWORD
    except Exception:
        pass


def win_idle_seconds():
    """Windows: oxirgi sichqoncha/klaviatura harakatidan beri necha soniya.
    Windows bo'lmasa yoki xato bo'lsa None qaytaradi."""
    if sys.platform != "win32":
        return None
    try:
        info = _LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(_LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        tick = ctypes.windll.kernel32.GetTickCount()
        return ((tick - info.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:
        return None


# ==================================================== AI provider ko'prigi (.env)
# Loyihaning .env faylidagi kalitlar orqali OpenRouter / Gemini / Groq
# providerlarini kampongaga ulaymiz. Og'ir importlar (core.config,
# providers.factory) kech qilinadi va xato bo'lsa ham kampanion yashab turadi.

PROVIDERS = {
    # Bulutdagi yagona Yuna backend (Vercel) — Android bilan bir xil server.
    # Kalit: BACKEND_API_KEY (Vercel Production secret bilan bir xil).
    "yuna_backend": {"label": "Yuna backend (bulut)", "env": "BACKEND_API_KEY",
                     "model_attr": "yuna_backend_model", "key_attr": "backend_api_key"},
    "openrouter": {"label": "OpenRouter", "env": "OPENROUTER_API_KEY",
                   "model_attr": "openrouter_model", "key_attr": "openrouter_api_key"},
    "gemini": {"label": "Gemini (Google)", "env": "GEMINI_API_KEY",
               "model_attr": "gemini_model", "key_attr": "gemini_api_key"},
    "groq": {"label": "Groq", "env": "GROQ_API_KEY",
             "model_attr": "groq_model", "key_attr": "groq_api_key"},
}

# Yunaning QAT'IY asosiy qoidalari (yagona manba: core/rules.py) bilan
# suhbat qilamiz. Bu oyna faqat matnli - tool/lar yuklanmagan.
try:
    from core.rules import YUNA_RULES as _RULES
except Exception:
    _RULES = ""
try:
    from core.rules import persona_block as _persona_block
except Exception:
    def _persona_block(character):
        return ""
try:
    from core.rules import CHARACTER_LABELS as _CHARACTER_LABELS
except Exception:
    _CHARACTER_LABELS = {
        "assistant": "Oddiy yordamchi",
        "mehribon": "Mehribon va romantik",
        "shox": "Sho'x va quvnoq (Rebecca uslubida)",
    }
try:
    from core.rules import character_label as _character_label
except Exception:
    def _character_label(character):
        return _CHARACTER_LABELS.get(character, "Oddiy yordamchi")

CHAT_WINDOW_NOTE = (
    "\n\n# BU SUHBAT OYNASI HAQIDA\n"
    "Sen hozir Yuna kampongining matnli suhbat oynasidasan. Bu yerda tool/lar "
    "yo'q — fayl o'chirish, dastur ochish yoki tizimni boshqarish amallarini "
    "BAJAROLMAYSAN, faqat matn bilan javob berasan. Agar Doston bunday amal "
    "so'rasa, buni asosiy agent (Telegram bot yoki main.py) orqali bajarish "
    "mumkinligini Night City slangi bilan iliq tushuntir. "
    "Javoblaring qisqa, jonli va xarakterli bo'lsin — sen Night City qizisan."
)

# Hissiyot tegi: javobni [emotion] bilan boshlash - pet yuz ifodasini boshqaradi.
EMOTION_TAG_NOTE = (
    "\n\n# HISSIYOT TEGI\n"
    "Javobingni ALBATTA boshida kvadrat qavsdagi hissiyot tegi bilan boshla: "
    "[<emotion>]. Ruxsat etilgan hissiyot kalitlari: "
    "neutral, happy, love, shy, angry, sad, surprised, sleepy, laugh, thinking, "
    "music, wink. Misol: [happy] Salom, Doston! Tegdan keyin toza javob matnini "
    "yoz. Teg o'zi matnda ko'rinmasin - u faqat yuz ifodasi uchun."
)


def _split_emotion_tag(text):
    """Boshidagi [emo] tegini ajratib, (emo, toza_matn) qaytaradi."""
    text = (text or "").strip()
    m = re.match(r"^\[\s*(\w+)\s*\]\s*", text)
    if m:
        key = m.group(1).lower()
        return (key if key in EMOTIONS else "neutral"), text[m.end():].strip()
    return "neutral", text


def _config():
    from core.config import config
    return config


def _reset_provider_cache():
    try:
        import providers.factory as f
        f.clear_provider_cache()
    except Exception:
        pass


def current_character():
    """Tanlangan xarakter: 'assistant' yoki 'mehribon'."""
    try:
        return _config().companion_character
    except Exception:
        return "mehribon"


def apply_character(value):
    try:
        _config().companion_character = value
        return True
    except Exception:
        return False


def chat_system_prompt(plan=None):
    """Asosiy qoidalar + tanlangan xarakter + suhbat oynasi + hissiyot tegi + smart response."""
    base = (_RULES + _persona_block(current_character()) + CHAT_WINDOW_NOTE
            + EMOTION_TAG_NOTE)
    if plan is not None and getattr(plan, "directive", ""):
        base += plan.directive
    return base


def _read_env_file():
    """.env ni qo'lda o'qib {key: value} qaytaradi (har safar yangi qiymat)."""
    data = {}
    try:
        with open(ENV_PATH, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                data[k.strip()] = v.strip()
    except OSError:
        pass
    return data


def get_env_value(key, default=""):
    return _read_env_file().get(key, default)


def set_env_value(key, value):
    """.env faylida bitta kalitni yangilaydi (topilmasa oxiriga qo'shadi)."""
    value = value.strip()
    try:
        with open(ENV_PATH, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        lines = []
    out, found = [], False
    for line in lines:
        if line.strip().startswith(key + "="):
            out.append(f"{key}={value}")
            found = True
        else:
            out.append(line)
    if not found:
        out.append(f"{key}={value}")
    try:
        with open(ENV_PATH, "w", encoding="utf-8") as fh:
            fh.write("\n".join(out) + "\n")
        return True
    except OSError:
        return False


def active_provider():
    try:
        return _config().active_provider
    except Exception:
        return "openrouter"


def provider_label(name=None):
    return PROVIDERS.get(name or active_provider(), PROVIDERS["openrouter"])["label"]


def set_active_provider(name):
    try:
        _config().active_provider = name
    except Exception:
        pass


def get_model(name):
    info = PROVIDERS.get(name)
    if not info:
        return ""
    try:
        return getattr(_config(), info["model_attr"])
    except Exception:
        return ""


def set_model(name, value):
    info = PROVIDERS.get(name)
    if not info:
        return
    try:
        setattr(_config(), info["model_attr"], value.strip())
    except Exception:
        pass


def set_api_key(name, value):
    """Kalitni .env ga yozadi VA ishlayotgan config obyektini ham yangilaydi
    (aks holda factory eski kalit bilan qayta yaratadi)."""
    info = PROVIDERS.get(name)
    if not info:
        return
    value = value.strip()
    set_env_value(info["env"], value)
    try:
        setattr(_config(), info["key_attr"], value)
    except Exception:
        pass


def ask_provider(name, messages, max_tokens=None):
    """Berilgan providerga matnli so'rov yuborib, javob matnini qaytaradi."""
    from providers.factory import get_provider
    prov = get_provider(name)
    if max_tokens is not None:
        try:
            resp = prov.chat(messages, max_tokens=max_tokens)
            return resp.text or ""
        except TypeError:
            pass
    resp = prov.chat(messages)
    return resp.text or ""


def image_data_url(path):
    """Rasm faylini data:image/...;base64 URL'ga aylantiradi."""
    ext = os.path.splitext(path)[1].lower()
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".webp": "image/webp", ".gif": "image/gif", ".bmp": "image/bmp"}.get(ext, "image/jpeg")
    with open(path, "rb") as f:
        return f"data:{mime};base64," + base64.b64encode(f.read()).decode("ascii")


def pick_vision_provider():
    """Rasm uchun ko'rishga qodir providerni tanlaydi.

    Groq rasmni qo'llab-quvvatlamagani uchun faol providerga qarab tanlanmaydi;
    gemini > openrouter tartibida kaliti bor provider olinadi."""
    from providers.factory import get_provider, get_active_provider
    from core.config import config
    for name in ("gemini", "openrouter"):
        if getattr(config, f"{name}_api_key", ""):
            try:
                return get_provider(name)
            except Exception:
                continue
    return get_active_provider()


def ask_vision(messages):
    """Multimodal (rasmli) xabarlarni ko'rish provider'iga yuboradi."""
    resp = pick_vision_provider().chat(messages)
    return resp.text or ""


class ChatWorker(QThread):
    """Provider so'rovi fonda (UI qotib qolmasligi uchun) bajariladi.

    image_path berilsa, rasmni oxirgi xabarga qo'shib vision providerga yuboradi."""
    reply_ok = Signal(str)
    reply_err = Signal(str)

    def __init__(self, provider, messages, image_path=None, max_tokens=None, parent=None):
        super().__init__(parent)
        self.provider = provider
        self.messages = list(messages)
        self.image_path = image_path
        self.max_tokens = max_tokens

    def run(self):
        try:
            if self.image_path:
                data = image_data_url(self.image_path)
                last = self.messages[-1]
                txt = last.get("content") or "Bu rasmni batafsil tushuntir."
                content = [
                    {"type": "text", "text": txt},
                    {"type": "image_url", "image_url": {"url": data}},
                ]
                msgs = self.messages[:-1] + [{"role": "user", "content": content}]
                text = ask_vision(msgs)
            else:
                text = ask_provider(self.provider, self.messages, max_tokens=self.max_tokens)
        except Exception as exc:
            self.reply_err.emit(str(exc))
        else:
            self.reply_ok.emit((text or "").strip())


def _plain_for_voice(text):
    """O'qish uchun matnni soddalashtiradi (markdown/emoji/bo'sh joylar)."""
    import re as _re
    text = (text or "").strip()
    text = _re.sub(r"```.*?```", " ", text, flags=_re.S)
    text = _re.sub(r"[*_`#>\[\]]+", "", text)
    text = _re.sub(r"https?://\S+", "havola", text)
    text = _re.sub(r"\s+", " ", text).strip()
    return text


class SpeakWorker(QThread):
    """Matnni VoiceLab (o'zbek ovozi) yoki edge-tts (neural) bilan audio
    faylga aylantirib, fonda ijro etadi. UI qotib qolmasligi uchun alohida
    oqimda ishlaydi. Bitta vaqtda bitta SpeakWorker faol bo'ladi
    (navbat Companion.speak da)."""
    done = Signal(bool, str)  # (muvaffaq, xato_matn)

    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.text = text

    def run(self):
        try:
            from tools.tts_ops import synthesize_to_file
            from tools.audio_player import play
            path = synthesize_to_file(self.text)
            play(path, volume=_config().tts_volume)
            try:
                os.remove(path)
            except OSError:
                pass
        except Exception as exc:  # noqa: BLE001
            self.done.emit(False, str(exc))
            return
        self.done.emit(True, "")


class ListenWorker(QThread):
    """Tizim audiosini (WASAPI loopback) fonda 'eshitadi' — RMS + PCM
    kadrlarni qaytaradi. PCM segment yig'ish uchun kerak (vaqtinchalik)."""
    result = Signal(object)   # {"rms": float, "ok": bool, "pcm": np|None, "rate": int}

    def run(self):
        try:
            from tools.system_audio import system_audio_capture
            rms, pcm, rate = system_audio_capture(3.0)
        except Exception:  # noqa: BLE001
            rms, pcm, rate = None, None, 0
        self.result.emit({"rms": rms or 0.0, "ok": rms is not None,
                          "pcm": pcm, "rate": rate})


class AudioCommentWorker(QThread):
    """Audio TUGAGANIDAN keyin: WAV'ni Groq Whisper bilan matnga aylantiradi
    va agentdan (chat provider) qisqa izoh tayyorlaydi."""
    done = Signal(bool, str)   # (ok, izoh yoki xato matni)

    def __init__(self, wav_path, parent=None):
        super().__init__(parent)
        self.wav_path = wav_path

    def run(self):
        try:
            text = self._transcribe()
            if not text or len(text.strip()) < 2:
                self.done.emit(True, "")       # soz yo'q (faqat musiqa)
                return
            msgs = [
                {"role": "system", "content": chat_system_prompt()},
                {"role": "user", "content":
                    "Doston hozir laptopda audio eshitti (qo'shiq yoki ovozli "
                    "xabar). Audio tugadi, uning matnga aylantirilgan mazmuni "
                    "quyida. Shunga 1-2 jumlada, jonli va o'z xaratingda izoh "
                    "ber (boshida [emotion] tegi bo'lsin):\n«"
                    + text.strip()[:1500] + "»"},
            ]
            reply = ask_provider(active_provider(), msgs)
            self.done.emit(True, (reply or "").strip())
        except Exception as exc:  # noqa: BLE001
            self.done.emit(False, str(exc))
        finally:
            try:
                os.remove(self.wav_path)      # vaqtinchalik yozuv o'chiriladi
            except OSError:
                pass

    def _transcribe(self):
        if not get_env_value("GROQ_API_KEY"):
            raise RuntimeError("Whisper uchun GROQ_API_KEY kerak (.env ga qo'ying).")
        from providers.factory import get_provider
        return get_provider("groq").transcribe_audio(self.wav_path, language=None)


def _face_verdict() -> str:
    """Kameradan holatni tekshiradi: owner | intruder | absent | skip |
    need_enroll. Ishonchsiz holatlarda 'skip' — qulflash uchun yetarli emas."""
    try:
        from tools import face_ops
        if not face_ops.available():
            return "skip"
        if not face_ops.has_enrollment():
            return "need_enroll"
        ok, stat, detail = face_ops.verify_owner()
        s = (stat or "").lower()
        if ok:
            return "owner"
        if "yuz" in s:                     # 'yuz ko'rinmadi' -> joyida emas
            return "absent"
        if "model" in s or "xato" in s or "kamera" in s or "ro'yxat" in s:
            return "skip"
        return "intruder"                  # foizli o'xshashlik — boshqa odam
    except Exception:  # noqa: BLE001
        return "skip"


def _lock_alive() -> bool:
    """LOCK_MARKER'dagi PID tirikmi? (alohida screenlock jarayoni faolmi)."""
    try:
        with open(LOCK_MARKER, encoding="ascii") as f:
            pid = int(f.read().strip())
    except (OSError, ValueError):
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = ctypes.c_uint()
        k32.GetExitCodeProcess(h, ctypes.byref(code))
        return code.value == 259              # STILL_ACTIVE
    finally:
        k32.CloseHandle(h)


# Yuzni tanish funksiyasi olib tashlandi (v2: qulf faqat parol bilan ochiladi).


def _html_escape(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _set_windows_app_id():
    """Windows taskbar'da Python belgisi o'rniga Yuna ikonkasi chiqishi uchun AppUserModelID o'rnatadi."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("yuna.desktop.companion.1")
    except Exception:
        pass


def _enable_dark_titlebar(widget):
    """Windows 10/11 oynasining sarlavha satrini qorong'i rejimga o'tkazadi."""
    if os.name != "nt":
        return
    try:
        import ctypes
        hwnd = int(widget.winId())
        val = ctypes.c_int(1)
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)
            )
    except Exception:
        pass


def build_app_icon():
    """Yuna'ning protsedural avataridan ko'p o'lchamli QIcon yasaydi."""
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128):
        pm = QPixmap(sz, sz)
        pm.fill(Qt.transparent)
        q = QPainter(pm)
        q.setRenderHint(QPainter.Antialiasing)
        q.scale(sz / 200.0, sz / 200.0)
        paint_companion(q, {"t": 0.0})
        q.end()
        icon.addPixmap(pm)
    return icon


PANEL_CSS = """
QWidget#panel{background:#0b0614;}
QPlainTextEdit#log{background:#080410;color:#19f2ff;border:1px solid #19f2ff;
  font-family:Consolas,'Courier New',monospace;font-size:13px;
  selection-background-color:#ff2a8a;}
QLineEdit{background:#080410;color:#f5ee3b;border:1px solid #ff2a8a;padding:6px;
  font-family:Consolas,'Courier New',monospace;font-size:13px;}
QComboBox{background:#080410;color:#19f2ff;border:1px solid #19f2ff;padding:5px;
  font-family:Consolas,'Courier New',monospace;}
QComboBox QAbstractItemView{background:#080410;color:#19f2ff;
  selection-background-color:#ff2a8a;}
QPushButton{background:#120a20;color:#19f2ff;border:1px solid #19f2ff;
  padding:6px 14px;font-family:Consolas,'Courier New',monospace;font-size:13px;}
QPushButton:hover{background:#ff2a8a;color:#ffffff;border-color:#ff2a8a;}
QPushButton:disabled{color:#4a5a66;border-color:#2a3a44;}
QLabel{color:#19f2ff;font-family:Consolas,'Courier New',monospace;}
QCheckBox{color:#19f2ff;font-family:Consolas,'Courier New',monospace;}
"""


CHAT_CSS = """
QWidget#chatPanel{
  background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #12141a,stop:1 #191c24);
  font-family:'Segoe UI',system-ui,-apple-system,sans-serif;
}
QFrame#chatHeader{
  background:rgba(255,255,255,0.045);
  border:1px solid rgba(255,255,255,0.08);
  border-radius:14px;
}
QLabel#chatTitle{
  color:#f1f5f9;font-size:15px;font-weight:600;background:transparent;border:none;
}
QLabel#chatSub{
  color:#94a3b8;font-size:11px;background:transparent;border:none;
}
QTextEdit#chatLog{
  background:rgba(255,255,255,0.03);
  color:#e2e8f0;
  border:1px solid rgba(255,255,255,0.075);
  border-radius:14px;
  padding:8px;
  font-family:'Segoe UI',system-ui,-apple-system,sans-serif;
  font-size:13px;
  selection-background-color:rgba(148,163,184,0.35);
}
QTextEdit#chatLog QScrollBar:vertical{
  background:transparent;width:6px;margin:6px 2px;
}
QTextEdit#chatLog QScrollBar::handle:vertical{
  background:rgba(255,255,255,0.16);border-radius:3px;min-height:24px;
}
QTextEdit#chatLog QScrollBar::handle:vertical:hover{
  background:rgba(255,255,255,0.28);
}
QTextEdit#chatLog QScrollBar::add-line:vertical,
QTextEdit#chatLog QScrollBar::sub-line:vertical,
QTextEdit#chatLog QScrollBar::add-page:vertical,
QTextEdit#chatLog QScrollBar::sub-page:vertical{
  background:none;height:0px;
}
QFrame#inputCard{
  background:rgba(255,255,255,0.05);
  border:1px solid rgba(255,255,255,0.10);
  border-radius:14px;
}
QLineEdit#chatInput{
  background:transparent;
  color:#f8fafc;
  border:none;
  padding:6px 4px;
  font-family:'Segoe UI',system-ui,-apple-system,sans-serif;
  font-size:13px;
  selection-background-color:rgba(148,163,184,0.35);
}
QPushButton#ghostBtn{
  background:rgba(255,255,255,0.05);
  color:#cbd5e1;
  border:1px solid rgba(255,255,255,0.08);
  border-radius:9px;
  padding:5px 11px;
  font-family:'Segoe UI',system-ui,-apple-system,sans-serif;
  font-size:12px;
}
QPushButton#ghostBtn:hover{
  background:rgba(255,255,255,0.11);
  color:#f8fafc;
  border-color:rgba(255,255,255,0.16);
}
QPushButton#ghostBtn:disabled{
  color:#475569;border-color:rgba(255,255,255,0.04);
}
QPushButton#sendBtn{
  background:rgba(255,255,255,0.14);
  color:#f8fafc;
  border:1px solid rgba(255,255,255,0.18);
  border-radius:10px;
  padding:6px 15px;
  font-family:'Segoe UI',system-ui,-apple-system,sans-serif;
  font-size:12.5px;
  font-weight:600;
}
QPushButton#sendBtn:hover{
  background:rgba(255,255,255,0.22);
  border-color:rgba(255,255,255,0.28);
}
QPushButton#sendBtn:disabled{
  background:rgba(255,255,255,0.04);
  color:#475569;
  border-color:rgba(255,255,255,0.06);
}
QLabel#chatStatus{
  color:#64748b;font-size:11px;padding-left:4px;background:transparent;
}
"""


class ChatWindow(QWidget):
    """Kampongning suhbat oynasi - tanlangan AI provider bilan fonda gaplashadi."""

    def __init__(self, companion):
        super().__init__(None, Qt.Window | Qt.WindowStaysOnTopHint)
        self.companion = companion
        self.history = []
        self.worker = None
        self.pending_image = None
        self.setObjectName("chatPanel")
        self.setStyleSheet(CHAT_CSS)
        self.setWindowTitle("Yuna — Suhbat")
        self.setWindowIcon(build_app_icon())
        _enable_dark_titlebar(self)
        self.resize(480, 580)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 12)
        lay.setSpacing(10)

        # ---- Glassmorphic header ----
        header = QFrame()
        header.setObjectName("chatHeader")
        h_lay = QHBoxLayout(header)
        h_lay.setContentsMargins(12, 9, 10, 9)
        h_lay.setSpacing(10)

        avatar = QLabel()
        avatar.setPixmap(build_app_icon().pixmap(28, 28))
        avatar.setFixedSize(28, 28)
        avatar.setStyleSheet("background:transparent;border:none;")
        h_lay.addWidget(avatar)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(1)
        head = QLabel("Yuna")
        head.setObjectName("chatTitle")
        sub = QLabel(provider_label())
        sub.setObjectName("chatSub")
        title_col.addWidget(head)
        title_col.addWidget(sub)
        h_lay.addLayout(title_col, 1)

        b_clear = QPushButton("Tozalash")
        b_clear.setObjectName("ghostBtn")
        b_clear.setCursor(Qt.PointingHandCursor)
        b_clear.clicked.connect(self.clear_chat)
        b_cfg = QPushButton("Sozlamalar")
        b_cfg.setObjectName("ghostBtn")
        b_cfg.setCursor(Qt.PointingHandCursor)
        b_cfg.clicked.connect(self.companion.open_settings)
        h_lay.addWidget(b_clear)
        h_lay.addWidget(b_cfg)
        lay.addWidget(header)

        # ---- Chat log ----
        self.log = QTextEdit()
        self.log.setObjectName("chatLog")
        self.log.setReadOnly(True)
        lay.addWidget(self.log, 1)

        # ---- Frosted input card ----
        input_card = QFrame()
        input_card.setObjectName("inputCard")
        row = QHBoxLayout(input_card)
        row.setContentsMargins(8, 6, 8, 6)
        row.setSpacing(6)

        self.btn_attach = QPushButton("📎 Rasm")
        self.btn_attach.setObjectName("ghostBtn")
        self.btn_attach.setCursor(Qt.PointingHandCursor)
        self.btn_attach.clicked.connect(self.attach_image)

        self.input = QLineEdit()
        self.input.setObjectName("chatInput")
        self.input.setPlaceholderText("Xabaringizni yozing...")
        self.input.returnPressed.connect(self.send)

        self.btn_send = QPushButton("Yuborish")
        self.btn_send.setObjectName("sendBtn")
        self.btn_send.setCursor(Qt.PointingHandCursor)
        self.btn_send.clicked.connect(self.send)

        row.addWidget(self.btn_attach)
        row.addWidget(self.input, 1)
        row.addWidget(self.btn_send)
        lay.addWidget(input_card)

        self.lbl_status = QLabel("Tayyor.")
        self.lbl_status.setObjectName("chatStatus")
        lay.addWidget(self.lbl_status)

        self._sys("Suhbat boshlandi.")

    def _append_html(self, html):
        cursor = self.log.textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.insertHtml(html)
        self.log.setTextCursor(cursor)
        self.log.ensureCursorVisible()

    def _user(self, text):
        safe = _html_escape(text).replace("\n", "<br>")
        self._append_html(
            "<table width='100%' cellspacing='0' cellpadding='0' style='margin-bottom:8px;'>"
            "<tr><td width='16%'></td>"
            "<td style='background-color:rgba(255,255,255,0.09);padding:9px 13px;'>"
            "<div style='color:#94a3b8;font-size:11px;font-weight:600;margin-bottom:3px;'>Siz</div>"
            "<div style='color:#f8fafc;font-size:13px;line-height:1.45;'>" + safe + "</div>"
            "</td></tr></table>"
        )

    def _bot(self, text):
        safe = _html_escape(text).replace("\n", "<br>")
        self._append_html(
            "<table width='100%' cellspacing='0' cellpadding='0' style='margin-bottom:8px;'>"
            "<tr><td style='background-color:rgba(255,255,255,0.045);padding:9px 13px;'>"
            "<div style='color:#cbd5e1;font-size:11px;font-weight:600;margin-bottom:3px;'>Yuna</div>"
            "<div style='color:#e2e8f0;font-size:13px;line-height:1.45;'>" + safe + "</div>"
            "</td><td width='12%'></td></tr></table>"
        )

    def _sys(self, text):
        safe = _html_escape(text).replace("\n", "<br>")
        self._append_html(
            "<div style='color:#64748b;font-size:11.5px;margin:4px 2px 10px 2px;'>"
            + safe + "</div>"
        )

    def attach_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Rasm tanlang", "",
            "Rasmlar (*.png *.jpg *.jpeg *.webp *.gif *.bmp);;Barcha fayllar (*)")
        if not path:
            return
        self.pending_image = path
        name = os.path.basename(path)
        if len(name) > 18:
            name = name[:16] + "..."
        self.btn_attach.setText("📎 " + name)
        self.lbl_status.setText("Rasm tayyor. Savol yozing yoki Yuborish bosing.")
        self.input.setFocus()

    def _reset_attach(self):
        self.pending_image = None
        self.btn_attach.setText("📎 Rasm")

    # ------------------------------------------------------------------ eslatma
    @staticmethod
    def _parse_reminder(text: str):
        """
        Matndan eslatma ma'lumotini ajratib oladi.
        Qo'llab-quvvatlanadigan formatlar:
          "eslatma qoy soat 17:14"
          "eslatma: dori ichish soat 09:30"
          "eslatma 10 daqiqadan keyin dori ich"
          "eslatma ertaga 15:00 da uchrashuv"
          "eslatma 30 min sport"
        Qaytaradi: (eslatma_matni, timestamp) yoki None
        """
        import re, datetime
        t = text.strip()
        # "eslatma" so'zi bilan boshlangan bo'lsa
        m = re.match(
            r'^eslatma[:\s]+(.+)$', t, re.IGNORECASE
        )
        if not m:
            return None
        body = m.group(1).strip()
        # "qoy", "qo'y", "qo'sh", "ber" kabi buyruq so'zlarini boshidan olib tashlash
        body = re.sub(r"^(qo[ʼ'y]*y|qo[ʼ']sh|ber|set|add)\s+", "", body, flags=re.IGNORECASE).strip()
        now = datetime.datetime.now()

        # --- "soat HH:MM" yoki "HH:MM da" ---
        clock = re.search(r'soat\s+(\d{1,2}):(\d{2})|(\d{1,2}):(\d{2})\s*da\b', body, re.IGNORECASE)
        if clock:
            h = int(clock.group(1) or clock.group(3))
            mn = int(clock.group(2) or clock.group(4))
            at = now.replace(hour=h, minute=mn, second=0, microsecond=0)
            if at <= now:
                at += datetime.timedelta(days=1)
            # Vaqt qismini matndan olib tashlash
            note_text = re.sub(
                r'(soat\s+\d{1,2}:\d{2}|\d{1,2}:\d{2}\s*da\b)', '', body, flags=re.IGNORECASE
            ).strip().strip('-').strip()
            return (note_text or body, at.timestamp())

        # --- "ertaga HH:MM" ---
        tomorrow = re.search(r'ertaga\s+(\d{1,2}):(\d{2})', body, re.IGNORECASE)
        if tomorrow:
            h, mn = int(tomorrow.group(1)), int(tomorrow.group(2))
            at = (now + datetime.timedelta(days=1)).replace(hour=h, minute=mn, second=0, microsecond=0)
            note_text = re.sub(r'ertaga\s+\d{1,2}:\d{2}', '', body, flags=re.IGNORECASE).strip()
            return (note_text or body, at.timestamp())

        # --- "X daqiqadan keyin/so'ng" yoki "X min" ---
        mins = re.search(r'(\d+)\s*(daqiqa|min)\w*(\s*(keyin|so[\'ʼ]ng))?', body, re.IGNORECASE)
        if mins:
            delta = int(mins.group(1))
            at = now + datetime.timedelta(minutes=delta)
            note_text = re.sub(
                r'\d+\s*(daqiqa|min)\w*(\s*(keyin|so[\'ʼ]ng))?', '', body, flags=re.IGNORECASE
            ).strip().strip('-').strip()
            return (note_text or body, at.timestamp())

        # --- "X soatdan keyin" ---
        hours = re.search(r'(\d+)\s*soat\w*(\s*(keyin|so[\'ʼ]ng))?', body, re.IGNORECASE)
        if hours:
            delta = int(hours.group(1))
            at = now + datetime.timedelta(hours=delta)
            note_text = re.sub(
                r'\d+\s*soat\w*(\s*(keyin|so[\'ʼ]ng))?', '', body, flags=re.IGNORECASE
            ).strip().strip('-').strip()
            return (note_text or body, at.timestamp())

        return None

    def send(self):
        if self.worker is not None:
            return
        text = self.input.text().strip()
        img = self.pending_image
        if not text and not img:
            return

        # --- eslatma buyrug'ini to'g'ridan bajar ---
        if text and not img:
            parsed = self._parse_reminder(text)
            if parsed is not None:
                note_text, at_ts = parsed
                self._user(text)
                self.input.clear()
                if note_text:
                    ok = self.companion.add_reminder(note_text, at_ts)
                    if ok:
                        import datetime
                        stamp = datetime.datetime.fromtimestamp(at_ts).strftime("%d.%m %H:%M")
                        reply = f"Eslatma qo'yildi ✔\n📝 {note_text}\n⏰ {stamp}"
                    else:
                        reply = "Eslatma matni bo'sh — nima eslatishimni ayt."
                else:
                    reply = "Eslatma matni tushunilmadi. Masalan: «eslatma soat 17:00 dori ichish»"
                self._bot(reply)
                self.history.append({"role": "user", "content": text})
                self.history.append({"role": "assistant", "content": reply})
                return

        shown = text
        if img:
            label = os.path.basename(img)
            if len(label) > 28:
                label = label[:26] + "..."
            shown = ("[📎 rasm: %s]" % label) + (("\n" + text) if text else "")
        self._user(shown)
        self.input.clear()
        self._reset_attach()
        hist_text = text if text else "Rasm yubordi (tushuntirish so'radi)."
        prior_hist = list(self.history)
        try:
            from core.response_controller import plan_response
            self._current_plan = plan_response(
                hist_text, history=prior_hist, has_image=bool(img)
            )
        except Exception:
            self._current_plan = None
        self.history.append({"role": "user", "content": hist_text})
        msgs = [{"role": "system", "content": chat_system_prompt(plan=self._current_plan)}] + self.history[-20:]
        self.btn_send.setEnabled(False)
        self.btn_attach.setEnabled(False)
        self.input.setEnabled(False)
        self.lbl_status.setText("Yuna o'ylamoqda..." + (" (rasm tahlili)" if img else ""))
        max_tok = self._current_plan.max_tokens if self._current_plan else None
        self.worker = ChatWorker(
            active_provider(), msgs, image_path=img, max_tokens=max_tok, parent=self
        )
        self.worker.reply_ok.connect(self._on_reply)
        self.worker.reply_err.connect(lambda e: self._sys("Xato: " + e))
        self.worker.finished.connect(self._on_done)
        self.worker.start()

    def _on_reply(self, text):
        emo, clean = _split_emotion_tag(text)
        try:
            from core.response_controller import refine_response
            clean = refine_response(
                clean, plan=getattr(self, "_current_plan", None), history=self.history
            )
        except Exception:
            pass
        self.history.append({"role": "assistant", "content": clean})
        self._bot(clean or "(bo'sh javob)")
        self.companion.apply_reply(clean, emo)

    def _on_done(self):
        if self.worker is not None:
            self.worker.deleteLater()
        self.worker = None
        self.btn_send.setEnabled(True)
        self.btn_attach.setEnabled(True)
        self.input.setEnabled(True)
        self.lbl_status.setText("Tayyor.")
        self.input.setFocus()

    def clear_chat(self):
        self.history = []
        self.log.clear()
        self._sys("Suhbat tozalandi.")

    def closeEvent(self, e):
        self.companion.chat_win = None
        super().closeEvent(e)


class SettingsDialog(QDialog):
    """Provider tanlash, model va API kalitni (.env) tahrirlash."""

    def __init__(self, companion):
        super().__init__(companion)
        self.companion = companion
        self.setObjectName("panel")
        self.setStyleSheet(PANEL_CSS)
        self.setWindowTitle("YUNA // SOZLAMALAR")
        self.setMinimumWidth(440)

        form = QFormLayout()
        self.provider_box = QComboBox()
        for key, info in PROVIDERS.items():
            self.provider_box.addItem(info["label"], key)
        i = self.provider_box.findData(active_provider())
        if i >= 0:
            self.provider_box.setCurrentIndex(i)
        form.addRow("AI provider:", self.provider_box)

        self.char_box = QComboBox()
        for _cval, _cname in _CHARACTER_LABELS.items():
            self.char_box.addItem(_cname, _cval)
        ci = self.char_box.findData(current_character())
        if ci >= 0:
            self.char_box.setCurrentIndex(ci)
        form.addRow("Xarakter:", self.char_box)

        self.voice_check = QCheckBox("Javoblarni ovozda o'qib bersin")
        self.voice_check.setChecked(self.companion.voice_enabled)
        form.addRow("", self.voice_check)

        self.voice_sel = QComboBox()
        for _vl, _vv in (
            ("🎀 Madina (o'zbek qiz) — standart",          "uz-UZ-MadinaNeural"),
            ("✨ Ava (multilingual qiz) — tabiiy",          "en-US-AvaMultilingualNeural"),
            ("💫 Emma (multilingual qiz) — yumshoq",        "en-US-EmmaMultilingualNeural"),
            ("🌸 Banu (ozarbayjon qiz) — yaqin ovoz",       "az-AZ-BanuNeural"),
            ("🌟 Aigul (qozoq qiz) — issiq ovoz",           "kk-KZ-AigulNeural"),
            ("🎤 Sardor (o'zbek yigit)",                    "uz-UZ-SardorNeural"),
        ):
            self.voice_sel.addItem(_vl, _vv)
        _vi = self.voice_sel.findData(_config().tts_voice)
        if _vi >= 0:
            self.voice_sel.setCurrentIndex(_vi)
        form.addRow("Ovoz:", self.voice_sel)

        _vl_key = bool(_config().voicelab_api_key)
        vl_hint = QLabel(
            "Ovoz manbai: VoiceLab (asosiy o'zbek ovozi)"
            if _vl_key else
            "Ovoz manbai: edge-tts (VOICELAB_API_KEY .env'da yo'q)")
        vl_hint.setWordWrap(True)
        form.addRow("", vl_hint)

        self.speed_spin = QDoubleSpinBox()
        self.speed_spin.setRange(0.5, 2.0)
        self.speed_spin.setSingleStep(0.05)
        self.speed_spin.setDecimals(2)
        self.speed_spin.setValue(_config().tts_speed)
        self.speed_spin.setToolTip(
            "Ovoz tezligi (0.5-2.0). VoiceLab `speed` parametri; edge-tts'da "
            "foizga aylantiriladi.")
        form.addRow("Tezlik:", self.speed_spin)

        self.volume_spin = QSpinBox()
        self.volume_spin.setRange(0, 100)
        self.volume_spin.setSuffix(" %")
        self.volume_spin.setValue(_config().tts_volume)
        self.volume_spin.setToolTip(
            "Ijro balandligi. VoiceLab API'da volume parametri yo'q — Windows "
            "MCI orqali qo'llanadi.")
        form.addRow("Balandlik:", self.volume_spin)

        # --- Ovoz sinash tugmasi ---
        test_btn = QPushButton("▶  Sinab ko'r")
        test_btn.clicked.connect(self._test_voice)
        form.addRow("", test_btn)

        self.model_edit = QLineEdit()
        form.addRow("Model:", self.model_edit)

        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.Password)
        form.addRow("API kalit:", self.key_edit)

        self.reveal = QCheckBox("Kalitni ko'rsatish")
        self.reveal.toggled.connect(
            lambda on: self.key_edit.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        form.addRow("", self.reveal)

        # --- OpenRouter Multi-Model Router boshqaruvi ---
        self.router_check = QCheckBox("Multi-model router (vazifaga qarab model tanlash)")
        self.router_check.setChecked(bool(getattr(_config(), "openrouter_router_enabled", True)))
        form.addRow("Router:", self.router_check)

        self.mode_box = QComboBox()
        for _m_label, _m_val in (
            ("Auto (vazifaga mos avtomatik)", "auto"),
            ("Smart (sifatga ustuvorlik)", "smart"),
            ("Fast (tezkor javob)", "fast"),
            ("Coding (dasturlash)", "coding"),
            ("Reasoning (chuqur tahlil)", "reasoning"),
            ("Manual (qo'lda tanlash)", "manual"),
        ):
            self.mode_box.addItem(_m_label, _m_val)
        _cur_mode = getattr(_config(), "openrouter_mode", "auto")
        _mi = self.mode_box.findData(_cur_mode)
        if _mi >= 0:
            self.mode_box.setCurrentIndex(_mi)
        form.addRow("Router rejimi:", self.mode_box)

        self.manual_model_box = QComboBox()
        self.manual_model_box.setEditable(True)
        self.manual_model_box.addItem("(standart)", "")
        try:
            from providers.model_registry import get_registry
            for spec in get_registry().all_specs():
                tag = " [PULLIK]" if spec.is_paid else ""
                self.manual_model_box.addItem(f"{spec.display_name}{tag}", spec.model_id)
        except Exception:
            pass
        _cur_man = getattr(_config(), "openrouter_manual_model", "")
        _mni = self.manual_model_box.findData(_cur_man)
        if _mni >= 0:
            self.manual_model_box.setCurrentIndex(_mni)
        elif _cur_man:
            self.manual_model_box.setEditText(_cur_man)
        form.addRow("Manual model:", self.manual_model_box)

        self.allow_paid_check = QCheckBox("Pullik modellarga ruxsat berish")
        self.allow_paid_check.setChecked(bool(getattr(_config(), "openrouter_allow_paid", False)))
        form.addRow("", self.allow_paid_check)

        router_btn = QPushButton("📊 Router holati va Test")
        router_btn.clicked.connect(self._show_router_status)
        form.addRow("", router_btn)

        self.status = QLabel()
        self.status.setWordWrap(True)
        form.addRow(self.status)

        btns = QHBoxLayout()
        save = QPushButton("Saqlash")
        save.clicked.connect(self.save)
        cancel = QPushButton("Bekor qilish")
        cancel.clicked.connect(self.reject)
        btns.addStretch(1)
        btns.addWidget(save)
        btns.addWidget(cancel)

        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addLayout(btns)

        self.provider_box.currentIndexChanged.connect(self._load_fields)
        self._load_fields()

    def _cur(self):
        return self.provider_box.currentData()

    def _load_fields(self):
        key = self._cur()
        self.model_edit.setText(get_model(key))
        self.key_edit.setText(get_env_value(PROVIDERS[key]["env"]))
        has = "mavjud" if self.key_edit.text() else "BO'SH"
        self.status.setText(
            f"{PROVIDERS[key]['label']} - kalit holati: {has}. "
            "Kalitni o'zgartirsangiz .env fayliga yoziladi.")

    def save(self):
        key = self._cur()
        set_active_provider(key)
        set_model(key, self.model_edit.text())
        apply_character(self.char_box.currentData())
        try:
            cfg = _config()
            cfg.tts_voice = self.voice_sel.currentData()
            cfg.tts_speed = self.speed_spin.value()
            cfg.tts_volume = self.volume_spin.value()
            cfg.openrouter_router_enabled = self.router_check.isChecked()
            cfg.openrouter_mode = self.mode_box.currentData()
            manual_val = self.manual_model_box.currentData()
            if manual_val is None:
                manual_val = self.manual_model_box.currentText().strip()
            cfg.openrouter_manual_model = str(manual_val or "")
            cfg.openrouter_allow_paid = self.allow_paid_check.isChecked()
        except Exception:  # noqa: BLE001
            pass
        self.companion.set_voice(self.voice_check.isChecked())
        if self.key_edit.text().strip():
            set_api_key(key, self.key_edit.text())
        _reset_provider_cache()
        QMessageBox.information(
            self, "Saqlandi",
            f"{PROVIDERS[key]['label']} faol provider qilib tanlandi.\n"
            "O'zgarishlar .env va config.yaml ga yozildi.")
        self.accept()

    def _show_router_status(self):
        """Router holati, modellar ro'yxati va jonli test oynasi."""
        dlg = QDialog(self)
        dlg.setObjectName("panel")
        dlg.setStyleSheet(PANEL_CSS)
        dlg.setWindowTitle("YUNA // ROUTER MONITORING & TEST")
        dlg.setMinimumSize(560, 420)

        out = QPlainTextEdit()
        out.setReadOnly(True)

        def _refresh():
            try:
                from providers.factory import get_router_summary
                cfg = _config()
                has_key = "mavjud" if cfg.openrouter_api_key else "YO'Q"
                header = (
                    f"OpenRouter API key: {has_key}\n"
                    f"Router yoqilgan: {cfg.openrouter_router_enabled}\n"
                    f"Pullik modellar ruxsati: {cfg.openrouter_allow_paid}\n"
                    + "=" * 50 + "\n"
                )
                out.setPlainText(header + get_router_summary())
            except Exception as e:
                out.setPlainText(f"Xato: {e}")

        def _run_test():
            test_btn.setEnabled(False)
            out.appendPlainText("\n⏳ Test so'rovi yuborilmoqda...")
            QApplication.processEvents()
            try:
                from providers.factory import get_active_provider
                prov = get_active_provider()
                resp = prov.chat([{"role": "user", "content": "Salom, qisqa javob ber: 2+2=?"}])
                out.appendPlainText(
                    f"✅ Javob ({resp.model}): {resp.text[:200]}\n"
                    f"Usage: {resp.usage}"
                )
            except Exception as e:
                out.appendPlainText(f"❌ Xato: {e}")
            finally:
                test_btn.setEnabled(True)

        _refresh()
        btn_row = QHBoxLayout()
        ref_btn = QPushButton("🔄 Yangilash")
        ref_btn.clicked.connect(_refresh)
        test_btn = QPushButton("▶ Test so'rov")
        test_btn.clicked.connect(_run_test)
        close_btn = QPushButton("Yopish")
        close_btn.clicked.connect(dlg.accept)
        btn_row.addWidget(ref_btn)
        btn_row.addWidget(test_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(close_btn)

        lay = QVBoxLayout(dlg)
        lay.addWidget(out)
        lay.addLayout(btn_row)
        dlg.exec()

    def _test_voice(self):
        """Tanlangan ovozni sinab ko'rish: qisqa matnni fonda o'qib beradi."""
        voice = self.voice_sel.currentData()
        if not voice:
            return
        test_text = "Salom jonim, men Yuna. Ovozim yoqdimi?"
        # Widget qiymatlarini GUI thread'da o'qib olamiz.
        speed = self.speed_spin.value()
        volume = self.volume_spin.value()
        import threading

        def _run():
            # tools/tts_ops orqali: VoiceLab -> edge-tts -> Windows SAPI zaxirasi
            # (internet bo'lmasa ham oyna jim qolmaydi).
            import tempfile
            from pathlib import Path
            try:
                from tools.tts_ops import synthesize_to_file
                from tools.audio_player import play
                prev_voice = prev_speed = None
                try:
                    cfg = _config()
                    prev_voice, prev_speed = cfg.tts_voice, cfg.tts_speed
                    cfg.tts_voice = voice
                    cfg.tts_speed = speed
                except Exception:  # noqa: BLE001
                    pass
                path = None
                try:
                    path = synthesize_to_file(
                        test_text, tempfile.mktemp(suffix=".mp3"))
                    play(path, volume=volume)
                finally:
                    try:
                        cfg = _config()
                        if prev_voice is not None:
                            cfg.tts_voice = prev_voice
                        if prev_speed is not None:
                            cfg.tts_speed = prev_speed
                    except Exception:  # noqa: BLE001
                        pass
                    if path:
                        try:
                            Path(path).unlink(missing_ok=True)
                        except OSError:
                            pass
            except Exception as e:  # noqa: BLE001
                print(f"Ovoz sinash xatosi: {e}")

        threading.Thread(target=_run, daemon=True).start()


class ReminderDialog(QDialog):
    """Eslatma qo'shish: matn + qachon (daqiqa, aniq vaqt yoki sana+vaqt)."""

    def __init__(self, companion):
        super().__init__(companion)
        self.companion = companion
        self.setObjectName("panel")
        self.setStyleSheet(PANEL_CSS)
        self.setWindowTitle("YUNA // ESLATMA QO'SHISH")
        self.setMinimumWidth(420)

        form = QFormLayout()
        form.setSpacing(10)

        self.text_edit = QLineEdit()
        self.text_edit.setPlaceholderText("Nima eslatay? (masalan: dori ichish)")
        form.addRow("Matn:", self.text_edit)

        self.mode_box = QComboBox()
        self.mode_box.addItem("Necha daqiqadan so'ng", "min")
        self.mode_box.addItem("Bugun aniq vaqtda (soat:daqiqa)", "time")
        self.mode_box.addItem("Aniq sana va vaqtda", "datetime")
        form.addRow("Qachon:", self.mode_box)

        # --- daqiqa rejimi ---
        self.min_spin = QSpinBox()
        self.min_spin.setRange(1, 1440)
        self.min_spin.setValue(10)
        self.min_spin.setSuffix(" daqiqa")
        form.addRow("Vaqt:", self.min_spin)

        # --- bugun vaqt rejimi ---
        self.time_edit = QTimeEdit()
        self.time_edit.setDisplayFormat("HH:mm")
        self.time_edit.setTime(QTime.currentTime().addSecs(600))
        form.addRow("Vaqt:", self.time_edit)

        # --- sana+vaqt rejimi ---
        self.datetime_edit = QDateTimeEdit()
        self.datetime_edit.setDisplayFormat("dd.MM.yyyy  HH:mm")
        self.datetime_edit.setDateTime(
            QDateTime(QDate.currentDate(), QTime.currentTime().addSecs(600))
        )
        self.datetime_edit.setCalendarPopup(True)
        form.addRow("Sana/Vaqt:", self.datetime_edit)

        # --- takrorlash ---
        self.repeat_box = QComboBox()
        self.repeat_box.addItem("Bir marta", "once")
        self.repeat_box.addItem("Har kuni (shu vaqtda)", "daily")
        form.addRow("Takrorlash:", self.repeat_box)

        btns = QHBoxLayout()
        ok = QPushButton("✔  Qo'shish")
        ok.setDefault(True)
        ok.clicked.connect(self._add)
        cancel = QPushButton("Bekor")
        cancel.clicked.connect(self.reject)
        btns.addStretch(1)
        btns.addWidget(ok)
        btns.addWidget(cancel)

        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        lay.addLayout(form)
        lay.addLayout(btns)

        self.mode_box.currentIndexChanged.connect(self._toggle)
        self._toggle()
        self.text_edit.setFocus()

    def _toggle(self):
        mode = self.mode_box.currentData()
        self.min_spin.setVisible(mode == "min")
        self.time_edit.setVisible(mode == "time")
        self.datetime_edit.setVisible(mode == "datetime")
        # takrorlash faqat vaqt/datetime rejimida ma'noli
        self.repeat_box.setVisible(mode in ("time", "datetime"))

    def _add(self):
        import datetime
        text = self.text_edit.text().strip()
        if not text:
            self.text_edit.setFocus()
            self.text_edit.setPlaceholderText("⚠ Matn bo'sh bo'lmasin!")
            return
        now = datetime.datetime.now()
        mode = self.mode_box.currentData()
        repeat = self.repeat_box.currentData() if mode in ("time", "datetime") else "once"

        if mode == "min":
            at = now + datetime.timedelta(minutes=self.min_spin.value())
        elif mode == "time":
            t = self.time_edit.time()
            at = now.replace(hour=t.hour(), minute=t.minute(), second=0, microsecond=0)
            if at <= now:
                at = at + datetime.timedelta(days=1)
        else:  # datetime
            qdt = self.datetime_edit.dateTime()
            at = datetime.datetime(
                qdt.date().year(), qdt.date().month(), qdt.date().day(),
                qdt.time().hour(), qdt.time().minute(), 0
            )
            if at <= now:
                self.datetime_edit.setStyleSheet("border: 1px solid #ff2a8a;")
                return

        self.companion.add_reminder(text, at.timestamp(), repeat=repeat)
        self.accept()


class WakeScheduleDialog(QDialog):
    """Laptopni uyqu/hibernate'dan belgilangan vaqtda avtomatik uyg'otish rejasi."""

    def __init__(self, companion):
        super().__init__(companion)
        self.companion = companion
        self.setObjectName("panel")
        self.setStyleSheet(PANEL_CSS)
        self.setWindowTitle("YUNA // UYQU REJASI")
        self.setMinimumWidth(460)

        # --- joriy reja ---
        self.status_lbl = QLabel("Joriy reja yuklanmoqda...")
        self.status_lbl.setStyleSheet(
            "color:#19f2ff;font-family:Consolas,'Courier New',monospace;"
            "font-size:12px;padding:6px;background:#080410;"
            "border:1px solid #1a0a2e;")
        self.status_lbl.setWordWrap(True)
        self._load_status()

        form = QFormLayout()
        form.setSpacing(10)

        self.mode_box = QComboBox()
        self.mode_box.addItem("Aniq vaqtda (soat:daqiqa)", "clock")
        self.mode_box.addItem("Necha daqiqadan so'ng",     "min")
        self.mode_box.addItem("Necha soatdan so'ng",       "hour")
        form.addRow("Vaqt turi:", self.mode_box)

        self.time_edit = QTimeEdit()
        self.time_edit.setDisplayFormat("HH:mm")
        self.time_edit.setTime(QTime.currentTime().addSecs(3600))
        form.addRow("Soat:", self.time_edit)

        self.min_spin = QSpinBox()
        self.min_spin.setRange(5, 1440)
        self.min_spin.setValue(60)
        self.min_spin.setSuffix(" daqiqa")
        form.addRow("Daqiqa:", self.min_spin)

        self.hour_spin = QSpinBox()
        self.hour_spin.setRange(1, 24)
        self.hour_spin.setValue(2)
        self.hour_spin.setSuffix(" soat")
        form.addRow("Soat:", self.hour_spin)

        self.repeat_box = QComboBox()
        self.repeat_box.addItem("Bir martalik", "once")
        self.repeat_box.addItem("Har kuni",     "daily")
        form.addRow("Takrorlash:", self.repeat_box)

        btns = QHBoxLayout()
        ok_btn = QPushButton("✔  Rejani qo'y")
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self._apply)
        cancel_btn = QPushButton("✖  Rejani bekor qil")
        cancel_btn.clicked.connect(self._cancel_schedule)
        close_btn = QPushButton("Yopish")
        close_btn.clicked.connect(self.accept)
        btns.addWidget(ok_btn)
        btns.addWidget(cancel_btn)
        btns.addStretch(1)
        btns.addWidget(close_btn)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addWidget(QLabel("📋 Joriy holat:"))
        lay.addWidget(self.status_lbl)
        lay.addSpacing(6)
        lay.addLayout(form)
        lay.addLayout(btns)

        self.mode_box.currentIndexChanged.connect(self._toggle)
        self._toggle()

    def _toggle(self):
        mode = self.mode_box.currentData()
        self.time_edit.setVisible(mode == "clock")
        self.min_spin.setVisible(mode == "min")
        self.hour_spin.setVisible(mode == "hour")

    def _load_status(self):
        """Joriy uyg'onish rejasini fonda o'qib status_lbl ga yozadi."""
        import threading
        def _run():
            try:
                from tools.power_ops import power_ops
                result = power_ops(action="wake_plan")
            except Exception as e:
                result = f"Xato: {e}"
            # UI thread da yangilash
            from PySide6.QtCore import QMetaObject, Qt as _Qt
            self._status_text = result
            QMetaObject.invokeMethod(self, "_update_status_lbl",
                                     _Qt.ConnectionType.QueuedConnection)
        threading.Thread(target=_run, daemon=True).start()

    from PySide6.QtCore import Slot as _Slot

    @_Slot()
    def _update_status_lbl(self):
        self.status_lbl.setText(getattr(self, "_status_text", "—"))

    def _build_time_str(self) -> str:
        mode = self.mode_box.currentData()
        if mode == "clock":
            t = self.time_edit.time()
            return f"{t.hour():02d}:{t.minute():02d}"
        elif mode == "min":
            return f"+{self.min_spin.value()}m"
        else:
            return f"+{self.hour_spin.value()}h"

    def _apply(self):
        time_str = self._build_time_str()
        mode_str = self.repeat_box.currentData()
        self.status_lbl.setText("Reja qo'yilmoqda...")

        import threading
        def _run():
            try:
                from tools.power_ops import power_ops
                result = power_ops(action="wake_schedule", time=time_str, mode=mode_str)
            except Exception as e:
                result = f"Xato: {e}"
            self._status_text = result
            from PySide6.QtCore import QMetaObject, Qt as _Qt
            QMetaObject.invokeMethod(self, "_update_status_lbl",
                                     _Qt.ConnectionType.QueuedConnection)
            self.companion.show_bubble("Uyg'onish rejasi qo'yildi.")
            self.companion.speak("Uyg'onish rejasi qo'yildi.")
        threading.Thread(target=_run, daemon=True).start()

    def _cancel_schedule(self):
        self.status_lbl.setText("Reja bekor qilinmoqda...")
        import threading
        def _run():
            try:
                from tools.power_ops import power_ops
                result = power_ops(action="wake_cancel")
            except Exception as e:
                result = f"Xato: {e}"
            self._status_text = result
            from PySide6.QtCore import QMetaObject, Qt as _Qt
            QMetaObject.invokeMethod(self, "_update_status_lbl",
                                     _Qt.ConnectionType.QueuedConnection)
            self.companion.show_bubble("Uyg'onish rejasi bekor qilindi.")
        threading.Thread(target=_run, daemon=True).start()


class ReminderListDialog(QDialog):
    """Mavjud eslatmalarni ko'rish va o'chirish."""

    def __init__(self, companion):
        super().__init__(companion)
        self.companion = companion
        self.setObjectName("panel")
        self.setStyleSheet(PANEL_CSS)
        self.setWindowTitle("YUNA // ESLATMALAR RO'YXATI")
        self.setMinimumWidth(480)
        self.setMinimumHeight(320)

        self.list_widget = QListWidget()
        self.list_widget.setStyleSheet(
            "QListWidget{background:#080410;color:#19f2ff;border:1px solid #ff2a8a;"
            "font-family:Consolas,'Courier New',monospace;font-size:13px;}"
            "QListWidget::item:selected{background:#ff2a8a;color:#080410;}"
            "QListWidget::item{padding:6px;border-bottom:1px solid #1a0a2e;}"
        )
        self._refresh()

        btns = QHBoxLayout()
        del_btn = QPushButton("🗑  O'chirish")
        del_btn.clicked.connect(self._delete_selected)
        del_all_btn = QPushButton("Hammasini o'chirish")
        del_all_btn.clicked.connect(self._delete_all)
        add_btn = QPushButton("➕  Yangi eslatma")
        add_btn.clicked.connect(self._add_new)
        close_btn = QPushButton("Yopish")
        close_btn.clicked.connect(self.accept)
        btns.addWidget(del_btn)
        btns.addWidget(del_all_btn)
        btns.addStretch(1)
        btns.addWidget(add_btn)
        btns.addWidget(close_btn)

        info = QLabel("Eslatma yo'q." if not self.companion.reminders else
                      f"Jami: {len(self.companion.reminders)} ta eslatma")
        info.setStyleSheet("color:#ff4fa3;font-size:12px;")
        self.info_lbl = info

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addWidget(self.info_lbl)
        lay.addWidget(self.list_widget)
        lay.addLayout(btns)

    def _refresh(self):
        self.list_widget.clear()
        reminders = sorted(self.companion.reminders, key=lambda r: r.get("at", 0))
        for r in reminders:
            stamp = time.strftime("%d.%m.%Y %H:%M", time.localtime(r.get("at", 0)))
            repeat_label = " 🔁" if r.get("repeat") == "daily" else ""
            item = QListWidgetItem(f"⏰ {stamp}{repeat_label}  —  {r.get('text','')}")
            item.setData(Qt.UserRole, r)
            self.list_widget.addItem(item)
        count = len(self.companion.reminders)
        if hasattr(self, "info_lbl"):
            self.info_lbl.setText(
                "Eslatma yo'q." if count == 0 else f"Jami: {count} ta eslatma"
            )

    def _delete_selected(self):
        item = self.list_widget.currentItem()
        if item is None:
            return
        r = item.data(Qt.UserRole)
        if r in self.companion.reminders:
            self.companion.reminders.remove(r)
            self.companion.save_reminders()
        self._refresh()

    def _delete_all(self):
        if not self.companion.reminders:
            return
        self.companion.reminders.clear()
        self.companion.save_reminders()
        self._refresh()

    def _add_new(self):
        dlg = ReminderDialog(self.companion)
        dlg.exec()
        self._refresh()


# ------------------------------------------------------ ovoz qulfiga yozilish
class VoiceEnrollDialog(QDialog):
    """Eganing ovozini ro'yxatga oladi: 3 ta qisqa namuna yozib, ularning
    embedding'i `memory/voice_login/owner_spk.npy` ga saqlanadi va bo'saga
    (VOICE_LOCK_THRESHOLD) avtomatik taklif qilinadi.

    Matn ahamiyatga ega EMAS - ovozning bosmasi (tembri) tekshiriladi."""

    SAMPLE_SECONDS = 4.5
    PROMPTS = (
        "Yuna, bugun nima ishlaymiz?",
        "Men uyga qaytdim, qulfni och.",
        "Ekranni yoqib, musiqa qo'yib ber.",
    )
    # Qo'shimcha yozilishda boshqa gaplar ishlatiladi - xilma-xil ohang
    # namunalarni mustahkamlaydi.
    PROMPTS_APPEND = (
        "Yuna, boshqa hech kim kiravermasin.",
        "Bu mening ovozim, ekranni ochib ber.",
    )

    def __init__(self, parent=None, append: bool = False):
        super().__init__(parent)
        self._append = bool(append)
        self.prompts = self.PROMPTS_APPEND if self._append else self.PROMPTS
        self.setObjectName("panel")
        self.setStyleSheet(PANEL_CSS)
        self.setWindowTitle(
            "YUNA // OVOZ QULFIGA QO'SHIMCHA YOZILISH" if self._append
            else "YUNA // OVOZ QULFIGA YOZILISH"
        )
        self.setMinimumWidth(460)
        self._rec = None
        self._paths = []
        self._round = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._stop_take)

        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        lay.setContentsMargins(20, 20, 20, 20)

        self.info = QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)

        self.btn = QPushButton("●  YOZISHNI BOSHLASH")
        self.btn.clicked.connect(self._toggle)
        lay.addWidget(self.btn)

        self.report = QLabel("")
        self.report.setObjectName("hint")
        self.report.setWordWrap(True)
        lay.addWidget(self.report)

        close = QPushButton("Yopish")
        close.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)

        self._render()

    # ---- yozib olish ----
    def _render(self):
        if self._round >= len(self.prompts):
            self.info.setText("Namunalarni qayta yozish uchun 'Boshidan'ni bosing.")
            return
        head = ("Mavjud ro'yxatga QO'SHILADI (eski namunalar o'chirilmaydi).\n"
                if self._append else "")
        self.info.setText(
            head +
            f"{self._round + 1}/{len(self.prompts)} namuna — mikrofondan "
            f"{self.SAMPLE_SECONDS:.0f} soniya davomida shu gapni ayting:\n"
            f"    «{self.prompts[self._round]}»\n"
            "Tabiiy ovozda, o'rtacha balandlikda gapiring (shovqin kam bo'lsin).")

    def _toggle(self):
        if self._rec is not None and self._rec.is_recording:
            self._stop_take()
            return
        self._start_take()

    def _start_take(self):
        try:
            from tools.mic_ops import MicRecorder
        except Exception as exc:
            self.report.setText(f"⚠ Mikrofon kutubxonasi yo'q: {exc}")
            return
        self._rec = MicRecorder()
        try:
            self._rec.start()
        except Exception as exc:
            self.report.setText(f"⚠ Mikrofonni ochib bo'lmadi: {exc}")
            self._rec = None
            return
        self.btn.setText("■  TO'XTATISH")
        self.report.setText("● Yozilmoqda...")
        self._timer.start(int(self.SAMPLE_SECONDS * 1000))

    def _stop_take(self):
        if self._rec is None or not self._rec.is_recording:
            return
        self._timer.stop()
        try:
            path = self._rec.stop()
        except Exception as exc:
            path = ""
            self.report.setText(f"⚠ Yozishda xato: {exc}")
        if path:
            self._paths.append(path)
            self._round += 1
            self.report.setText(f"✔ {self._round} namuna olindi.")
        else:
            self.report.setText("⚠ Bo'sh yozuv — qaytadan urinib ko'ring.")
        self._rec = None
        self.btn.setText("●  YOZISHNI BOSHLASH")
        if self._round >= len(self.prompts):
            self._finish_enroll()
        else:
            self._render()

    def _restart(self):
        for p in self._paths:
            try:
                os.remove(p)
            except OSError:
                pass
        self._paths, self._round = [], 0
        self.report.setText("")
        self.btn.setText("●  YOZISHNI BOSHLASH")
        self._render()

    # ---- saqlash ----
    def _finish_enroll(self):
        try:
            from tools import voiceprint_ops
        except Exception as exc:
            self.report.setText(f"⚠ voiceprint moduli yo'q: {exc}")
            return
        ok, n, detail, thr = voiceprint_ops.enroll_from_samples(
            self._paths, append=self._append)
        if not ok:
            self.report.setText(f"✖ {detail}")
            self._round = 0
            self.btn.setText("●  QAYTA BOSHLASH")
            self._render()
            return
        set_env_value("VOICE_LOCK_THRESHOLD", f"{thr:.3f}")
        set_env_value("VOICE_LOCK_ENABLED", "1")
        # Shu jarayon ham darhol yangi qiymatni ko'rsin (os.getenv orqali).
        os.environ["VOICE_LOCK_THRESHOLD"] = f"{thr:.3f}"
        os.environ["VOICE_LOCK_ENABLED"] = "1"
        for p in self._paths:            # vaqtinchalik WAVlar kerak emas
            try:
                os.remove(p)
            except OSError:
                pass
        self.report.setText("✔ " + detail + "\nEndi qulf ekrani ovozangizni kutadi.")
        self.btn.setText(
            "●  BOSHIDAN (eski namunalarni ham o'chirib qayta yozish)"
            if self._append else "●  BOSHIDAN (qayta yozish)")
        self.btn.clicked.disconnect()
        self.btn.clicked.connect(self._restart_all)

    def _restart_all(self):
        self.btn.clicked.disconnect()
        self.btn.clicked.connect(self._toggle)
        # 'Boshidan' endi TO'LIQ yozilish: eski namunalar almashtiriladi
        # (aks holda qator-qator qo'shib, ro'yxat to'lib qolardi).
        self._append = False
        self.prompts = self.PROMPTS
        self.setWindowTitle("YUNA // OVOZ QULFIGA YOZILISH")
        self._restart()

    def closeEvent(self, e):
        self._timer.stop()
        if self._rec is not None and self._rec.is_recording:
            try:
                self._rec.stop()
            except Exception:
                pass
        super().closeEvent(e)


# ------------------------------------------------------------------- oyna
# Foydalanuvchi menyudan 'Chiqish'ni tanlaganda o'rnatiladi. Bu bayroq
# quyidagi watchdog (_relaunch_self) ilovani qayta ko'tarishining oldini
# oladi - ya'ni 'Chiqish' haqiqiy, butunlay chiqish bo'ladi.
USER_EXIT = False


class Companion(QWidget):
    """v2 protsedural cyberpunk pet + Yuna miyasi (suhbat/ovoz/eslatma/qulf)."""

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg or {}
        self.scale = float(self.cfg.get("scale", 1.0) or 1.0)
        self.on_top = bool(self.cfg.get("on_top", True))
        self.user = self.cfg.get("user_name", "Doston") or "Doston"
        self.name = self.cfg.get("companion_name") or "Yuna"
        self.idle_sleep = int(self.cfg.get("idle_sleep_seconds", 180) or 180)
        self.tray = None
        self.chat_win = None

        flags = Qt.FramelessWindowHint | Qt.Tool
        if self.on_top:
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Kampanion")
        self.apply_scale(self.scale)
        self._place()

        now = time.perf_counter()
        self.t0 = now
        self.look = [0.0, 0.0]
        self.blink_until = 0.0
        self.next_blink = now + 2.0
        self.hop_start = -10.0
        self.glitch_until = 0.0
        self.next_glitch = now + random.uniform(4, 7)
        self.next_idle = now + random.uniform(60, 120)
        self.msg = ""
        self.msg_t = -100.0
        self.msg_i = 0
        self.love_i = 0
        # his-tuyg'ular
        self.emotion = None
        self.emotion_until = 0.0
        self.love_start = 0.0
        self.sleeping = False
        self.sleep_locked = False
        self.drowsy = False
        self.lid = 0.0
        self.clicks = []
        self.emo_name = "neutral"     # AI hissiyot kaliti (menyu/tegingiz uchun)
        # uyqu aniqlash (butun tizim bo'yicha)
        self._idle_cache = 0.0
        self._idle_check = 0.0
        self._last_cur = QCursor.pos()
        self._last_move = now
        # sichqoncha
        self._press = None
        self._dragged = False

        # ---- inline chat: kiritish pill + yuborish + tezkor tugmalar ----
        self.inline_history = []
        self._inline_worker = None
        self._build_chat_ui()

        # ---- ovozli javob va ovozli eslatmalar ----
        self.voice_enabled = bool(self.cfg.get("voice_enabled", True))
        self._speak_queue = []
        self._speak_worker = None
        self.reminders = self._load_reminders()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)

        self.remind_timer = QTimer(self)
        self.remind_timer.timeout.connect(self._remind_tick)
        self.remind_timer.start(3000)

        # ---- musiqa "tinglash" (siz bilan birga, tizim audio loopback) ----
        self.listen_music = bool(self.cfg.get("listen_music", True))
        self._listen_worker = None
        self._music_playing = False
        self._music_beats = 0
        self._music_quiet = 0
        self._audio_seg = []          # joriy audio segment PCM bo'laklari
        self._audio_seg_secs = 0.0
        self._audio_seg_rate = 0
        self._audio_worker = None     # AudioCommentWorker (transkripsiya+izoh)
        self._last_comment_ts = 0.0
        self.listen_timer = QTimer(self)
        self.listen_timer.timeout.connect(self._music_check)
        self.listen_timer.start(4000)

        # Kamera qo'riqchisi (10 daqiqalik avtomatik screenlock) olib tashlandi
        # — foydalanuvchi so'rovi bo'yicha. Qo'lda qulflash menyuda qoladi.
        self._hidden_by_lock = False   # --lock rejimdagi qulfda yashiringanmiz

        QTimer.singleShot(600, self.react)
        self.set_emotion("happy", dur=4, say=False)

    # ---- joylashuv / o'lcham ----
    def apply_scale(self, s):
        self.scale = s
        self.resize(int(BASE_W * s), int(BASE_H * s))

    def _place(self):
        x, y = self.cfg.get("x"), self.cfg.get("y")
        if x is not None and y is not None:
            for scr in QApplication.screens():
                if scr.availableGeometry().contains(QPoint(int(x) + 20, int(y) + 20)):
                    self.move(int(x), int(y))
                    return
        geo = QApplication.primaryScreen().availableGeometry()
        self.move(geo.right() - self.width() - 30, geo.bottom() - self.height() - 10)

    def save_cfg(self):
        data = {
            "x": int(self.x()), "y": int(self.y()), "scale": self.scale,
            "on_top": self.on_top,
            "voice_enabled": self.voice_enabled,
            "listen_music": self.listen_music,
            "user_name": self.user,
            "companion_name": self.cfg.get("companion_name", ""),
            "idle_sleep_seconds": self.idle_sleep,
        }
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def set_scale(self, s):
        self.apply_scale(s)
        self.cfg["scale"] = s
        self._reposition_chat_ui()
        self.save_cfg()

    def set_on_top(self, on):
        self.on_top = on
        self.setWindowFlag(Qt.WindowStaysOnTopHint, on)
        self.show()
        self.save_cfg()

    # ---- suhbat / sozlamalar oynalari
    def open_chat(self):
        if self.chat_win is None:
            self.chat_win = ChatWindow(self)
        self.chat_win.show()
        self.chat_win.raise_()
        self.chat_win.activateWindow()

    def clear_chat(self):
        if self.chat_win is not None:
            self.chat_win.clear_chat()
        else:
            self.show_bubble("Tozalash uchun avval Suhbat oynasini oching.")

    def open_settings(self):
        SettingsDialog(self).exec()

    def set_character(self, value):
        apply_character(value)
        lbl = _character_label(value)
        self.show_bubble("Xarakter: " + lbl)
        if self.chat_win is not None:
            self.chat_win._sys("Xarakter almashtirildi: " + lbl)

    def show_bubble(self, text):
        text = (text or "").strip()
        if text:
            self.say(text)

    # ---- ovozli javob (neural, qiz ovozi) ----
    def speak(self, text, prefix=""):
        """Matnni ovozda o'qish navbatiga qo'yadi (agar ovoz yoqilgan bo'lsa)."""
        if not self.voice_enabled:
            return
        clean = _plain_for_voice(text)
        if not clean:
            return
        full = (prefix.strip() + ". " + clean) if prefix else clean
        self._speak_queue.append(full)
        self._pump_speak()

    def _pump_speak(self):
        if self._speak_worker is not None or not self._speak_queue:
            return
        entry = self._speak_queue.pop(0)
        # entry: str yoki ("force", str)
        is_force = isinstance(entry, tuple) and entry[0] == "force"
        chunk = entry[1] if is_force else entry
        if not is_force and not self.voice_enabled:
            # Ovoz o'chiq — force bo'lmagan navbatdagilarni o'tkazib yuboramiz
            # Lekin navbatda force bor bo'lsa uni topamiz
            remaining_force = [e for e in self._speak_queue if isinstance(e, tuple) and e[0] == "force"]
            self._speak_queue.clear()
            self._speak_queue.extend(remaining_force)
            if self._speak_queue:
                self._pump_speak()
            return
        chunk = _plain_for_voice(chunk)
        if not chunk:
            self._pump_speak()
            return
        self._speak_worker = SpeakWorker(chunk, self)
        self._speak_worker.done.connect(self._on_speak_done)
        self._speak_worker.start()

    def _speak_reminder(self, text):
        """Eslatma matnini ovozda o'qiydi (voice_enabled holatidan qat'iy nazar)."""
        speak_text = "Diqqat! Eslatma. " + (text or "")
        # Oddiy navbatni tozalab, eslatmani force sifatida birinchi qo'yamiz
        self._speak_queue = [e for e in self._speak_queue
                             if isinstance(e, tuple) and e[0] == "force"]
        self._speak_queue.insert(0, ("force", speak_text))
        self._pump_speak()

    def _on_speak_done(self, ok, err):
        self._speak_worker = None
        if not ok:
            self.save_cfg()
            if self.chat_win is not None:
                self.chat_win._sys("Ovozda xato (internet kerakmi?): " + (err or "")[:80])
        self._pump_speak()

    def set_voice(self, on):
        self.voice_enabled = bool(on)
        self.save_cfg()
        if not self.voice_enabled:
            # force (eslatma) navbatlarini saqlab, oddiylarini tozalaymiz
            self._speak_queue = [e for e in self._speak_queue
                                 if isinstance(e, tuple) and e[0] == "force"]
        self.show_bubble("Ovozli javob: " + ("yoqilgan" if self.voice_enabled else "o'chirilgan"))
        if self.voice_enabled:
            self.speak("Ovozli javob yoqildi.")

    # ---- musiqa tinglash (siz qo'ygan trekni loopback orqali 'eshitadi') ----
    def set_listen(self, on):
        self.listen_music = bool(on)
        if not self.listen_music:
            self._music_playing = False
            self._music_beats = self._music_quiet = 0
            self._audio_seg, self._audio_seg_secs = [], 0.0
        self.save_cfg()
        self.show_bubble("Musiqani tinglash: " + ("yoqilgan" if self.listen_music else "o'chirilgan"))

    def _music_check(self):
        if not self.listen_music or self._listen_worker is not None:
            return
        if self.sleeping or self.drowsy or self._press is not None:
            return  # uxlab turganda yoki sudrayotganda tinglamaymiz
        self._listen_worker = ListenWorker(self)
        self._listen_worker.result.connect(self._on_listen)
        self._listen_worker.start()

    def _on_listen(self, res):
        self._listen_worker = None
        if not res.get("ok"):
            # Loopback qurilmasi topilmadi — tinglashni o'chiramiz
            self.listen_music = False
            self.listen_timer.stop()
            self.save_cfg()
            return
        rms, pcm, rate = res["rms"], res["pcm"], res["rate"]
        if rms >= 0.01:                       # audio eshitilyapti — segment yig'amiz
            self._music_quiet = 0
            self._music_beats += 1
            if pcm is not None and len(pcm):
                self._audio_seg.append(pcm)
                self._audio_seg_secs += len(pcm) / float(rate or 44100)
                self._audio_seg_rate = rate or self._audio_seg_rate
            # 2 ketma-ket eshitish -> audio boshlandi
            if not self._music_playing and self._music_beats >= 2:
                self._music_playing = True
                self.set_emotion("music", dur=8, say=False)
                self.hop_start = time.perf_counter()
            # trek TUGAGUNCHA animatsiya uzluksiz: musiqa yuzi + ritmik
            # sakrash (har ~4 sekda) — eshitib turgani ko'rinib tursin
            elif self._music_playing:
                nowp = time.perf_counter()
                if self.emotion == "happy" or nowp >= self.emotion_until - 1.0:
                    self.set_emotion("music", dur=8, say=False)
                    self.hop_start = nowp
            if self._audio_seg_secs >= 75:    # juda uzun — shu yerda uzamiz
                self._finish_audio_segment()
        else:
            self._music_beats = 0
            if self._music_playing:
                self._music_quiet += 1
                if self._music_quiet >= 2:    # ~8 sek jimlik -> audio tugadi
                    self._finish_audio_segment()

    def _finish_audio_segment(self):
        """Audio segment tugadi: WAV ga yozib, agent transkripsiya + izoh
        beradi (fonda — UI qotmaydi)."""
        self._music_playing = False
        self._music_quiet = 0
        chunks, secs = self._audio_seg, self._audio_seg_secs
        rate = self._audio_seg_rate or 44100
        self._audio_seg, self._audio_seg_secs = [], 0.0
        if not chunks or secs < 4 or self._audio_worker is not None:
            return                              # juda qisqa yoki band
        now = time.perf_counter()
        if now - self._last_comment_ts < 15:    # spam oldini olish
            return
        self._last_comment_ts = now
        import tempfile
        wav = os.path.join(tempfile.gettempdir(),
                           "aelira_listen_%d.wav" % int(time.time()))
        try:
            from tools.system_audio import save_wav
            save_wav(wav, chunks, rate)
        except Exception:  # noqa: BLE001
            return
        self._audio_worker = AudioCommentWorker(wav, self)
        self._audio_worker.done.connect(self._on_audio_comment)
        self._audio_worker.start()

    def _on_audio_comment(self, ok, text):
        self._audio_worker = None
        if not ok:
            self.show_bubble("Audio tahlilida xato: " + (text or "")[:100])
            return
        if text:
            self.apply_reply(text)              # [emo] teg -> yuz + pufak + ovoz

    # ---- ovozli eslatmalar ----
    def _load_reminders(self):
        try:
            with open(REMINDERS_PATH, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return [r for r in data if isinstance(r, dict) and r.get("text")]
        except (OSError, ValueError):
            pass
        return []

    def save_reminders(self):
        try:
            with open(REMINDERS_PATH, "w", encoding="utf-8") as f:
                json.dump(self.reminders, f, ensure_ascii=False)
        except OSError:
            pass

    def add_reminder(self, text, at_ts, repeat="once"):
        text = (text or "").strip()
        if not text:
            self.show_bubble("Eslatma matni bo'sh.")
            return False
        self.reminders.append({"at": int(at_ts), "text": text, "repeat": repeat})
        self.save_reminders()
        stamp = time.strftime("%d.%m %H:%M", time.localtime(at_ts))
        self.show_bubble("Eslatma qo'yildi: %s (%s)" % (text[:36], stamp))
        if self.chat_win is not None:
            self.chat_win._sys("Eslatma: %s  -  %s" % (text, stamp))
        self.speak("Eslatma qo'yildi. %s" % text)
        return True

    def _remind_tick(self):
        now = time.time()
        due = [r for r in self.reminders if int(r.get("at", 0)) <= now]
        for r in due:
            self._fire_reminder(r)

    def _fire_reminder(self, r):
        if r not in self.reminders:
            return  # allaqachon ishlangan
        self.reminders = [x for x in self.reminders if x is not r]
        self.save_reminders()
        text = r.get("text", "")
        self.wake()
        self.set_emotion("happy", dur=6, say=False)
        self.jump()
        self.show_bubble("⏰ Eslatma: " + text)
        if self.chat_win is not None:
            self.chat_win._sys("⏰ Eslatma: " + text)
        # har kunlik takrorlash
        if r.get("repeat") == "daily":
            import datetime
            next_ts = int(r.get("at", 0)) + 86400
            self.reminders.append({"at": next_ts, "text": text, "repeat": "daily"})
            self.save_reminders()
        # Windows bildirishnomasi
        try:
            from tools.system_ops import show_notification
            show_notification("⏰ Yuna eslatmasi", text)
        except Exception:  # noqa: BLE001
            pass
        # Ovozli eslatma — voice_enabled sozlamasidan qat'iy nazar o'qiladi
        self._speak_reminder(text)

    def open_reminder_dialog(self):
        ReminderDialog(self).exec()

    def open_reminder_list(self):
        ReminderListDialog(self).exec()

    def open_wake_schedule(self):
        WakeScheduleDialog(self).exec()

    def open_voice_enroll(self, append: bool = False):
        """Qulfni ovoz bilan ochish uchun eganing ovozini yozib oladi.
        append=True -> mavjud ro'yxatga qo'shimcha namuna yozadi."""
        VoiceEnrollDialog(self, append=append).exec()

    def _manual_lock(self):
        """Menyudan qo'lda qulflash."""
        app = QApplication.instance()
        # IdleWatcher orqali qulflaymiz — mavjud bo'lsa
        for child in app.children():
            if isinstance(child, IdleWatcher):
                child._trigger_lock()
                return
        # IdleWatcher yo'q — to'g'ridan qulflaymiz
        self.hide()
        lock = LockScreen()

        def _done(unlocked):
            if unlocked:
                self.show()
                self._lock_ref = None
                return
            # Hech qachon chiqib ketmaymiz — qulfni qayta ko'rsatamiz
            nl = LockScreen()
            nl._on_done = _done
            self._lock_ref = nl
        lock._on_done = _done
        self._lock_ref = lock      # reference saqlaymiz (GC'dan himoya)

    # ---- hissiyot / gapirish / harakat dvigateli ----
    # ---- his-tuyg'ularni v2 vizualiga boglash ----
    def set_visual(self, vis, dur=5.0):
        now = time.perf_counter()
        if vis == "sleep":
            self.sleep_now()
            return
        self.sleep_locked = False
        if self.sleeping:
            self.sleeping = False
        if vis:
            self.emotion = vis
            self.emotion_until = now + dur
            if vis == "love":
                self.love_start = now
        else:
            self.emotion = None
            self.emotion_until = 0.0

    def set_emotion(self, name, dur=None, say=True):
        e = EMOTIONS.get(name) or EMOTIONS["neutral"]
        self.emo_name = name
        d = dur if dur is not None else 5.0
        self.set_visual(e["vis"], d if d and d > 0 else 5.0)

    def jump(self):
        self.hop_start = time.perf_counter()

    def say(self, text, dur=None):
        self.msg = text or ""
        self.msg_t = time.perf_counter()

    def react(self, kind="happy"):
        now = time.perf_counter()
        self.hop_start = now
        self.glitch_until = now + 0.45
        self.next_idle = now + random.uniform(60, 120)
        if kind == "love":
            self.emotion, self.emotion_until, self.love_start = "love", now + 2.2, now
        else:
            self.emotion, self.emotion_until = "happy", now + 0.9

    def pet(self):
        """Foydalanuvchi kampanionni bosdi (tez-tez bossa - 'love')."""
        self.wake()
        now = time.perf_counter()
        self._last_move = now
        self.clicks = [c for c in self.clicks if now - c < 2.5] + [now]
        self.react("love" if len(self.clicks) >= 3 else "happy")

    def sleep_now(self):
        self.sleeping, self.sleep_locked, self.drowsy = True, True, False
        self.emotion = None
        self.emotion_until = 0.0
        self.msg = ""

    def fall_asleep(self, now):
        self.sleeping, self.drowsy = True, False
        self.emotion = None
        self.msg = ""

    def wake_up(self, now):
        self.sleeping = self.drowsy = False
        self.sleep_locked = False
        self.emotion, self.emotion_until = "surprised", now + 1.0
        self.hop_start = now
        self.glitch_until = now + 0.35
        self.next_idle = now + random.uniform(60, 120)

    def wake(self):
        """Pet'ni uyg'otish (foydalanuvchi aralashganda)."""
        self._last_move = time.perf_counter()
        self.sleep_locked = False
        if self.sleeping or self.drowsy:
            self.wake_up(time.perf_counter())

    def apply_reply(self, text, emo=None):
        """AI javobini qabul qilish: [emo] teg -> v2 yuz, toza matn -> pufak + ovoz."""
        if emo is None:
            emo, text = _split_emotion_tag(text)
        self.wake()
        self.set_emotion(emo if emo in EMOTIONS else "neutral", dur=7, say=False)
        self.say((text or "")[:220])
        self.speak(text)

    def poke(self):
        self.pet()

    # ---- bo'sh turish (butun tizim bo'yicha) ----
    def idle_seconds(self, now):
        if now - self._idle_check < 0.25:
            return self._idle_cache
        self._idle_check = now
        v = win_idle_seconds()
        if v is None:                                   # Windows bo'lmasa: faqat kursor
            cur = QCursor.pos()
            if cur != self._last_cur:
                self._last_cur, self._last_move = cur, now
            v = now - self._last_move
        self._idle_cache = v
        return v

    # ---- asosiy tsikl ----
    def tick(self):
        now = time.perf_counter()
        # --- alohida screenlock nazorati: qulf ochiqkunda yo'qolamiz,
        #     qulf yopilsin o'z joyimizga qaytamiz (kompanion yopilmaydi) ---
        if _lock_alive():
            if self.isVisible():
                self.hide()
                self._hidden_by_lock = True
        elif self._hidden_by_lock:
            self._hidden_by_lock = False
            self.show()
        idle = self.idle_seconds(now)
        drowsy_at = self.idle_sleep - min(25, self.idle_sleep * 0.25)

        if idle >= self.idle_sleep:
            if not self.sleeping:
                self.fall_asleep(now)
        elif self.sleeping:
            if idle < 1.5 and not self.sleep_locked:
                self.wake_up(now)
        elif idle >= drowsy_at:
            if not self.drowsy:
                self.drowsy = True
            self.lid = 0.12 + 0.5 * clamp((idle - drowsy_at) / max(1.0, self.idle_sleep - drowsy_at))
        else:
            self.drowsy = False
        if not self.drowsy:
            self.lid = 0.0

        awake = not self.sleeping and not self.drowsy

        # kampanion doim bir joyda turadi (yurish olib tashlangan)
        if self.sleeping:
            tx = ty = 0.0
        else:
            center = self.mapToGlobal(QPoint(int((ART_X + 100) * self.scale),
                                             int((ART_Y + 100) * self.scale)))
            cur = QCursor.pos()
            dx, dy = cur.x() - center.x(), cur.y() - center.y()
            d = math.hypot(dx, dy) or 1.0
            k = min(1.0, d / 300.0)
            tx, ty = dx / d * 7 * k, dy / d * 5 * k
        self.look[0] += (tx - self.look[0]) * 0.3
        self.look[1] += (ty - self.look[1]) * 0.3

        if now >= self.next_blink:
            self.blink_until = now + (0.22 if self.drowsy else 0.13)
            self.next_blink = now + 0.13 + random.uniform(1.2 if self.drowsy else 2.2, 3.0 if self.drowsy else 5.2)
        if now >= self.next_glitch:
            if not self.sleeping:
                self.glitch_until = now + 0.3
            self.next_glitch = now + random.uniform(5, 9)
        if now >= self.next_idle and self._press is None and awake:
            self.react("happy")
        self.update()

    def current_emotion(self, now):
        if self.sleeping:
            return "sleep"
        if now < self.emotion_until:
            return self.emotion
        if self._press is not None and self._dragged:
            return "surprised"
        return None

    def state(self, now):
        t = now - self.t0
        if self.sleeping:
            dy = -1.6 * (1 - math.cos(2 * math.pi * t / 4.5))
        else:
            dy = -4.0 * (1 - math.cos(2 * math.pi * t / 3.6))
        rot = self.look[0] * 0.35
        s = (now - self.hop_start) / 0.5
        if 0 <= s < 1:
            if s < 0.35:
                u = s / 0.35
                dy += -22 * math.sin(u * math.pi / 2)
                rot += -4 * u
            elif s < 0.7:
                u = (s - 0.35) / 0.35
                dy += -22 * math.cos(u * math.pi / 2)
                rot += -4 + 7 * u
            else:
                rot += 3 * (1 - (s - 0.7) / 0.3)
        sx, sy = squash_stretch(s)
        if self.sleeping:
            sy *= 1 + 0.02 * math.sin(2 * math.pi * t / 4.5)
        emo = self.current_emotion(now)
        return {"t": t, "dy": dy, "rot": rot, "sx": sx, "sy": sy,
                "look": tuple(self.look),
                "blink": 0.08 if now < self.blink_until else 1.0,
                "lid": self.lid, "emotion": emo,
                "love_age": now - self.love_start}

    def paintEvent(self, _):
        now = time.perf_counter()
        st = self.state(now)
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing
                         | QPainter.SmoothPixmapTransform)
        p.scale(self.scale, self.scale)

        if now < self.glitch_until:                     # RGB-glitch effekti
            dpr = self.devicePixelRatioF() * self.scale
            img = QImage(int(BASE_W * dpr), int(BASE_H * dpr), QImage.Format_ARGB32_Premultiplied)
            img.setDevicePixelRatio(dpr)
            img.fill(Qt.transparent)
            ip = QPainter(img)
            ip.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing
                              | QPainter.SmoothPixmapTransform)
            ip.translate(ART_X, ART_Y)
            paint_companion(ip, st)
            ip.end()
            off = random.choice((2, 3, 4, 5))
            vy = random.choice((-1, 0, 1))
            p.setOpacity(0.85)
            p.drawImage(QPointF(-off, vy), tinted(img, C(MAGENTA)))
            p.drawImage(QPointF(off, -vy), tinted(img, C(CYAN)))
            p.setOpacity(1.0)
            p.drawImage(QPointF(0, 0), img)
        else:
            p.save()
            p.translate(ART_X, ART_Y)
            paint_companion(p, st)
            p.restore()

        self.draw_bubble(p, now)

    def draw_bubble(self, p, now):
        el = now - self.msg_t
        if not self.msg or el > BUBBLE_TIME:
            return
        font = QFont("Consolas")
        font.setStyleHint(QFont.Monospace)
        font.setPixelSize(12)
        p.setFont(font)
        fm = QFontMetrics(font)
        maxw = int(BASE_W * 0.82)
        flags = int(Qt.TextWordWrap | Qt.AlignLeft)
        r = fm.boundingRect(0, 0, maxw, 10000, flags, self.msg)
        w = min(r.width() + 24, BASE_W - 8)
        h = r.height() + 16
        x = (BASE_W - w) / 2
        y = 8
        alpha = clamp(min(el / 0.12, (BUBBLE_TIME - el) / 0.3))
        shown = int(el / 0.035)
        p.save()
        p.setOpacity(alpha)
        p.setPen(Qt.NoPen)
        p.setBrush(C(MAGENTA))
        p.drawRect(QRectF(x + 3, y + 3, w, h))
        p.setBrush(C("#0b0614"))
        p.setPen(QPen(C(CYAN), 1))
        p.drawRect(QRectF(x, y, w, h))
        p.setPen(Qt.NoPen)
        p.setBrush(C(CYAN))
        mx = BASE_W / 2
        p.drawPolygon(QPolygonF([QPointF(mx - 6, y + h), QPointF(mx + 6, y + h), QPointF(mx, y + h + 7)]))
        p.setPen(C(CYAN))
        p.drawText(QRectF(x + 12, y + 8, w - 18, h - 12), flags, self.msg[:shown])
        p.restore()

    # ---- inline chat UI (rasmga mos uslub) ----
    def _build_chat_ui(self):
        self.input = QLineEdit(self)
        self.input.setPlaceholderText(f"{self.name}ga yozing...")
        self.input.setFocusPolicy(Qt.ClickFocus)
        self.input.setStyleSheet(
            "QLineEdit{background:rgba(255,255,255,238);border:2px solid #f2a7c3;"
            "border-radius:21px;padding:6px 48px 6px 18px;font-size:14px;color:#3a2a33;}")
        self.input.returnPressed.connect(self.submit_inline)

        self.send_btn = QPushButton("\u2192", self)
        self.send_btn.setFixedSize(34, 34)
        self.send_btn.setFocusPolicy(Qt.NoFocus)
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.setStyleSheet(
            "QPushButton{background:#ff8fb8;border:none;border-radius:17px;"
            "color:white;font-size:17px;font-weight:bold;}"
            "QPushButton:hover{background:#ff6fa3;}")
        self.send_btn.clicked.connect(self.submit_inline)

        self._quick_btns = []
        specs = [
            ("\U0001f4ac", "Suhbat oynasi", self.open_chat),
            ("\U0001f60a", "Hissiyotni almashtirish", self._cycle_emotion),
            ("\U0001f319", "Uxlatish / uyg'otish", self._toggle_sleep),
            ("\u22ef", "Ko'proq", self._show_menu_popup),
        ]
        for glyph, tip, fn in specs:
            b = QPushButton(glyph, self)
            b.setToolTip(tip)
            b.setFixedSize(40, 40)
            b.setFocusPolicy(Qt.NoFocus)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                "QPushButton{background:rgba(255,182,208,235);border:2px solid #ffffff;"
                "border-radius:20px;color:#7a3350;font-size:17px;}"
                "QPushButton:hover{background:#ff8fb8;color:white;}")
            b.clicked.connect(fn)
            self._quick_btns.append(b)
        self._reposition_chat_ui()
        # UI dastlab yashirin — faqat kursor ustiga kelganda ko'rinadi
        self.input.installEventFilter(self)
        self._chat_ui_on = True
        self._set_chat_ui_visible(False)

    def _reposition_chat_ui(self):
        """Chat UI oyna masshtabiga moslashadi — kichik versiyada ham
        tugmalar/pill oynaning ichiga to'liq sig'adi."""
        if not hasattr(self, "input"):
            return
        s = max(0.55, min(1.6, self.scale or 1.0))
        W, H = self.width(), self.height()
        # ---- kiritish pilli + yuborish tugmasi ----
        pill_h = max(26, int(42 * s))
        pill_w = max(110, W - int(30 * s))
        px, py = int(15 * s), H - pill_h - int(8 * s)
        self.input.setGeometry(px, py, pill_w, pill_h)
        self.input.setStyleSheet(
            "QLineEdit{background:rgba(255,255,255,238);border:2px solid #f2a7c3;"
            f"border-radius:{pill_h // 2}px;"
            f"padding:2px {int(46 * s)}px 2px {int(16 * s)}px;"
            f"font-size:{max(10, int(14 * s))}px;color:#3a2a33;}}")
        ssz = max(20, int(34 * s))
        self.send_btn.setFixedSize(ssz, ssz)
        self.send_btn.setGeometry(px + pill_w - ssz - int(5 * s),
                                  py + (pill_h - ssz) // 2, ssz, ssz)
        self.send_btn.setStyleSheet(
            "QPushButton{background:#ff8fb8;border:none;"
            f"border-radius:{ssz // 2}px;color:white;"
            f"font-size:{max(11, int(17 * s))}px;font-weight:bold;}}"
            "QPushButton:hover{background:#ff6fa3;}")
        # ---- dumaloq tez tugmalar: o'ng chekkada, balandlikka sig'adigan ----
        btns = getattr(self, "_quick_btns", [])
        n = len(btns)
        if not n:
            return
        gap = max(3, int(8 * s))
        sz = max(20, int(40 * s))
        sig_mas = (H - 16 - (n - 1) * gap) // n     # oynaning bo'sh balandligi
        sz = max(18, min(sz, sig_mas))
        total = n * sz + (n - 1) * gap
        bx = W - sz - max(2, int(6 * s))
        by = max(4, (H - total) // 2)
        for i, b in enumerate(btns):
            b.setFixedSize(sz, sz)
            b.setGeometry(bx, by + i * (sz + gap), sz, sz)
            b.setStyleSheet(
                "QPushButton{background:rgba(255,182,208,235);border:2px solid #ffffff;"
                f"border-radius:{sz // 2}px;color:#7a3350;"
                f"font-size:{max(9, int(17 * s))}px;}}"
                "QPushButton:hover{background:#ff8fb8;color:white;}")

    # ---- hover: chat UI faqat kursor ustida turganda ko'rinadi ----
    def _set_chat_ui_visible(self, on):
        if getattr(self, "_chat_ui_on", None) == on:
            return
        self._chat_ui_on = on
        for wd in [self.input, self.send_btn, *self._quick_btns]:
            wd.setVisible(on)

    def _maybe_hide_chat_ui(self):
        pt = self.mapFromGlobal(QCursor.pos())
        if self.rect().contains(pt) or self._is_typing():
            return  # kursor hali oynada yoki foydalanuvchi yozmoqda
        self._set_chat_ui_visible(False)

    def enterEvent(self, ev):
        super().enterEvent(ev)
        self._set_chat_ui_visible(True)

    def leaveEvent(self, ev):
        super().leaveEvent(ev)
        QTimer.singleShot(80, self._maybe_hide_chat_ui)

    def eventFilter(self, obj, ev):
        # input fokusi yo'qolganda (bosqa joyga bosilsa) UI yashirilsin
        if obj is getattr(self, "input", None) and ev.type() == QEvent.FocusOut:
            QTimer.singleShot(80, self._maybe_hide_chat_ui)
        return super().eventFilter(obj, ev)

    def _is_typing(self):
        return self.input is not None and self.input.hasFocus()

    def submit_inline(self):
        if self._inline_worker is not None:
            return
        text = self.input.text().strip()
        if not text:
            return
        self.input.clear()
        self.input.clearFocus()
        self.last_interact = time.time()
        parsed = ChatWindow._parse_reminder(text)
        if parsed is not None:
            note_text, at_ts = parsed
            if note_text:
                self.add_reminder(note_text, at_ts)
            return
        self.set_emotion("thinking", dur=0, say=False)
        self.say("...", 30)
        self.inline_history.append({"role": "user", "content": text})
        msgs = ([{"role": "system", "content": chat_system_prompt()}]
                + self.inline_history[-20:])
        self._inline_worker = ChatWorker(active_provider(), msgs, parent=self)
        self._inline_worker.reply_ok.connect(self._on_inline_reply)
        self._inline_worker.reply_err.connect(self._on_inline_err)
        self._inline_worker.finished.connect(self._on_inline_done)
        self._inline_worker.start()

    def _on_inline_reply(self, text):
        self.inline_history.append({"role": "assistant", "content": (text or "").strip()})
        self.apply_reply(text)

    def _on_inline_err(self, err):
        self.apply_reply("[sad] Miya bilan bog'lanib bo'lmadi. Tarmoq yoki API kalitni tekshir.")

    def _on_inline_done(self):
        if self._inline_worker is not None:
            self._inline_worker.deleteLater()
        self._inline_worker = None

    def _cycle_emotion(self):
        keys = [k for k in EMOTIONS if k != "sleepy"]
        try:
            i = keys.index(self.emo_name)
        except ValueError:
            i = -1
        self.set_emotion(keys[(i + 1) % len(keys)])

    def _toggle_sleep(self):
        if self.sleeping:
            self.wake()
            self.set_emotion("happy", dur=3, say=False)
        else:
            self.set_emotion("sleepy", say=False)

    def _show_menu_popup(self):
        build_menu(self).exec(QCursor.pos())

    # ---- sichqoncha / klaviatura ----
    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._press = ev.globalPosition().toPoint()
            self._origin = self.frameGeometry().topLeft()
            self._dragged = False
            self._last_move = time.perf_counter()

    def mouseMoveEvent(self, ev):
        if self._press is not None and ev.buttons() & Qt.LeftButton:
            delta = ev.globalPosition().toPoint() - self._press
            if self._dragged or delta.manhattanLength() > 4:
                if not self._dragged:
                    self.wake()
                    self.set_visual("surprised", 30)
                self._dragged = True
                self.move(self._origin + delta)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton and self._press is not None:
            self._press = None
            if self._dragged:
                self.set_emotion("happy", dur=3, say=False)
                self.save_cfg()
            else:
                self.pet()

    def contextMenuEvent(self, ev):
        build_menu(self).exec(ev.globalPos())

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Escape:
            self.input.clearFocus()

    def quit_app(self):
        """Menyudagi 'Chiqish' - kompanionni butunlay yopadi.

        USER_EXIT bayrog'ini ko'taradi, shunda __main__ oxiridagi watchdog
        (_relaunch_self) yangi nusxani ko'tarmaydi. Aks holda oddiy app.quit()
        qayta tug'ilishga olib kelar edi ('never-close' dizayni).
        """
        global USER_EXIT
        USER_EXIT = True
        try:
            if getattr(self, "tray", None) is not None:
                self.tray.hide()
        except (RuntimeError, AttributeError):
            pass
        app = QApplication.instance()
        if app is not None:
            app.quit()
        else:
            self.close()


MENU_CSS = """
QMenu{background:#0b0614;color:#19f2ff;border:1px solid #19f2ff;padding:4px;
      font-family:Consolas,'Courier New',monospace;font-size:12px}
QMenu::item{padding:6px 20px}
QMenu::item:selected{background:#ff2a8a;color:#ffffff}
QMenu::separator{height:1px;background:rgba(25,242,255,90);margin:4px 8px}
"""


def build_menu(w, tray_mode=False):
    m = QMenu()
    m.setStyleSheet(MENU_CSS)
    if tray_mode:
        act = m.addAction("Yashirish" if w.isVisible() else "Ko'rsatish")
        act.triggered.connect(lambda: w.setVisible(not w.isVisible()))
    m.addAction("Suhbat (Chat)").triggered.connect(w.open_chat)
    m.addAction("Tozalash").triggered.connect(w.clear_chat)
    m.addAction("Sozlamalar").triggered.connect(w.open_settings)
    voice = QAction("Ovozli javob", m)
    voice.setCheckable(True)
    voice.setChecked(w.voice_enabled)
    voice.toggled.connect(w.set_voice)
    m.addAction(voice)
    listen = QAction("🎵 Musiqani tinglash", m)
    listen.setCheckable(True)
    listen.setChecked(w.listen_music)
    listen.toggled.connect(w.set_listen)
    m.addAction(listen)
    m.addAction("Eslatma qo'shish").triggered.connect(w.open_reminder_dialog)
    m.addAction("Eslatmalarni ko'rish").triggered.connect(w.open_reminder_list)
    m.addAction("⏰ Uyg'onish rejasi").triggered.connect(w.open_wake_schedule)
    m.addAction("🎙 Ovoz qulfiga yozilish").triggered.connect(
        lambda: w.open_voice_enroll())
    m.addAction("🎙 Ovoz qulfiga qo'shimcha yozilish").triggered.connect(
        lambda: w.open_voice_enroll(append=True))
    m.addSeparator()
    # ---- hissiyotlar (pet yuz ifodalari) ----
    em = m.addMenu("Hissiyotlar")
    em.setStyleSheet(MENU_CSS)
    for ekey, eval_ in EMOTIONS.items():
        em.addAction(eval_["label"], lambda _=False, k=ekey: w.set_emotion(k))
    # ---- xarakter rejimi (persona / ohang) ----
    x = m.addMenu("Xarakter rejimi")
    x.setStyleSheet(MENU_CSS)
    for cval, cname in _CHARACTER_LABELS.items():
        ca = QAction(cname, x)
        ca.setCheckable(True)
        ca.setChecked(current_character() == cval)
        ca.triggered.connect(lambda _=False, v=cval: w.set_character(v))
        x.addAction(ca)
    m.addSeparator()
    if w.sleeping:
        m.addAction("Uyg'otish").triggered.connect(w.wake)
    else:
        m.addAction("Uxlatish").triggered.connect(w.sleep_now)
    m.addAction("🔒 Qulflash").triggered.connect(w._manual_lock)
    size = m.addMenu("O'lcham")
    size.setStyleSheet(MENU_CSS)
    for name, val in (("Kichik", 0.75), ("O'rtacha", 1.0), ("Katta", 1.5)):
        a = QAction(name, size)
        a.setCheckable(True)
        a.setChecked(abs(w.scale - val) < 0.02)
        a.triggered.connect(lambda _=False, v=val: w.set_scale(v))
        size.addAction(a)
    top = QAction("Doim tepada", m)
    top.setCheckable(True)
    top.setChecked(w.on_top)
    top.triggered.connect(w.set_on_top)
    m.addAction(top)
    if not tray_mode and w.tray is not None:
        m.addAction("Yashirish").triggered.connect(w.hide)
    m.addSeparator()
    m.addAction("Chiqish").triggered.connect(w.quit_app)
    return m


def make_tray(w):
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return None
    tray = QSystemTrayIcon(build_app_icon(), w)
    tray.setToolTip("Kampanion")
    menu = build_menu(w, tray_mode=True)
    menu.aboutToShow.connect(lambda: None)
    tray.setContextMenu(menu)

    def refresh():
        # menyu har ochilganda "Yashirish/Ko'rsatish" nomi to'g'ri bo'lsin
        new = build_menu(w, tray_mode=True)
        tray.setContextMenu(new)
        tray._menu = new
    tray._menu = menu
    tray.activated.connect(lambda r: (w.setVisible(not w.isVisible()), refresh())
                           if r == QSystemTrayIcon.Trigger else None)
    tray.show()
    return tray


def load_cfg():
    cfg = {
        "user_name": "Doston",
        "companion_name": "",
        "scale": 1.0,
        "on_top": True,
        "idle_sleep_seconds": 180,
        "voice_enabled": True,
        "listen_music": True,
    }
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    return cfg


def _find_lock_video():
    """Qulf ekrani uchun fon videosini izlaydi. Foydalanuvchi videoni o'zi
    qo'yadi. Ustuvorlik tartibi:
      1) companion_desktop/lock_bg.mp4 (yoki .mov/.avi/.mkv/.webm/.m4v)
      2) companion_desktop/lock_bg/ papkasidagi birinchi video
    Topilmasa None (gradient fon qoladi)."""
    if not MULTIMEDIA_OK:
        return None
    here = os.path.dirname(os.path.abspath(__file__))
    exts = (".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v")
    for e in exts:
        p = os.path.join(here, "lock_bg" + e)
        if os.path.isfile(p):
            return p
    folder = os.path.join(here, "lock_bg")
    if os.path.isdir(folder):
        vids = sorted(f for f in os.listdir(folder) if f.lower().endswith(exts))
        if vids:
            return os.path.join(folder, vids[0])
    return None


class SnapWorker(QThread):
    """Parol xato terilganda kameradan fonda rasm oladi (UI qotmaydi).
    Rasm memory/camera/cam_*.jpg ga saqlanadi (tools.camera_ops)."""
    done = Signal(bool, str)

    def run(self):
        try:
            from tools.camera_ops import capture_camera_frame
            path = capture_camera_frame()
        except Exception as exc:  # noqa: BLE001 - kamera yo'q/.band bo'lishi mumkin
            self.done.emit(False, str(exc))
            return
        self.done.emit(True, path)


class VoiceUnlockWorker(QThread):
    """Qulf ekrani orqasida DOIMY "quloq": mikrofondan bloklar oladi,
    VadSegmenter gap bo'lagini ajratadi, bo'lak ega ovoz namunasi (voiceprint)
    bilan solishtiriladi. Hammasi shu thread'da - UI qotmaydi.

    Xavfsizlik:
      * urinishlar AttemptLedger'da cheklangan (3 xato -> 60 s kutish,
        jami 40 bo'lakdan so'ng ovozli ochish bu seansda o'chadi);
      * parol kiritish HECH QACHON o'chirmaydi - bu faqat qo'shimcha yo'l;
      * ovoz tanilmasa KAMERA ISHLAMAYDI (intruder snap faqat xato parolda);
      * mikrofon/model bo'lmasa jarayon o'lmaydi, `unavailable` bilan xabar
        beradi va parol rejimiga qaytamiz.
    """
    result = Signal(bool, str, str)     # (mos_mi, qisqa_holat, batafsil)
    unavailable = Signal(str)           # ovozli ochish imkoni bo'lmadi
    cooldown = Signal(float)            # kutish vaqti (soniya) boshlandi

    SAMPLE_RATE = 16000
    BLOCK_MS = 30

    def __init__(self, parent=None):
        super().__init__(parent)
        self._stop = False
        self._paused = False
        from tools import voiceprint_ops
        self.ops = voiceprint_ops
        self.ledger = voiceprint_ops.AttemptLedger(
            max_fails=3, cooldown_seconds=60.0, max_attempts=40)

    def stop(self):
        self._stop = True

    def set_paused(self, paused: bool):
        """Foydalanuvchi 'Ovozni o'chirish' tugmasi bilan boshqaradi."""
        self._paused = bool(paused)

    @property
    def paused(self) -> bool:
        return self._paused

    def run(self):
        import queue as _queue
        try:
            import sounddevice as sd
        except Exception as exc:  # noqa: BLE001
            self.unavailable.emit(f"mikrofon kutubxonasi yo'q: {exc}")
            return
        if not self.ops.available():
            self.unavailable.emit("resemblyzer o'rnatilmagan")
            return
        templates = self.ops.load_templates()
        if templates is None:
            self.unavailable.emit("ovoz namunasini ro'yxatga olish kerak")
            return

        blocks: _queue.Queue = _queue.Queue(maxsize=64)

        def callback(indata, _frames, _t_info, status):
            # status — signaldagi vaqtinchalik xatolar (overrun/underflow):
            # ular o'ldirmaydi, keyingi to'g'ri bloklar bilan davom etamiz.
            try:
                blocks.put_nowait(indata[:, 0].copy())
            except Exception:  # noqa: BLE001 - navbat to'lgan (kechiktirilgan)
                pass

        seg = self.ops.VadSegmenter(rate=self.SAMPLE_RATE,
                                   block_ms=self.BLOCK_MS,
                                   start_rms=self.ops.start_rms(),
                                   stop_rms=self.ops.stop_rms())
        try:
            with sd.InputStream(samplerate=self.SAMPLE_RATE, channels=1,
                                dtype="float32", blocksize=int(self.SAMPLE_RATE
                                                              * self.BLOCK_MS / 1000),
                                callback=callback):
                while not self._stop:
                    if self._paused:
                        seg.reset()
                        time.sleep(0.2)
                        continue
                    try:
                        block = blocks.get(timeout=0.2)
                    except _queue.Empty:
                        continue          # mikrofondan yangi blok yo'q - xato emas
                    if not self.ledger.allow():
                        if self.ledger.exhausted:
                            self.unavailable.emit("urinishlar chegarasiga yetildi")
                            return
                        left = self.ledger.seconds_left()
                        self.cooldown.emit(left)
                        seg.reset()
                        time.sleep(min(1.0, max(0.05, left)))
                        continue
                    piece = seg.push(block)
                    if piece is None:
                        continue
                    self.ledger.register_attempt()
                    ok, stat, detail = self.ops.verify_pcm(piece, self.SAMPLE_RATE)
                    if ok:
                        self.result.emit(True, stat, detail)
                        return
                    if stat == "qisqa":
                        continue          # texnik rad - xato hisoblanmaydi
                    if stat in ("model yo'q", "ro'yxat yo'q"):
                        self.unavailable.emit(detail)
                        return
                    if self.ledger.register_fail():
                        self.cooldown.emit(self.ledger.seconds_left())
                    self.result.emit(False, stat, detail)
        except Exception as exc:  # noqa: BLE001 - mikrofon band/yo'q
            self.unavailable.emit(str(exc))



class LockScreen(QWidget):
    """
    To'liq ekranli qulf — kompyuter yonganida ish stolini to'sib turadi.
    Parol to'g'ri kiritilmaguncha hech qayerga o'tib bo'lmaydi.
    Alt+F4, Win, Esc — hammasi bloklangan.
    """

    _LOCK_CSS = """
    QWidget#lockRoot {
        background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
            stop:0 #04000d, stop:0.5 #0b0120, stop:1 #000408);
    }
    QLabel#title {
        color: #19f2ff;
        font-family: 'Consolas','Courier New',monospace;
        font-size: 32px;
        letter-spacing: 6px;
    }
    QLabel#sub {
        color: #ff4fa3;
        font-family: 'Consolas','Courier New',monospace;
        font-size: 13px;
        letter-spacing: 2px;
    }
    QLabel#status {
        color: #f5ee3b;
        font-family: 'Consolas','Courier New',monospace;
        font-size: 13px;
    }
    QLabel#hint {
        color: rgba(25,242,255,140);
        font-family: 'Consolas','Courier New',monospace;
        font-size: 11px;
    }
    QLineEdit {
        background: #0b0614;
        color: #19f2ff;
        border: 1px solid #ff2a8a;
        border-radius: 4px;
        padding: 10px 14px;
        font-family: 'Consolas','Courier New',monospace;
        font-size: 16px;
        letter-spacing: 3px;
    }
    QLineEdit:focus { border: 2px solid #19f2ff; }
    QPushButton {
        background: #120a20;
        color: #19f2ff;
        border: 1px solid #19f2ff;
        padding: 8px 22px;
        font-family: 'Consolas','Courier New',monospace;
        font-size: 13px;
    }
    QPushButton:hover { background: #ff2a8a; color: #000; border-color: #ff2a8a; }
    QPushButton:disabled { color: #333; border-color: #333; }
    """

    MAX_SNAPS = 5   # bitta qulf seansida ko'pi bilan 5 rasm (spam oldini olish)

    unlocked = False

    def __init__(self):
        super().__init__()
        self.setObjectName("lockRoot")
        self.setStyleSheet(self._LOCK_CSS)

        # To'liq ekran, doim tepada, frameless
        self.setWindowFlags(
            Qt.FramelessWindowHint |
            Qt.WindowStaysOnTopHint |
            Qt.Tool
        )
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self._result = False
        self._snap_worker = None
        self._snaps = 0
        self._voice = None          # VoiceUnlockWorker (kuchli reference!)
        self._voice_ops = None      # tools.voiceprint_ops yoki None

        self._build_ui()
        self.showFullScreen()
        self.activateWindow()
        self.raise_()

        # Klaviatura fokusi shu oynada qolsin
        self.setFocusPolicy(Qt.StrongFocus)
        self.pass_edit.setFocus()

        # Parol kiritishni ko'rsatish (yuzni tanish olib tashlandi)
        self._show_status("Parolni kiriting.")
        self.pass_row.show()

        # Doimiy quloq: mikrofon bor va ovoz namunasi ro'yxatdan o'tgan bo'lsa,
        # qulf ega ovozini tinglab ochilishi mumkin.
        self._start_voice()

        # Video fon'ni ko'rsatilgandan keyin boshlaymiz (o'lcham tayyor bo'lsin).
        if self._video is not None:
            QTimer.singleShot(0, self._setup_player)

    def _build_ui(self):
        """UI elementlarini quramiz."""
        import datetime as _dt

        # ---- Video fon qatlami (eng pastda) + yarim shaffof to'siq ----
        # Bular markaziy kontentdan OLDIN yaratiladi, shunda ular ostida qoladi.
        # E'ZOR: QVideoWidget native oyna bo'lib, UI ustiga chiqib qoladi
        # (Windows). Shuning uchun video kadrlarini oddiy QLabel ichiga
        # raster sifatida chizamiz - qatlamlar to'g'ri ishlaydi.
        self._video = None
        self._dim = None
        self._player = None
        self._audio = None
        self._sink = None
        self._last_frame_ts = 0.0
        video_path = _find_lock_video()
        self._video_path = video_path
        if video_path:
            self._video = QLabel(self)
            self._video.setStyleSheet("background:#000;")
            self._video.setScaledContents(True)
            # Matn o'qilishi uchun videoning ustiga to'q sariq-qora xira qatlam.
            self._dim = QWidget(self)
            self._dim.setAttribute(Qt.WA_StyledBackground, True)
            self._dim.setStyleSheet("background: rgba(4,0,13,150);")

        # Markaziy quti
        center = QWidget()
        self._center = center
        center.setFixedWidth(480)
        cv = QVBoxLayout(center)
        cv.setSpacing(18)
        cv.setContentsMargins(40, 40, 40, 40)

        # Sarlavha
        title = QLabel("YUNA")
        title.setObjectName("title")
        title.setAlignment(Qt.AlignCenter)
        cv.addWidget(title)

        sub = QLabel("// NIGHT CITY SECURITY //")
        sub.setObjectName("sub")
        sub.setAlignment(Qt.AlignCenter)
        cv.addWidget(sub)

        cv.addSpacing(10)

        # Soat (real-time)
        self.clock_lbl = QLabel()
        self.clock_lbl.setObjectName("title")
        self.clock_lbl.setStyleSheet(
            "font-size:48px;letter-spacing:4px;color:#19f2ff;")
        self.clock_lbl.setAlignment(Qt.AlignCenter)
        cv.addWidget(self.clock_lbl)

        self.date_lbl = QLabel()
        self.date_lbl.setObjectName("hint")
        self.date_lbl.setAlignment(Qt.AlignCenter)
        cv.addWidget(self.date_lbl)

        self._tick_clock()
        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._tick_clock)
        self._clock_timer.start(1000)

        cv.addSpacing(16)

        # Holat matni
        self.status_lbl = QLabel("Tekshirilmoqda...")
        self.status_lbl.setObjectName("status")
        self.status_lbl.setAlignment(Qt.AlignCenter)
        self.status_lbl.setWordWrap(True)
        cv.addWidget(self.status_lbl)

        # Parol qatori
        self.pass_row = QWidget()
        pr = QVBoxLayout(self.pass_row)
        pr.setContentsMargins(0, 0, 0, 0)
        pr.setSpacing(10)
        self.pass_edit = QLineEdit()
        self.pass_edit.setEchoMode(QLineEdit.Password)
        self.pass_edit.setPlaceholderText("● ● ● ● ● ● ●")
        self.pass_edit.setAlignment(Qt.AlignCenter)
        self.pass_edit.returnPressed.connect(self._try_pass)
        pr.addWidget(self.pass_edit)

        btn_row = QHBoxLayout()
        enter_btn = QPushButton("KIRISH")
        enter_btn.clicked.connect(self._try_pass)
        btn_row.addWidget(enter_btn)
        self.voice_btn = QPushButton("🎙 OVOZNI O'CHIRISH")
        self.voice_btn.clicked.connect(self._toggle_voice)
        self.voice_btn.hide()
        btn_row.addWidget(self.voice_btn)
        pr.addLayout(btn_row)

        hint = QLabel("Yuna sizni kutmoqda...")
        hint.setObjectName("hint")
        hint.setAlignment(Qt.AlignCenter)
        pr.addWidget(hint)

        self.voice_lbl = QLabel("")
        self.voice_lbl.setObjectName("hint")
        self.voice_lbl.setAlignment(Qt.AlignCenter)
        self.voice_lbl.setWordWrap(True)
        self.voice_lbl.hide()
        pr.addWidget(self.voice_lbl)

        self.pass_row.hide()
        cv.addWidget(self.pass_row)

        # Xavfsizlik yozuvi
        bottom = QLabel("UNAUTHORIZED ACCESS PROHIBITED  //  YUNA SECURITY v2.0")
        bottom.setObjectName("hint")
        bottom.setAlignment(Qt.AlignCenter)
        cv.addWidget(bottom)

        # Asosiy layout — markazlash
        main = QVBoxLayout(self)
        main.setContentsMargins(0, 0, 0, 0)
        main.addStretch(1)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(center)
        h.addStretch(1)
        main.addLayout(h)
        main.addStretch(1)

    def _tick_clock(self):
        import datetime as _dt
        now = _dt.datetime.now()
        self.clock_lbl.setText(now.strftime("%H:%M:%S"))
        self.date_lbl.setText(now.strftime("%A, %d %B %Y"))

    def _show_status(self, msg):
        self.status_lbl.setText(msg)

    # ---- Video fon ----
    def _setup_player(self):
        """Fon videosini siklli (loop) va o'chiq (muted) holatda ishga tushiradi.
        Kadrlar QVideoSink orqali olinib, oddiy QLabel'ga chiziladi."""
        if self._video is None or not self._video_path:
            return
        try:
            self._audio = QAudioOutput(self)
            self._audio.setMuted(True)          # qulf ekrani jim bo'ladi
            self._sink = QVideoSink(self)
            self._sink.videoFrameChanged.connect(self._on_frame)
            self._player = QMediaPlayer(self)
            self._player.setAudioOutput(self._audio)
            self._player.setVideoSink(self._sink)
            self._player.mediaStatusChanged.connect(self._on_media_status)
            self._player.setSource(QUrl.fromLocalFile(self._video_path))
            self._player.play()
            # Qatlamlarni to'g'ri joylashtiramiz.
            self._resize_layers()
            self._center.raise_()
        except Exception:
            # Video ishlamasa - gradient fon baribir ko'rinadi.
            self._player = None

    def _on_frame(self, frame):
        """Har bir video kadri kelganda uni QLabel'ga pixmap sifatida qo'yamiz.
        Yuqori tezkorlikli (1080p60) videolar GUI thre'ni cho'ktirmasligi uchun
        ~25 kadr/sekundga cheklaymiz va kadrni oldin ekran o'lchamiga kichraytiramiz."""
        if self._video is None:
            return
        now = time.monotonic()
        if now - self._last_frame_ts < 0.04:   # ~25 fps
            return
        self._last_frame_ts = now
        try:
            image = frame.toImage()
            if image.isNull():
                return
            sz = self._video.size()
            if sz.width() > 0 and sz.height() > 0 and (
                    image.width() != sz.width() or image.height() != sz.height()):
                image = image.scaled(sz, Qt.IgnoreAspectRatio,
                                     Qt.FastTransformation)
            self._video.setPixmap(QPixmap.fromImage(image))
        except Exception:
            pass

    def _on_media_status(self, status):
        """Video oxiriga yetganda boshidan qayta boshlaymiz (cheksiz loop)."""
        if status == QMediaPlayer.EndOfMedia and self._player is not None:
            self._player.setPosition(0)
            self._player.play()

    def _resize_layers(self):
        r = self.rect()
        for w in (self._video, self._dim):
            if w is not None:
                w.setGeometry(r)
        if self._dim is not None:
            self._dim.raise_()
        if self._center is not None:
            self._center.raise_()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if getattr(self, "_video", None) is not None:
            self._resize_layers()

    def _release_player(self):
        """Qulf ochilganda video resurslarini bo'shatamiz."""
        if self._player is not None:
            try:
                self._player.stop()
                self._player.setSource(QUrl())
            except Exception:
                pass
            self._player = None

    # ---- Klaviatura bloklash ----
    def keyPressEvent(self, e):
        key = e.key()
        # Faqat parol kiritish uchun ruxsat
        BLOCKED = {
            Qt.Key_Escape, Qt.Key_Super_L, Qt.Key_Super_R,
            Qt.Key_Meta, Qt.Key_F4,
        }
        if key in BLOCKED:
            return  # bloklash
        super().keyPressEvent(e)

    def closeEvent(self, e):
        if not self.unlocked:
            e.ignore()  # unlock bo'lmasa yopilmaydi

    # ---- Parol tekshiruvi ----
    def _try_pass(self):
        expected = get_env_value("COMPANION_PASSCODE")
        code = self.pass_edit.text().strip()
        if not expected:
            # Parol o'rnatilmagan — istalgan matn bilan kirish
            self._unlock("Parol o'rnatilmagan — kirish ruxsat etildi.")
            return
        if code == expected:
            self._unlock("Parol to'g'ri. Xush kelibsiz, Doston! ✔")
        else:
            self._show_status("❌ Parol noto'g'ri. Qayta urinib ko'ring.")
            self.pass_edit.clear()
            self.pass_edit.setFocus()
            self._snap_intruder()

    # ---- Qallobni rasmga olish (jimlik bilan, UI ga ta'sir qilmaydi) ----
    def _snap_intruder(self):
        if self._snap_worker is not None or self._snaps >= self.MAX_SNAPS:
            return
        self._snaps += 1
        self._snap_worker = SnapWorker(self)
        self._snap_worker.done.connect(self._on_snap)
        self._snap_worker.start()

    def _on_snap(self, ok, info):
        # Intruderga hech narsa ko'rsatmaymiz - rasm fayli manzili log ga qo'shiladi.
        self._snap_worker = None
        if ok:
            try:
                log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                        "intruders.log")
                with open(log_path, "a", encoding="utf-8") as fh:
                    fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {info}\n")
            except OSError:
                pass

    # ---- Ovoz bilan ochish (doimiy quloq) ----
    def _start_voice(self):
        """Imkon bo'lsa tinglashni boshlaydi: model + mikrofon + ro'yxat.
        Birortasi yo'q bo'lsa parol rejimi o'zgarishsiz qoladi."""
        try:
            from tools import voiceprint_ops
        except Exception:
            return
        self._voice_ops = voiceprint_ops
        if not (voiceprint_ops.enabled() and voiceprint_ops.available()
                and voiceprint_ops.has_enrollment()):
            return
        self._voice = VoiceUnlockWorker(self)
        self._voice.result.connect(self._on_voice_result)
        self._voice.unavailable.connect(self._on_voice_unavailable)
        self._voice.cooldown.connect(self._on_voice_cooldown)
        self._voice.start()
        self.voice_lbl.setText(
            "🎙 Ovoz bilan ochish faol — odatiy bir gap ayting.")
        self.voice_lbl.show()
        self.voice_btn.setText("🎙 OVOZNI O'CHIRISH")
        self.voice_btn.show()

    def _toggle_voice(self):
        if self._voice is None:
            return
        paused = not self._voice.paused
        self._voice.set_paused(paused)
        self.voice_btn.setText("🔇 OVOZNI YOQISH" if paused
                               else "🎙 OVOZNI O'CHIRISH")
        self.voice_lbl.setText(
            "🔇 Ovoz bilan ochish vaqtincha o'chirilgan — parolni kiriting."
            if paused else "🎙 Ovoz bilan ochish faol — odatiy bir gap ayting.")

    def _on_voice_result(self, ok, stat, detail):
        if ok:
            self._stop_voice()
            self._unlock(f"🎙 Ovoz tanindi ({stat}). Xush kelibsiz, Doston! ✔")
            return
        # Ovoz mos kelmadi: FAQAT xabar qilamiz - rasmga OLIHMAYMIZ.
        # Kamera faqat parol xato kiritilganda ishlaydi (_try_pass).
        self._show_status("❌ Ovoz tanilmadi. " + detail)

    def _on_voice_unavailable(self, msg):
        self._stop_voice()          # thread tugagan bo'lsa ham resurs bo'shashin
        self._clear_voice_ui()
        self._show_status("Parolni kiriting. (ovozli ochish ishlamadi)")
        try:
            log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "intruders.log")
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  voice-off: {msg}\n")
        except OSError:
            pass

    def _on_voice_cooldown(self, seconds):
        if seconds > 0:
            self._show_status(
                f"⏳ Juda ko'p urinish — {int(round(seconds))} soniya kutamiz.")

    def _clear_voice_ui(self):
        self.voice_btn.hide()
        self.voice_lbl.hide()

    def _stop_voice(self):
        """Tinglashni to'xtatadi (mikrofonni bo'shatadi)."""
        worker, self._voice = self._voice, None
        if worker is None:
            return
        try:
            worker.stop()
            worker.wait(2000)
        except Exception:
            pass

    # ---- Qulfni ochish ----
    def _unlock(self, msg):
        self.unlocked = True
        self._result = True
        self._clock_timer.stop()
        self._stop_voice()
        self._show_status(msg)
        QTimer.singleShot(600, self._finish)

    def _finish(self):
        self._stop_voice()
        self._release_player()
        self.hide()
        # _on_done callback o'rnatilgan bo'lsa uni chaqiramiz (qayta qulflash)
        # o'rnatilmagan bo'lsa — birinchi ishga tushish, app.exec() dan chiqamiz
        cb = getattr(self, '_on_done', None)
        if cb is not None:
            cb(self.unlocked)
        else:
            QApplication.instance().quit()

    def wait_for_unlock(self) -> bool:
        """Qulf ochilguncha event loop da kutadi."""
        return self._result


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Inaktivlik kuzatuvchisi — Windows GetLastInputInfo orqali TIZIM darajasida
# 10 daqiqa hech narsa qilinmasa ekranni qayta qulflaydi
# ---------------------------------------------------------------------------
class IdleWatcher(QObject):
    """
    Windows GetLastInputInfo API orqali BUTUN TIZIM bo'yicha
    inaktivlikni kuzatadi. So'rovsiz, to'g'ridan qulflaydi.
    """
    IDLE_MINUTES = 10
    CHECK_INTERVAL_MS = 15_000   # har 15 soniyada tekshiramiz

    def __init__(self, companion_win, app):
        super().__init__(app)
        self._w = companion_win
        self._locked = False
        self._lock = None          # faol LockScreen reference (GC'dan himoya)

        import ctypes
        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        self._LASTINPUTINFO = LASTINPUTINFO
        self._ctypes = ctypes

        self._check_timer = QTimer(self)
        self._check_timer.setInterval(self.CHECK_INTERVAL_MS)
        self._check_timer.timeout.connect(self._check_idle)
        self._check_timer.start()

    def _idle_seconds(self) -> float:
        lii = self._LASTINPUTINFO()
        lii.cbSize = self._ctypes.sizeof(lii)
        self._ctypes.windll.user32.GetLastInputInfo(self._ctypes.byref(lii))
        now_ms = self._ctypes.windll.kernel32.GetTickCount()
        return (now_ms - lii.dwTime) / 1000.0

    def _check_idle(self):
        if self._locked:
            return
        if self._idle_seconds() >= self.IDLE_MINUTES * 60:
            self._trigger_lock()

    def _trigger_lock(self):
        if self._locked:
            return
        self._locked = True
        self._check_timer.stop()
        # Companion ni yashiramiz
        if self._w and self._w.isVisible():
            self._w.hide()
        # To'g'ridan LockScreen ko'rsatamiz — so'rovsiz
        self._show_lock()

    def _show_lock(self):
        lock = LockScreen()
        lock._on_done = self._on_lock_closed
        self._lock = lock          # reference saqlaymiz (GC'dan himoya)

    def _on_lock_closed(self, unlocked: bool):
        self._locked = False
        self._lock = None          # qulf yopildi — reference bo'shatamiz
        if unlocked:
            if self._w:
                self._w.show()
            self._check_timer.start()
        else:
            # Hech qachon yopilib qolmaymiz — qulfni qayta ko'rsatamiz
            self._show_lock()

    def stop(self):
        self._check_timer.stop()


def run_lock_mode() -> int:
    """Alohida screenlock jarayoni:  python companion.py --lock
    Kameradan egani tekshiradi:
      - ega tanilsa yoki kamera ishonchsiz -> JIM chiqib ketadi (ko'rinmaydi)
      - boshqa odam / hech kim yo'q -> 25 sek tasdiqdan so'ng to'liq
        ekranli qulfni ko'rsatadi (parol; xato parolda rasmga oladi)."""
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    if _lock_alive():
        return 0                          # bitta qulf allaqachon ochiq
    v = _face_verdict()
    if v in ("owner", "skip", "need_enroll"):
        return 0                          # ega joyida yoki tekshirib bo'lmadi
    time.sleep(25)                        # xato qulflamaslik uchun tasdiqlash
    if _face_verdict() in ("owner", "skip", "need_enroll"):
        return 0
    try:
        with open(LOCK_MARKER, "w", encoding="ascii") as f:
            f.write(str(os.getpid()))
    except OSError:
        pass
    lock = LockScreen()                         # o'zi showFullScreen() qiladi
    app.exec()
    del lock
    try:
        os.remove(LOCK_MARKER)
    except OSError:
        pass
    return 0


def run_voice_enroll_mode(append: bool = False) -> int:
    """python companion.py --enroll-voice [--append]
    Qulfni ovoz bilan ochish uchun eganing ovozini yozib oladi (3 namuna).
    --append bilan mavjud ro'yxatga 2 ta qo'shimcha namuna qo'shiladi.
    Yozib bo'lingach bo'saga .env ga yoziladi va qulf ekrani endi
    mikrofonni tinglaydi."""
    app = QApplication(sys.argv)          # noqa: F841 (Qt dialog uchun zarur)
    dlg = VoiceEnrollDialog(append=append)
    dlg.exec()
    return 0


def run_face_enroll_mode() -> int:
    """python companion.py --enroll-face
    Kameradan eganing yuzini 3 marta namuna qilib saqlaydi
    (memory/face_login/owner_emb.npy). Qulf 'need_enroll' holatidan
    chiqishi uchun bir martalik amal."""
    try:
        from tools import face_ops
    except ImportError as exc:  # noqa: BLE001
        print(f"[XATO] face_ops yuklanmadi: {exc}")
        return 1
    if not face_ops.available():
        print("[XATO] insightface o'rnatilmagan - yuz qulfi ishlamaydi.")
        return 1
    print("Kameraga qarab turing... (3 namuna yig'iladi)")
    path = face_ops.enroll_owner()
    if not path:
        print("[XATO] Yuz namuna yig'ib bo'lmadi. Yorug'likni yaxshilab qayta urining.")
        return 1
    print(f"✅ Yuz ro'yxatga olindi: {path}")
    return 0


def _install_crash_guard():
    """Kutilmagan xatolar crash.log'ga yoziladi, app esa ishlayveradi —
    kompanion hech qachon qulab tushib qolmasligi uchun."""
    log_path = os.path.join(BASE, "crash.log")

    def _hook(exc_type, exc, tb):
        try:
            import traceback
            with open(log_path, "a", encoding="utf-8") as f:
                f.write("\n=== %s ===\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
                f.write("".join(traceback.format_exception(exc_type, exc, tb)))
        except OSError:
            pass
    sys.excepthook = _hook


def _relaunch_self():
    """O'zining yangi (detached) nusxasini ishga tushiradi — watchdog."""
    try:
        kw = {}
        if os.name == "nt":
            # DETACHED | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
            kw["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000
        subprocess.Popen([sys.executable, os.path.abspath(__file__)], **kw)
    except OSError:
        pass


def main():
    _set_windows_app_id()
    app = QApplication(sys.argv)
    app.setWindowIcon(build_app_icon())
    app.setQuitOnLastWindowClosed(False)

    # --- TO'LIQ EKRANLI QULF (birinchi ishga tushish) ---
    # Qulf ochilmasa ham HECH QACHON chiqib ketmaymiz — qayta ko'rsatamiz.
    while True:
        lock = LockScreen()
        app.exec()
        if lock.unlocked:
            break

    # Qulf ochildi — companion ko'taramiz
    w = Companion(load_cfg())
    w.show()
    w.tray = make_tray(w)

    # Inaktivlik kuzatuvchisini yoqamiz
    _idle = IdleWatcher(w, app)  # noqa: F841

    app.exec()


if __name__ == "__main__":
    if "--lock" in sys.argv:
        sys.exit(run_lock_mode())         # alohida screenlock rejimi (qo'lda)
    if "--enroll-voice" in sys.argv:
        # ovoz qulfiga yozilish (bir martalik); --append -> qo'shimcha namuna
        sys.exit(run_voice_enroll_mode(append="--append" in sys.argv))
    if "--enroll-face" in sys.argv:
        sys.exit(run_face_enroll_mode())   # yuz qulfiga ega namunasi
    _install_crash_guard()
    try:
        main()
    except BaseException:  # noqa: BLE001 - chiqish yo'q, qayta ko'tarilamiz
        pass
    if not USER_EXIT:                     # 'Chiqish' tanlansa qayta ko'tarilmaydi
        _relaunch_self()                  # aks holda yopilib qo'ymaymiz — yangi nusxa
    os._exit(0)
