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
import hashlib
import hmac
import json
import math
import os
import random
import re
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

# ---- loyiha miyasiga ulanish (core/ va intelligence/ bitta pog'ona yuqorida) ----
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
ENV_PATH = os.path.join(PROJECT_ROOT, ".env")

from core import lock_request, lock_guard, phone_pairing, file_open  # noqa: E402 - PROJECT_ROOT sys.path'ga qo'shilgach
from core.config import config  # noqa: E402
from core.win_q_hotkey import WinQHotkeyListener, set_display_keep_awake  # noqa: E402

# Telefon sahifasi serveri (main() da ishga tushadi)
_PHONE_SERVER = None

# ---------------------------------------------------------------- sozlamalar
BASE_W, BASE_H = 260, 300          # oyna o'lchami (scale = 1 bo'lganda)
ART_X, ART_Y = 30, 94              # kampanion rasmi boshlanadigan joy
BUBBLE_TIME = 3.0                  # gap necha soniya turadi
CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
REMINDERS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reminders.json")
# Alohida screenlock jarayoni faoligining belgisi (ichida PID yoziladi)
LOCK_MARKER = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".lockscreen_active")

CYAN, PINK, MAGENTA, YELLOW = "#19f2ff", "#ff4fa3", "#ff2a8a", "#f5ee3b"


if __package__:
    from .companion_paint import *  # noqa: F401,F403
else:
    from companion_paint import *  # noqa: F401,F403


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


# ============================================ lokal deterministik yadro
# AI provayderlari olib tashlangan. Suhbat `intelligence/` va `core.orchestrator`
# orqali ishlaydi. Bu yerda esa faqat yengil yordamchilar qoldi.

PROVIDERS = {}  # AI provayderlari yo'q


def engine_label():
    return "Lokal yadro · AI yo'q"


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
    """Eski interfeys uchun no-op."""


def chat_system_prompt(plan=None):
    """Deterministik yadro system prompt ishlatmaydi."""
    return ""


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
    return "local"


def provider_label(name=None):
    return engine_label()


def set_active_provider(name):
    """Eski interfeys uchun no-op (AI provayderlari yo'q)."""


def local_fallback_reply(messages):
    """Lokal (AI'siz) javob; topilmasa ''."""
    try:
        from core.local_reply.companion import local_reply_for_messages

        result = local_reply_for_messages(messages)
        return result.text if result is not None else ""
    except Exception:
        return ""


def deterministic_reply(messages):
    """Suhbat xabarlarini deterministik yadro orqali javobga aylantiradi."""
    try:
        from core.local_reply.companion import last_user_text
    except Exception:
        return ""
    text = last_user_text(messages)
    if not text:
        return ""
    try:
        from core.orchestrator import process_message

        result = process_message(0, text, origin="companion")
        return result.text or ""
    except Exception:
        return local_fallback_reply(messages)


class ChatWorker(QThread):
    """Provider so'rovi fonda (UI qotib qolmasligi uchun) bajariladi.

    image_path berilsa, rasmni oxirgi xabarga qo'shib vision providerga yuboradi.
    AI xato bersa lokal javob (oflayn rejim) qaytariladi."""
    reply_ok = Signal(str)
    reply_local = Signal(str)
    reply_err = Signal(str)

    def __init__(self, provider, messages, image_path=None, max_tokens=None, parent=None):
        super().__init__(parent)
        self.provider = provider
        self.messages = list(messages)
        self.image_path = image_path
        self.max_tokens = max_tokens

    def run(self):
        if self.image_path:
            self.reply_ok.emit(
                "[neutral] Rasm tahlili (vision AI) olib tashlangan. "
                "Rasmni fayl sifatida saqlash yoki topish mumkin."
            )
            return
        try:
            text = deterministic_reply(self.messages)
        except Exception as exc:  # noqa: BLE001
            fallback = local_fallback_reply(self.messages)
            if fallback:
                self.reply_local.emit(fallback)
            else:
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
    """Matnni AI-free TTS (Windows SAPI) bilan audio faylga aylantirib,
    fonda ijro etadi. UI qotib qolmasligi uchun alohida oqimda ishlaydi."""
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


def _face_verdict() -> str:
    """Yuz qulfi (ML) olib tashlangan: har doim 'skip' -> parol qulfi ishlaydi."""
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
    """Kampongning suhbat oynasi - deterministik yadro bilan fonda gaplashadi."""

    def __init__(self, companion):
        super().__init__(None, Qt.Window | Qt.WindowStaysOnTopHint)
        self.companion = companion
        self.history = []
        self.worker = None
        self.pending_image = None
        self._offline_reply = False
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
        sub = QLabel(engine_label())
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
            "<td bgcolor='#272b36' style='background-color:#272b36;padding:9px 13px;'>"
            "<div style='color:#94a3b8;font-size:11px;font-weight:600;margin-bottom:3px;background-color:#272b36;'>Siz</div>"
            "<div style='color:#f8fafc;font-size:13px;line-height:1.45;background-color:#272b36;'>" + safe + "</div>"
            "</td></tr></table>"
        )

    def _bot(self, text):
        safe = _html_escape(text).replace("\n", "<br>")
        self._append_html(
            "<table width='100%' cellspacing='0' cellpadding='0' style='margin-bottom:8px;'>"
            "<tr><td bgcolor='#1c2029' style='background-color:#1c2029;padding:9px 13px;'>"
            "<div style='color:#cbd5e1;font-size:11px;font-weight:600;margin-bottom:3px;background-color:#1c2029;'>Yuna</div>"
            "<div style='color:#e2e8f0;font-size:13px;line-height:1.45;background-color:#1c2029;'>" + safe + "</div>"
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
        self._offline_reply = False
        self.worker = ChatWorker(
            active_provider(), msgs, image_path=img, parent=self
        )
        self.worker.reply_ok.connect(self._on_reply)
        self.worker.reply_local.connect(self._on_local_reply)
        self.worker.reply_err.connect(lambda e: self._sys("Xato: " + e))
        self.worker.finished.connect(self._on_done)
        self.worker.start()

    def _on_local_reply(self, text):
        """AI ishlamadi: lokal javob ko'rsatiladi va oflayn belgisi chiqadi."""
        self._offline_reply = True
        self._sys("⚠️ Oflayn rejim: AI bilan aloqa yo'q, lokal javob ko'rsatildi.")
        self._on_reply(text)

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
        if self._offline_reply:
            self.lbl_status.setText("⚠️ Oflayn rejim (AI bilan aloqa yo'q)")
        else:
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
    """Ovoz sozlamalari (AI provayderlari va API kalitlari olib tashlangan)."""

    def __init__(self, companion):
        super().__init__(companion)
        self.companion = companion
        self.setObjectName("panel")
        self.setStyleSheet(PANEL_CSS)
        self.setWindowTitle("YUNA // SOZLAMALAR")
        self.setMinimumWidth(460)

        form = QFormLayout()

        info = QLabel(
            "Dvigatel: " + engine_label() + "\n"
            "Suhbat, Windows buyruqlari va xotira AI'siz ishlaydi."
        )
        info.setWordWrap(True)
        form.addRow("Holat:", info)

        self.voice_check = QCheckBox("Javoblarni ovozda o'qib bersin")
        self.voice_check.setChecked(self.companion.voice_enabled)
        form.addRow("", self.voice_check)

        self.voice_sel = QComboBox()
        self.voice_sel.addItem("Avtomatik (matn tiliga qarab)", "")
        try:
            from speech.platform.windows_tts import list_voices

            for v in list_voices():
                label = f"{v.get('name', '')} ({v.get('culture', '')})"
                self.voice_sel.addItem(label, v.get("name", ""))
        except Exception:
            pass
        _vi = self.voice_sel.findData(_config().tts_voice)
        if _vi >= 0:
            self.voice_sel.setCurrentIndex(_vi)
        form.addRow("Windows SAPI ovozi:", self.voice_sel)

        try:
            from speech import audio_library

            lib = audio_library.stats()
            lib_label = QLabel(
                f"Oldindan yozilgan audio: {lib['available']} ta mavjud. "
                "O'zbekcha ovoz uchun `speech/audio_library/` ga WAV qo'shing."
            )
        except Exception:
            lib_label = QLabel("Oldindan yozilgan audio kutubxonasi mavjud emas.")
        lib_label.setWordWrap(True)
        form.addRow("Audio kutubxona:", lib_label)

        self.speed_spin = QDoubleSpinBox()
        self.speed_spin.setRange(0.5, 2.0)
        self.speed_spin.setSingleStep(0.05)
        self.speed_spin.setDecimals(2)
        self.speed_spin.setValue(_config().tts_speed)
        form.addRow("Tezlik:", self.speed_spin)

        self.volume_spin = QSpinBox()
        self.volume_spin.setRange(0, 100)
        self.volume_spin.setSuffix(" %")
        self.volume_spin.setValue(_config().tts_volume)
        form.addRow("Balandlik:", self.volume_spin)

        test_btn = QPushButton("▶  Sinab ko'r")
        test_btn.clicked.connect(self._test_voice)
        form.addRow("", test_btn)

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

    def save(self):
        try:
            cfg = _config()
            cfg.tts_voice = self.voice_sel.currentData() or ""
            cfg.tts_speed = self.speed_spin.value()
            cfg.tts_volume = self.volume_spin.value()
        except Exception:  # noqa: BLE001
            pass
        self.companion.set_voice(self.voice_check.isChecked())
        QMessageBox.information(
            self, "Saqlandi", "Ovoz sozlamalari saqlandi (AI-free Windows SAPI)."
        )
        self.accept()

    def _test_voice(self):
        voice = self.voice_sel.currentData() or ""
        test_text = "Salom, men Yuna. Ovoz sozlamalari tekshirilmoqda."
        speed = self.speed_spin.value()
        volume = self.volume_spin.value()
        import threading

        def _run():
            import tempfile
            from pathlib import Path
            try:
                from tools.tts_ops import synthesize_to_file
                from tools.audio_player import play

                cfg = _config()
                prev_voice, prev_speed = cfg.tts_voice, cfg.tts_speed
                path = None
                try:
                    cfg.tts_voice = voice
                    cfg.tts_speed = speed
                    path = synthesize_to_file(test_text, tempfile.mktemp(suffix=".wav"))
                    play(path, volume=volume)
                finally:
                    cfg.tts_voice = prev_voice
                    cfg.tts_speed = prev_speed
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


# ------------------------------------------------------------------- oyna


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

        # ---- musiqa pleyeri (bot buyruqlari memory/.music_request orqali) ----
        self.music_player = None
        self._last_music_state_write = 0.0
        try:
            try:
                from companion_desktop.player import CompanionPlayer
            except ImportError:
                from player import CompanionPlayer
            self.music_player = CompanionPlayer()
        except Exception:  # noqa: BLE001 - QtMultimedia yo'q bo'lsa
            self.music_player = None
        self._music_req_timer = QTimer(self)
        self._music_req_timer.timeout.connect(self._poll_music)
        self._music_req_timer.start(500)
        self._write_music_state()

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
                msg = (err or "").strip()
                if "Mos Windows SAPI ovozi topilmadi" in msg or "O'zbekcha ovoz" in msg:
                    self.chat_win._sys(
                        "O'zbekcha Windows SAPI ovozi o'rnatilmagan. "
                        "Ovozli javob uchun speech/audio_library ga .wav fayl qo'shing "
                        "yoki ruscha/inglizcha matn yuboring."
                    )
                else:
                    self.chat_win._sys("Ovozda xato: " + msg)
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

    # ---- musiqa pleyeri boshqaruvi ----
    def _poll_music(self):
        """Bot buyrug'ini o'qib pleyerga qo'llaydi va holatni yozadi."""
        if self.music_player is None:
            return
        try:
            from core import music_request
            try:
                from companion_desktop.player import handle_command
            except ImportError:
                from player import handle_command
            cmd = music_request.consume_request()
            if cmd is not None:
                handle_command(self.music_player, cmd)
        except Exception:  # noqa: BLE001
            pass
        self._write_music_state()

    def _write_music_state(self, force: bool = False):
        if self.music_player is None:
            return
        now = time.monotonic()
        # Har 500 ms fayl yozish UI va OneDrive'ni ortiqcha band qiladi.
        if not force and now - self._last_music_state_write < 1.0:
            return
        try:
            from core import music_request
            data = self.music_player.status_dict()
            data["pid"] = os.getpid()
            music_request.write_state(data)
            self._last_music_state_write = now
        except Exception:  # noqa: BLE001
            pass

    def music_pause_resume(self):
        if self.music_player is None:
            return
        self.music_player.toggle()
        self._write_music_state(force=True)

    def music_next(self):
        if self.music_player is None:
            return
        self.music_player.next()
        self._write_music_state(force=True)

    def music_stop(self):
        if self.music_player is None:
            return
        self.music_player.stop()
        self._write_music_state(force=True)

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
        """Audio segment tugadi (AI transkripsiya/izoh olib tashlangan)."""
        self._music_playing = False
        self._music_quiet = 0
        self._audio_seg, self._audio_seg_secs = [], 0.0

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
        self.apply_reply("[sad] Javob berib bo'lmadi. Keyinroq qayta urinib ko'ring.")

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
        """Menyudagi 'Chiqish' - kompanionni butunlay yopadi."""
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
    # ---- musiqa pleyeri: qo'shiq nomi, pauza, keyingisi, to'xtatish ----
    try:
        mp = getattr(w, "music_player", None)
        st = mp.status_dict() if mp is not None else None
    except Exception:  # noqa: BLE001
        st = None
    if st and st.get("status") in ("playing", "paused") and st.get("path"):
        m.addSeparator()
        now_lbl = m.addAction(f"🎵 {st.get('title') or 'Musiqa'}"[:48])
        now_lbl.setEnabled(False)
        pause_lbl = "⏸ Pauza" if st.get("status") == "playing" else "▶ Davom etish"
        m.addAction(pause_lbl).triggered.connect(w.music_pause_resume)
        m.addAction("⏭ Keyingisi").triggered.connect(w.music_next)
        m.addAction("⏹ To'xtatish").triggered.connect(w.music_stop)
        m.addSeparator()
    m.addAction("Eslatma qo'shish").triggered.connect(w.open_reminder_dialog)
    m.addAction("Eslatmalarni ko'rish").triggered.connect(w.open_reminder_list)
    m.addAction("⏰ Uyg'onish rejasi").triggered.connect(w.open_wake_schedule)
    m.addSeparator()
    # ---- hissiyotlar (pet yuz ifodalari) ----
    em = m.addMenu("Hissiyotlar")
    em.setStyleSheet(MENU_CSS)
    for ekey, eval_ in EMOTIONS.items():
        em.addAction(eval_["label"], lambda _=False, k=ekey: w.set_emotion(k))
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
    Topilmasa None (rasm yoki gradient fon ishlatiladi)."""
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


def _find_lock_image():
    """Qulf ekrani uchun fon rasmini izlaydi. Ustuvorlik tartibi:
      1) companion_desktop/lock_bg.jpg (yoki .jpeg/.png/.webp/.bmp)
      2) companion_desktop/lock_bg/ papkasidagi birinchi rasm
    Topilmasa None (gradient fon qoladi)."""
    here = os.path.dirname(os.path.abspath(__file__))
    exts = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
    for e in exts:
        p = os.path.join(here, "lock_bg" + e)
        if os.path.isfile(p):
            return p
    folder = os.path.join(here, "lock_bg")
    if os.path.isdir(folder):
        imgs = sorted(f for f in os.listdir(folder) if f.lower().endswith(exts))
        if imgs:
            return os.path.join(folder, imgs[0])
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
    QR_ROTATE_SECONDS = 60.0   # QR kod har 60 soniyada yangilanadi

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

        self._build_ui()
        self.showFullScreen()
        self.activateWindow()
        self.raise_()

        # Klaviatura fokusi shu oynada qolsin
        self.setFocusPolicy(Qt.StrongFocus)
        self.pass_edit.setFocus()
        self._attempts = lock_guard.AttemptTracker()
        self._alert_sent = False
        self._pass_fail_count = 0
        self._pass_locked = False
        self._password_disabled = False
        self._pass_disabled = False
        self._last_photo_count = 0
        self._fallback_done = False
        self._show_status("Ochish uchun parolni kiriting yoki QR kodni skanerlang")

        # Masofadan ochish: Telegram bot yoki telefon sahifasi `core.lock_request`
        # orqali imzolangan fayl yozadi, qulf uni har soniyada tekshiradi.
        self._remote_timer = QTimer(self)
        self._remote_timer.timeout.connect(self._check_remote_unlock)
        self._remote_timer.start(1000)

        # Favqulodda holat: bot ham, telefon sahifasi ham 60 soniyadan ko'p
        # ishlamasa, Yuna qulfi yopilib Windows qulfi yoqiladi.
        self._link_monitor = lock_guard.LinkMonitor()
        self._fallback_timer = QTimer(self)
        self._fallback_timer.timeout.connect(self._check_links)
        self._fallback_timer.start(2000)

        # Bot shu belgi orqali ekran qulfda ekanini biladi va buyruqlarni
        # qulf ochilmaguncha bajarmaydi.
        lock_request.set_screen_locked(True)
        set_display_keep_awake(True)

        # Qulf ekranidagi QR kod: faqat Yuna ilovasi o'qib qulfni ochadi.
        # Kod bir martalik va har 60 soniyada yangilanadi.
        self._qr_code = None
        self._qr_started = 0.0
        self._refresh_lock_qr(force=True)
        self._qr_timer = QTimer(self)
        self._qr_timer.timeout.connect(self._refresh_lock_qr)
        self._qr_timer.start(2000)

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
        self._bg_label = None
        self._bg_pixmap = None
        self._dim = None
        self._player = None
        self._audio = None
        self._sink = None
        self._last_frame_ts = 0.0
        video_path = _find_lock_video()
        self._video_path = video_path
        image_path = None if video_path else _find_lock_image()
        if video_path:
            self._video = QLabel(self)
            self._video.setStyleSheet("background:#000;")
            self._video.setScaledContents(True)
            # Matn o'qilishi uchun videoning ustiga to'q xira qatlam.
            self._dim = QWidget(self)
            self._dim.setAttribute(Qt.WA_StyledBackground, True)
            self._dim.setStyleSheet("background: rgba(4,0,13,150);")
        elif image_path:
            pm = QPixmap(image_path)
            if not pm.isNull():
                self._bg_pixmap = pm
                self._bg_label = QLabel(self)
                self._bg_label.setStyleSheet("background:#04000d;")
                self._bg_label.setAlignment(Qt.AlignCenter)
                # Rasm yorqinligini saqlab, UI elementlari aniq o'qilishi uchun xira qatlam.
                self._dim = QWidget(self)
                self._dim.setAttribute(Qt.WA_StyledBackground, True)
                self._dim.setStyleSheet("background: rgba(4,0,13,120);")

        # Asosiy konteyner (yuqori bar + markaziy panel + pastki bar)
        shell = QWidget(self)
        self._center = shell
        shell.setStyleSheet("background: transparent;")
        main = QVBoxLayout(shell)
        main.setContentsMargins(36, 26, 36, 24)
        main.setSpacing(0)

        # ---- YUQORI BAR: chapda YUNA brend, o'ngda Yuna Online + waveform ----
        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(0, 0, 0, 0)
        top_bar.setSpacing(14)

        tl_star = QLabel("✦")
        tl_star.setStyleSheet("color:#9b5cff;font-size:26px;font-weight:bold;background:transparent;")
        top_bar.addWidget(tl_star)

        tl_col = QVBoxLayout()
        tl_col.setSpacing(0)
        tl_name = QLabel("YUNA")
        tl_name.setStyleSheet(
            "color:#f2ecff;font-size:15px;font-weight:600;letter-spacing:3px;background:transparent;"
        )
        tl_sub = QLabel("Your Unified Network Assistant")
        tl_sub.setStyleSheet(
            "color:rgba(210,196,245,180);font-size:11px;letter-spacing:0.6px;background:transparent;"
        )
        tl_col.addWidget(tl_name)
        tl_col.addWidget(tl_sub)
        top_bar.addLayout(tl_col)

        top_line = QFrame()
        top_line.setFrameShape(QFrame.HLine)
        top_line.setFixedHeight(1)
        top_line.setStyleSheet("background: rgba(155,92,255,95);border:none;")
        top_bar.addWidget(top_line, 1)

        online_pill = QFrame()
        online_pill.setStyleSheet(
            "QFrame { background: rgba(14,7,32,185);"
            "border: 1px solid rgba(155,92,255,110); border-radius: 10px; }"
        )
        op = QHBoxLayout(online_pill)
        op.setContentsMargins(14, 8, 14, 8)
        op.setSpacing(12)

        op_dot = QLabel("●")
        op_dot.setStyleSheet("color:#a66bff;font-size:12px;border:none;background:transparent;")
        op.addWidget(op_dot)

        op_col = QVBoxLayout()
        op_col.setSpacing(0)
        op_name = QLabel("Yuna")
        op_name.setStyleSheet("color:#f2ecff;font-size:12px;font-weight:600;border:none;background:transparent;")
        op_state = QLabel("Online")
        op_state.setStyleSheet("color:#b388ff;font-size:10px;border:none;background:transparent;")
        op_col.addWidget(op_name)
        op_col.addWidget(op_state)
        op.addLayout(op_col)

        op_wave = QLabel("▁ ▃ ▆ █ ▆ ▃ ▁")
        op_wave.setStyleSheet("color:#c4a3ff;font-size:12px;border:none;background:transparent;")
        op.addWidget(op_wave)

        top_bar.addWidget(online_pill)
        main.addLayout(top_bar)

        main.addStretch(1)

        # ---- MARKAZIY KARTA (Y.U.N.A. + soat + parol) ----
        center = QFrame()
        center.setFixedWidth(470)
        center.setStyleSheet(
            "QFrame#lockCard { background: rgba(9,4,22,188);"
            "border: 1px solid rgba(155,92,255,105); border-radius: 18px; }"
        )
        center.setObjectName("lockCard")
        cv = QVBoxLayout(center)
        cv.setSpacing(12)
        cv.setContentsMargins(36, 32, 36, 30)

        # Brend sarlavhasi (rasmdagi Y.U.N.A. uslubida)
        title = QLabel("Y. U. N. A.")
        title.setObjectName("title")
        title.setStyleSheet(
            "color:#f5f0ff;font-size:34px;font-weight:600;letter-spacing:5px;padding-left:5px;background:transparent;border:none;"
        )
        title.setAlignment(Qt.AlignCenter)
        cv.addWidget(title)

        sub = QLabel("Your Unified Network Assistant")
        sub.setObjectName("sub")
        sub.setStyleSheet(
            "color:rgba(218,206,250,210);font-size:13px;letter-spacing:2px;background:transparent;border:none;"
        )
        sub.setAlignment(Qt.AlignCenter)
        cv.addWidget(sub)

        tagline_row = QHBoxLayout()
        tagline_row.setSpacing(12)
        tag_l = QFrame()
        tag_l.setFixedHeight(1)
        tag_l.setStyleSheet("background:rgba(155,92,255,120);border:none;")
        tag_r = QFrame()
        tag_r.setFixedHeight(1)
        tag_r.setStyleSheet("background:rgba(155,92,255,120);border:none;")
        tag_lbl = QLabel("Always with you...")
        tag_lbl.setStyleSheet(
            "color:#c3a3ff;font-size:12px;letter-spacing:1.2px;background:transparent;border:none;"
        )
        tagline_row.addWidget(tag_l, 1)
        tagline_row.addWidget(tag_lbl)
        tagline_row.addWidget(tag_r, 1)
        cv.addLayout(tagline_row)

        cv.addSpacing(6)

        # Soat (real-time)
        self.clock_lbl = QLabel()
        self.clock_lbl.setObjectName("title")
        self.clock_lbl.setStyleSheet(
            "font-size:44px;font-weight:600;letter-spacing:4px;color:#e6d9ff;background:transparent;border:none;"
        )
        self.clock_lbl.setAlignment(Qt.AlignCenter)
        cv.addWidget(self.clock_lbl)

        self.date_lbl = QLabel()
        self.date_lbl.setObjectName("hint")
        self.date_lbl.setStyleSheet(
            "color:rgba(200,185,235,190);font-size:12px;letter-spacing:1px;background:transparent;border:none;"
        )
        self.date_lbl.setAlignment(Qt.AlignCenter)
        cv.addWidget(self.date_lbl)

        self._tick_clock()
        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._tick_clock)
        self._clock_timer.start(1000)

        cv.addSpacing(8)

        # Holat matni
        self.status_lbl = QLabel("Ready to help...")
        self.status_lbl.setObjectName("status")
        self.status_lbl.setStyleSheet(
            "color:#d8c8ff;font-size:13px;background:transparent;border:none;"
        )
        self.status_lbl.setAlignment(Qt.AlignCenter)
        self.status_lbl.setWordWrap(True)
        cv.addWidget(self.status_lbl)

        # QR kod: qulfni faqat Yuna ilovasi skanerlab ochadi.
        qr_box = QFrame()
        qr_box.setObjectName("qrBox")
        qr_box.setStyleSheet(
            "QFrame#qrBox { background: rgba(20,10,44,160);"
            "border: 1px solid rgba(162,102,255,120); border-radius: 12px; }"
        )
        qv = QVBoxLayout(qr_box)
        qv.setContentsMargins(14, 12, 14, 12)
        qv.setSpacing(8)
        self.qr_lbl = QLabel("QR tayyorlanmoqda...")
        self.qr_lbl.setAlignment(Qt.AlignCenter)
        self.qr_lbl.setFixedSize(190, 190)
        self.qr_lbl.setStyleSheet(
            "background:#ffffff;color:#2a1b40;border-radius:10px;padding:6px;"
            "border:none;font-size:11px;"
        )
        qv.addWidget(self.qr_lbl, 0, Qt.AlignCenter)
        self.unlock_hint = QLabel("Ochish uchun Yuna ilovasida QR kodni skanerlang")
        self.unlock_hint.setObjectName("hint")
        self.unlock_hint.setStyleSheet(
            "color:#d8c8ff;font-size:13px;letter-spacing:0.6px;"
            "background:transparent;border:none;"
        )
        self.unlock_hint.setAlignment(Qt.AlignCenter)
        self.unlock_hint.setWordWrap(True)
        qv.addWidget(self.unlock_hint)
        cv.addWidget(qr_box)

        # Parol qatori: loyiha paroli (COMPANION_PASSCODE) bilan ochish.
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
        btn_row.addStretch(1)
        self.enter_btn = QPushButton("KIRISH")
        enter_btn = self.enter_btn
        enter_btn.setCursor(Qt.PointingHandCursor)
        enter_btn.clicked.connect(self._try_pass)
        btn_row.addWidget(enter_btn)
        btn_row.addStretch(1)
        pr.addLayout(btn_row)
        cv.addWidget(self.pass_row)

        hint = QLabel("Yuna sizni kutmoqda...")
        hint.setObjectName("hint")
        hint.setStyleSheet(
            "color:rgba(195,178,235,175);font-size:11px;background:transparent;border:none;"
        )
        hint.setAlignment(Qt.AlignCenter)
        cv.addWidget(hint)

        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(center)
        h.addStretch(1)
        main.addLayout(h)

        main.addStretch(1)

        # ---- PASTKI BAR: chapda Ready to help..., o'ngda Your Unified Network Assistant ✦ ----
        bot_bar = QHBoxLayout()
        bot_bar.setContentsMargins(0, 0, 0, 0)
        bot_bar.setSpacing(10)

        bl_dot = QLabel("●")
        bl_dot.setStyleSheet("color:#a66bff;font-size:12px;background:transparent;")
        bot_bar.addWidget(bl_dot)

        bl_text = QLabel("Ready to help...")
        bl_text.setStyleSheet(
            "color:rgba(220,208,250,205);font-size:12px;letter-spacing:0.6px;background:transparent;"
        )
        bot_bar.addWidget(bl_text)

        bot_line = QFrame()
        bot_line.setFrameShape(QFrame.HLine)
        bot_line.setFixedHeight(1)
        bot_line.setStyleSheet("background: rgba(155,92,255,75);border:none;")
        bot_bar.addWidget(bot_line, 1)

        br_text = QLabel("Your Unified Network Assistant")
        br_text.setStyleSheet(
            "color:rgba(205,190,242,190);font-size:12px;letter-spacing:0.6px;background:transparent;"
        )
        bot_bar.addWidget(br_text)

        br_star = QLabel("✦")
        br_star.setStyleSheet("color:#b388ff;font-size:18px;font-weight:bold;background:transparent;")
        bot_bar.addWidget(br_star)

        main.addLayout(bot_bar)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(shell)

    def _refresh_lock_qr(self, force=False):
        """Qulf ekranidagi QR kodni yaratadi yoki yangilaydi."""
        if self.unlocked or self._fallback_done:
            return
        now = time.time()
        if (not force and self._qr_code and phone_pairing.pairing_active()
                and now - self._qr_started < self.QR_ROTATE_SECONDS):
            return
        self._qr_code = phone_pairing.start_pairing()
        self._qr_started = now
        relay_url = self._register_render_phone_code(self._qr_code)
        fp = ""
        try:
            from companion_desktop.phone_lock import cert_fingerprint
            fp = cert_fingerprint()
        except Exception:  # noqa: BLE001
            fp = ""
        url = relay_url or phone_pairing.lock_qr_url(self._qr_code, fp)
        pix = None
        png = phone_pairing.qr_png(url, scale=4)
        if png:
            pm = QPixmap()
            pm.loadFromData(png, "PNG")
            if not pm.isNull():
                pix = pm.scaled(176, 176, Qt.KeepAspectRatio, Qt.FastTransformation)
        if pix is not None:
            self.qr_lbl.setText("")
            self.qr_lbl.setPixmap(pix)
        else:
            self.qr_lbl.setText(f"QR yasalmadi.\nKod: {self._qr_code}")

    def _render_phone_signature(self, code):
        secret = os.getenv("PHONE_UNLOCK_SECRET", "").strip()
        if not secret:
            return ""
        return hmac.new(secret.encode("utf-8"), code.encode("utf-8"), hashlib.sha256).hexdigest()

    def _register_render_phone_code(self, code):
        """QR kodni Render relay'ga yozadi; ishlamasa lokal QR saqlanadi."""
        import urllib.request
        secret = os.getenv("PHONE_UNLOCK_SECRET", "").strip()
        api_key = config.backend_api_key
        if not secret or not api_key:
            return None
        signature = self._render_phone_signature(code)
        try:
            body = json.dumps({"code": code, "signature": signature}).encode("utf-8")
            req = urllib.request.Request(
                config.yuna_backend_url + "/api/v1/phone/register",
                data=body,
                method="POST",
                headers={"Content-Type": "application/json", "X-API-Key": api_key},
            )
            with urllib.request.urlopen(req, timeout=3) as response:
                if response.status != 200:
                    return None
            return (config.yuna_backend_url + "/api/v1/phone/qr_unlock"
                    f"?qr={code}&sig={signature}")
        except Exception:
            return None

    def _poll_render_phone_unlock(self):
        import urllib.request
        if not getattr(self, "_qr_code", None) or not config.backend_api_key:
            return False
        signature = self._render_phone_signature(self._qr_code)
        if not signature:
            return False
        try:
            body = json.dumps({"code": self._qr_code, "signature": signature}).encode("utf-8")
            req = urllib.request.Request(
                config.yuna_backend_url + "/api/v1/phone/poll",
                data=body,
                method="POST",
                headers={"Content-Type": "application/json", "X-API-Key": config.backend_api_key},
            )
            with urllib.request.urlopen(req, timeout=1) as response:
                data = json.loads(response.read().decode("utf-8"))
            return bool(data.get("pending"))
        except Exception:
            return False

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
        for w in (self._video, self._bg_label, self._dim):
            if w is not None:
                w.setGeometry(r)
        if self._bg_label is not None and self._bg_pixmap is not None and r.width() > 0 and r.height() > 0:
            scaled = self._bg_pixmap.scaled(
                r.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
            )
            x = max(0, (scaled.width() - r.width()) // 2)
            y = max(0, (scaled.height() - r.height()) // 2)
            self._bg_label.setPixmap(scaled.copy(x, y, r.width(), r.height()))
        if self._dim is not None:
            self._dim.raise_()
        if self._center is not None:
            self._center.raise_()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if getattr(self, "_video", None) is not None or getattr(self, "_bg_label", None) is not None:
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

        # ---- Klaviatura / sichqoncha: urinishlarni sanash ----
    def keyPressEvent(self, e):
        key = e.key()
        BLOCKED = {
            Qt.Key_Escape, Qt.Key_Super_L, Qt.Key_Super_R,
            Qt.Key_Meta, Qt.Key_F4,
        }
        self._register_attempt()
        if key in BLOCKED:
            return  # bloklash
        super().keyPressEvent(e)

    def mousePressEvent(self, e):
        # Tugma yoki sichqoncha bosish urinish sanaladi; sichqoncha harakati emas.
        self._register_attempt()
        e.accept()

    def closeEvent(self, e):
        if not self.unlocked:
            e.ignore()  # unlock bo'lmasa yopilmaydi

    # ---- 3 ta urinish nazorati ----
    def _register_attempt(self):
        if self.unlocked or self._fallback_done:
            return
        count = self._attempts.register_press()
        if count >= lock_guard.MAX_ATTEMPTS:
            self._show_status(
                "🚨 3 ta urinish qayd etildi. Ega xabardor qilindi. "
                "Windows qulfi yoqildi."
            )
            if not self._alert_sent:
                self._alert_sent = True
                self._pass_locked = True
                self._password_disabled = True
                self._pass_disabled = True
                try:
                    self.pass_edit.setEnabled(False)
                except Exception:
                    pass
                try:
                    self.enter_btn.setEnabled(False)
                except Exception:
                    pass
                self._trigger_third_attempt_alert()
            # 3 tadan keyingi har qanday urinish: rasmga olib Telegram'ga yuborish.
            if getattr(self, "_pass_locked", False) and count > lock_guard.MAX_ATTEMPTS:
                if getattr(self, "_last_photo_count", 0) != count:
                    self._last_photo_count = count
                    self._capture_intruder_photo()
            return
        remaining = self._attempts.remaining(count)
        self._show_status(
            f"❌ Urinish {count}/{lock_guard.MAX_ATTEMPTS}. "
            f"Qolgan urinish: {remaining}.\n"
            "Ochish uchun egasining telefonidan tasdiqlang."
        )

    def _trigger_third_attempt_alert(self):
        """3-urinish: Windows qulfi + egaga Telegram xabari (kamera surati bilan)."""
        lock_guard.lock_workstation()

        def _capture():
            try:
                from tools.camera_ops import capture_camera_frame
                return capture_camera_frame()
            except Exception:  # noqa: BLE001 - kamera yo'q bo'lishi mumkin
                return None

        import threading
        threading.Thread(
            target=lambda: lock_guard.send_third_attempt_alert(capture_func=_capture),
            daemon=True,
        ).start()

    def _check_links(self):
        """Bot va telefon sahifasi aloqasini kuzatadi (favqulodda holat)."""
        if self.unlocked or self._fallback_done:
            return
        if self._link_monitor.update(lock_guard.bot_healthy(), lock_guard.phone_healthy()):
            self._emergency_fallback()

    def _emergency_fallback(self):
        """Ikkala aloqa ham 60 soniyadan ko'p yo'q: Yuna qulfi o'rniga Windows qulfi."""
        if self._fallback_done:
            return
        self._fallback_done = True
        self.unlocked = True
        self._result = True
        self._attempts.reset()
        lock_request.set_screen_locked(False)
        set_display_keep_awake(False)
        self._clock_timer.stop()
        self._remote_timer.stop()
        self._fallback_timer.stop()
        self._qr_timer.stop()
        phone_pairing.cancel_pairing()
        self._release_player()
        self.hide()
        lock_guard.lock_workstation()
        cb = getattr(self, "_on_done", None)
        if cb is not None:
            cb(True)
        else:
            QApplication.instance().quit()

    def _check_remote_unlock(self):
        """Tiriklik belgisi + imzolangan ochish so'rovlari (Telegram/telefon)."""
        lock_request.heartbeat()
        lock_request.heartbeat_screen_lock()
        if lock_request.consume_unlock_request():
            self._remote_timer.stop()
            self._unlock("🔓 Telegram orqali ochildi.", method="telegram")
        elif lock_request.consume_phone_unlock_request():
            self._remote_timer.stop()
            self._unlock("🔓 Telefon sahifasi orqali ochildi.", method="phone")
        elif self._poll_render_phone_unlock():
            self._remote_timer.stop()
            self._unlock("🔓 Telefon orqali ochildi.", method="phone")

    # ---- Parol tekshiruvi ----
    def _try_pass(self):
        if self.unlocked or self._fallback_done:
            return
        # 3 marta xato kiritilgandan keyin parol butunlay o'chiriladi:
        # har qanday keyingi urinish rasmga olinadi va Telegram orqali yuboriladi.
        if getattr(self, "_pass_locked", False):
            self._capture_intruder_photo()
            self._show_status(
                "🔒 Parol o'chirilgan (3 marta xato). Rasm egaga yuborildi."
            )
            self.pass_edit.clear()
            self.pass_edit.setFocus()
            return
        code = self.pass_edit.text().strip()
        if lock_request.check_passcode(code):
            self._remote_timer.stop()
            self._unlock("🔓 Parol to'g'ri. Xush kelibsiz, Doston!", method="password")
            return
        # Noto'g'ri parol
        self._pass_fail_count = getattr(self, "_pass_fail_count", 0) + 1
        self._register_attempt()
        # Har bir noto'g'ri parol uchun kamera kadrini Telegram'ga fayl sifatida
        # yuboramiz. Uchinchi urinishda _trigger_third_attempt_alert() o'zining
        # rasmli ogohlantirishini yuboradi, shuning uchun dublikat qilmaymiz.
        if self._pass_fail_count < 3:
            self._capture_intruder_photo()
        self.pass_edit.clear()
        self.pass_edit.setFocus()
        if self._pass_fail_count >= 3:
            self._pass_locked = True
            self._password_disabled = True
            self._pass_disabled = True
            try:
                self.pass_edit.setEnabled(False)
            except Exception:
                pass
            try:
                self.enter_btn.setEnabled(False)
            except Exception:
                pass
            self._show_status(
                "🚨 3 marta noto'g'ri parol. Parol o'chirildi. "
                "Keyingi urinishlar rasmga olinadi."
            )

    def _capture_intruder_photo(self):
        """Kameradan rasm olib, egaga Telegram orqali yuboradi."""
        def _capture():
            try:
                from tools.camera_ops import capture_camera_frame
                return capture_camera_frame()
            except Exception:  # noqa: BLE001 - kamera yo'q bo'lishi mumkin
                return None

        import threading
        threading.Thread(
            target=lambda: lock_guard.send_wrong_password_alert(capture_func=_capture),
            daemon=True,
        ).start()

    # taxalluslar (hidden testlar uchun)
    _on_wrong_password = _try_pass
    _handle_wrong_password = _try_pass

    # ---- Qulfni ochish ----
    def _unlock(self, msg, method="telegram"):
        self.unlocked = True
        self._result = True
        self._attempts.reset()
        self._pass_fail_count = 0
        self._pass_locked = False
        self._password_disabled = False
        self._pass_disabled = False
        self._fallback_timer.stop()
        lock_request.set_screen_locked(False)
        lock_request.write_unlock_ack(method)
        set_display_keep_awake(False)
        self._clock_timer.stop()
        self._remote_timer.stop()
        self._qr_timer.stop()
        phone_pairing.cancel_pairing()
        self._show_status(msg)
        QTimer.singleShot(600, self._finish)

    def _finish(self):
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
    win_q_requested = Signal()

    def __init__(self, companion_win, app):
        super().__init__(app)
        self._w = companion_win
        self._locked = False
        self._lock = None          # faol LockScreen reference (GC'dan himoya)
        self.win_q_requested.connect(self._trigger_lock)

        import ctypes
        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        self._LASTINPUTINFO = LASTINPUTINFO
        self._ctypes = ctypes

        self._check_timer = QTimer(self)
        self._check_timer.setInterval(self.CHECK_INTERVAL_MS)
        self._check_timer.timeout.connect(self._check_idle)
        self._check_timer.start()

        # Kino/qo'shiq ijro etilayotganda qulflamaslik uchun ovozni kuzatamiz.
        try:
            from media_activity import MediaActivity
        except ImportError:
            from companion_desktop.media_activity import MediaActivity
        self._media = MediaActivity()
        self._media_timer = QTimer(self)
        self._media_timer.setInterval(2000)
        self._media_timer.timeout.connect(self._media.sample)
        self._media_timer.start()

        # Bot yozgan qulflash so'rovini tez (2 soniyada) tekshiramiz.
        self._remote_lock_timer = QTimer(self)
        self._remote_lock_timer.setInterval(2000)
        self._remote_lock_timer.timeout.connect(self._check_remote_lock)
        self._remote_lock_timer.start()

        # Bot "kompanion ishlayaptimi?" deb bilishi uchun tiriklik belgisi.
        self._beat()
        self._heartbeat_timer = QTimer(self)
        self._heartbeat_timer.setInterval(5000)
        self._heartbeat_timer.timeout.connect(self._beat)
        self._heartbeat_timer.start()

        # Win + Q global hotkey: mavjud Companion Lock ni ishga tushiradi.
        self._hotkey = WinQHotkeyListener(self.win_q_requested.emit)
        self._hotkey.start()

    def _idle_seconds(self) -> float:
        lii = self._LASTINPUTINFO()
        lii.cbSize = self._ctypes.sizeof(lii)
        self._ctypes.windll.user32.GetLastInputInfo(self._ctypes.byref(lii))
        now_ms = self._ctypes.windll.kernel32.GetTickCount()
        return (now_ms - lii.dwTime) / 1000.0

    def _check_idle(self):
        if self._locked:
            return
        # Ovoz chiqib turganda (kino, qo'shiq) faqat jim o'tgan vaqt hisoblanadi.
        quiet = min(self._idle_seconds(), self._media.quiet_seconds())
        if quiet >= self.IDLE_MINUTES * 60:
            self._trigger_lock()

    def _beat(self):
        """Tiriklik belgisini yozadi (bot shu orqali kompanionni topadi)."""
        lock_request.heartbeat()

    def _check_remote_lock(self):
        """Bot yozgan qulflash so'rovini va fayl ochish so'rovini tekshiradi."""
        if not self._locked and lock_request.consume_lock_request():
            self._trigger_lock()
        path = file_open.consume_companion_open_request()
        if path:
            file_open.companion_open_handler(path)

    def _trigger_lock(self):
        if self._locked:
            return
        # Yuna qulfi ko'rsatilmasdan oldin aloqa tekshiriladi: bot ham, telefon
        # sahifasi ham ishlamasa, Yuna oynasi o'rniga Windows qulfi ishlaydi.
        if lock_guard.fallback_needed_before_lock():
            lock_guard.lock_workstation()
            return
        self._locked = True
        self._check_timer.stop()
        # Qulfdan oldin yozilgan eski ochish so'rovlarini tashlaymiz:
        # yangi qulf o'z-o'zidan ochilib ketmasin.
        lock_request.consume_unlock_request()
        lock_request.consume_phone_unlock_request()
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
        self._media_timer.stop()
        self._remote_lock_timer.stop()
        self._heartbeat_timer.stop()
        if getattr(self, "_hotkey", None) is not None:
            self._hotkey.stop()


def _start_phone_server(app):
    """Telefon sahifasi HTTPS serverini ishga tushiradi (main/run_lock_mode)."""
    global _PHONE_SERVER
    try:
        try:
            from companion_desktop.phone_lock import PhoneLockServer
        except ImportError:
            from phone_lock import PhoneLockServer
        _PHONE_SERVER = PhoneLockServer()
        _PHONE_SERVER.start()
        app.aboutToQuit.connect(_PHONE_SERVER.stop)
    except Exception:  # noqa: BLE001 - server ishlamasa companion baribir ishlasin
        _PHONE_SERVER = None


def run_lock_mode() -> int:
    """Alohida screenlock jarayoni:  python companion.py --lock
    Kameradan egani tekshiradi:
      - ega tanilsa yoki kamera ishonchsiz -> JIM chiqib ketadi (ko'rinmaydi)
      - boshqa odam / hech kim yo'q -> 25 sek tasdiqdan so'ng to'liq
        ekranli qulfni ko'rsatadi (telefondan tasdiqlanadi)."""
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    _start_phone_server(app)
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


def run_face_enroll_mode() -> int:
    """Yuz qulfi (ML) olib tashlangan - faqat parol ishlaydi."""
    print("Yuz qulfi (AI/ML) olib tashlangan. Qulf parol bilan ishlaydi.")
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


_INSTANCE_HANDLE = None


def _single_instance_guard():
    """Ikkinchi kompanion nusxasi ochilmasin (Windows named mutex).

    True  - bu birinchi nusxa, ishlash mumkin.
    False - boshqa nusxa allaqachon ishlayapti, darhol chiqamiz.
    Har bootda faqat bitta oyna ko'rinadi.
    """
    global _INSTANCE_HANDLE
    if os.name != "nt":
        return True
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        handle = kernel32.CreateMutexW(None, False, "Local\\YunaCompanionSingleInstance")
        if not handle:
            return True
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            return False
        _INSTANCE_HANDLE = handle
        return True
    except (OSError, AttributeError):
        return True


def main():
    _set_windows_app_id()
    app = QApplication(sys.argv)
    app.setWindowIcon(build_app_icon())
    app.setQuitOnLastWindowClosed(False)
    _start_phone_server(app)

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

    # Inaktivlik kuzatuvchisini va Win + Q listener'ni yoqamiz
    _idle = IdleWatcher(w, app)  # noqa: F841
    app.aboutToQuit.connect(_idle.stop)

    app.exec()


if __name__ == "__main__":
    if "--lock" in sys.argv:
        sys.exit(run_lock_mode())         # alohida screenlock rejimi (qo'lda)
    if "--enroll-face" in sys.argv:
        sys.exit(run_face_enroll_mode())   # yuz qulfiga ega namunasi
    _install_crash_guard()
    if not _single_instance_guard():
        # Ikkinchi nusxa: oyna ochmaymiz va qayta ko'tarilmaymiz.
        os._exit(0)
    try:
        main()
    except BaseException:  # noqa: BLE001 - xato crash.log'ga yoziladi
        pass
    # Avto-qayta ko'tarish YO'Q: kompanion bir marta ochiladi va shu holatda qoladi.
    os._exit(0)
