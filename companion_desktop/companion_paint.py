"""Kamponionning protsedural chizish (render) yordamchilari.

companion.py dan ajratilgan: ranglar, glow, yurak, paint_companion va
boshqa sof chizish funksiyalari (Qt holatiga bog'liq emas).
"""
import math
import random
import sys

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPolygonF)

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


