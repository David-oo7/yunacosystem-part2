"""
YUNA - kalitlarni sozlash oynasi (.env yaratadi/tahrirlaydi).

Nima uchun kerak: o'rnatuvchi (installer) ichida maxfiy kalitlar BO'LMAYDI.
Shuning uchun dastur birinchi marta ishga tushganda kalitlarni o'zingiz
kiritasiz - shu oyna orqali.

Ishga tushirish:
    python scripts\\key_setup.py        # grafik oyna (PySide6)
    python scripts\\key_setup.py --cli  # oyna bo'lmasa - konsol rejimi

Kalitlar loyiha ildizidagi `.env` fayliga yoziladi.

Har bir laptopning .env'ida "# aelira-machine=<kompyuter nomi>" belgisi
bo'ladi - shunda o'rnatuvchi/qurilma papkasi boshqa mashinadan ko'chirilganini
aniqlab, yangi bo'sh .env yaratadi (qiymatlar yo'qolmasligi uchun eskisi
.env.from-<host>-<sana>.bak nomiga saqlanadi).
"""
from __future__ import annotations

import os
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT / ".env"
TEMPLATE_PATH = ROOT / ".env.example"
# .env boshidagi mashina belgisi (setup_env.ps1 ham shu formatni ishlatadi)
MACHINE_MARK = "# aelira-machine="

# Maydon tartibi: (guruh, kalit, label, maxfiy)
FIELDS: list[tuple[str, str, str, bool]] = [
    ("Telegram (hub)", "TELEGRAM_BOT_TOKEN",
     "Bot tokeni (@BotFather)", True),
    ("Telegram (hub)", "ALLOWED_USER_IDS",
     "Ruxsat etilgan ID(lar), vergul bilan", False),

    ("LLM kalitlari", "OPENROUTER_API_KEY", "OpenRouter (sk-or-...)", True),
    ("LLM kalitlari", "GROQ_API_KEY", "Groq (gsk_...)", True),
    ("LLM kalitlari", "GEMINI_API_KEY", "Gemini", True),

    ("Ovozli javob (TTS)", "VOICELAB_API_KEY",
     "VoiceLab API kaliti (o'zbek ovozi; bo'sh = edge-tts)", True),
    ("Ovozli javob (TTS)", "VOICELAB_VOICE_ID",
     "VoiceLab ovoz ID (standart: Yuna ovozi)", False),
    ("Ovozli javob (TTS)", "VOICELAB_SPEED",
     "Ovoz tezligi 0.5-2.0 (standart 1.0)", False),
    ("Ovozli javob (TTS)", "TTS_VOLUME",
     "Ijro balandligi 0-100 (standart 100)", False),

    ("Qurilma roli", "AELIRA_ROLE", "Rol: hub yoki agent", False),
    ("Qurilma roli", "DEVICE_NAME", "Bu laptopning nomi", False),
    ("Qurilma roli", "HUB_HOST", "Agent uchun: hub IP manzili", False),
    ("Qurilma roli", "AGENT_TOKEN", "Hub/agent umumiy kaliti", True),

    ("Musiqa", "MUSIC_COOKIE_BROWSER",
     "YouTube cookie brauzeri: firefox / chrome / edge (bo'sh = o'chiq)", False),
    ("Musiqa", "MUSIC_DIR", "Kutubxona papkasi (standart: music)", False),

    ("Ixtiyoriy", "COMPANION_PASSCODE", "Kampanion paroli", True),
    ("Ixtiyoriy", "OBSIDIAN_VAULT_PATH", "Obsidian vault papkasi", False),
    ("Ixtiyoriy", "SUPABASE_URL", "Supabase URL (bo'sh = lokal sqlite)", False),
    ("Ixtiyoriy", "AE_OWNER_UID", "Supabase owner uid", False),
]

HINTS = (
    "Kalitlar <loyiha>\\.env fayliga yoziladi. Bu fayl git'ga kirmaydi.\n"
    "Hub uchun kamida: TELEGRAM_BOT_TOKEN + bitta LLM kaliti.\n"
    "Agent laptopda esa faqat AGENT_TOKEN va HUB_HOST kerak."
)


def current_host() -> str:
    """Bu kompyuter nomi (Windows'da COMPUTERNAME, aks holda hostname)."""
    return (os.environ.get("COMPUTERNAME") or socket.gethostname() or "UNKNOWN").strip()


def env_machine_host() -> str:
    """.env dagi mashina belgisi; belgi bo'lmasa bo'sh satr."""
    if not ENV_PATH.is_file():
        return ""
    try:
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith(MACHINE_MARK.strip()):
                return stripped.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def machine_note() -> str:
    """Oyna/konsol boshiga chiqadigan qisqa izoh."""
    host = current_host()
    prev = env_machine_host()
    if not ENV_PATH.is_file():
        return f".env hali yo'q - {host} uchun yangi fayl yaratiladi."
    if prev == host:
        return f".env bu mashinaga tegishli ({host})."
    if not prev:
        return ".env mavjud, lekin mashina belgisi yo'q - saqlanadi."
    return (f"DIQQAT: bu .env '{prev}' mashinasidan ko'chirilgan. "
            f"O'zingizning ({host}) kalitlaringizni kiriting.")


# ---------------------- .env o'qish/yozish (oddiy, bog'liqliksiz) -----------

def read_env() -> dict[str, str]:
    """.env (bo'lmasa .env.example) ni kalit -> qiymat xaritasiga o'qiydi."""
    data: dict[str, str] = {}
    for path in (ENV_PATH, TEMPLATE_PATH):
        if not path.is_file():
            continue
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                if key:
                    data[key] = value.strip()
        except OSError:
            continue
    return data


def write_env(values: dict[str, str]) -> Path:
    """.env faylini yozadi: mavjud izoh/satrlarni saqlaydi, kalitlarni yangilaydi."""
    lines: list[str] = []
    if ENV_PATH.is_file():
        lines = ENV_PATH.read_text(encoding="utf-8").splitlines()
    elif TEMPLATE_PATH.is_file():
        # Shablonni izohlar bilan nusxalaymiz (qiymatlar bo'sh bo'ladi)
        lines = TEMPLATE_PATH.read_text(encoding="utf-8").splitlines()

    done: set[str] = set()
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in values:
                out.append(f"{key}={values[key]}")
                done.add(key)
                continue
        out.append(line)

    for key, value in values.items():
        if key not in done:
            out.append(f"{key}={value}")

    # Mashina belgisini doim yangilaymiz: kalitlarni kiritayotgan kompyuter -
    # endi shu .env'ning egasi.
    out = [ln for ln in out
           if not ln.strip().startswith(MACHINE_MARK.strip())]
    out.insert(0, f"{MACHINE_MARK.strip()}{current_host()}")

    ENV_PATH.write_text("\n".join(out).rstrip() + "\n", encoding="utf-8")
    return ENV_PATH


def missing_required(values: dict[str, str]) -> list[str]:
    """Hub roli uchun kam bo'lgan kalitlar ro'yxati."""
    role = (values.get("AELIRA_ROLE") or "hub").lower()
    if role != "hub":
        if not values.get("HUB_HOST", "").strip():
            return ["Agent uchun HUB_HOST kerak"]
        return []
    problems = []
    if not values.get("TELEGRAM_BOT_TOKEN", "").strip():
        problems.append("TELEGRAM_BOT_TOKEN bo'sh")
    llm_keys = ("OPENROUTER_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY")
    if not any(values.get(k, "").strip() for k in llm_keys):
        problems.append("LLM kalitlarining hech biri yo'q")
    if not values.get("ALLOWED_USER_IDS", "").strip():
        problems.append("ALLOWED_USER_IDS bo'sh (bot sizning xabaringizni qabul qilmaydi)")
    return problems


# ------------------------------- grafik oyna ---------------------------------

def run_gui() -> int:
    try:
        from PySide6.QtWidgets import (QApplication, QCheckBox, QFormLayout,
                                       QGroupBox, QHBoxLayout, QLabel,
                                       QLineEdit, QMessageBox, QPushButton,
                                       QVBoxLayout, QWidget)
    except Exception as e:  # noqa: BLE001
        print(f"PySide6 topilmadi ({e}) - konsol rejimiga o'tamiz.")
        return run_cli()

    current = read_env()
    fields: dict[str, QLineEdit] = {}

    win = QWidget()
    win.setWindowTitle("YUNA // Kalitlarni sozlash")
    win.setMinimumWidth(560)

    lay = QVBoxLayout(win)
    head = QLabel((HINTS + "\n" + machine_note()).replace("\n", "<br>"))
    from PySide6.QtCore import Qt
    head.setTextFormat(Qt.TextFormat.RichText)
    lay.addWidget(head)

    groups: dict[str, QFormLayout] = {}
    for group, key, label, secret in FIELDS:
        if group not in groups:
            box = QGroupBox(group)
            form = QFormLayout(box)
            lay.addWidget(box)
            groups[group] = form
        edit = QLineEdit()
        edit.setText(current.get(key, ""))
        if secret:
            edit.setEchoMode(QLineEdit.Password)
            reveal = QCheckBox("ko'rsatish")
            reveal.toggled.connect(
                lambda on, e=edit: e.setEchoMode(
                    QLineEdit.Normal if on else QLineEdit.Password))
            row = QHBoxLayout()
            row.addWidget(edit)
            row.addWidget(reveal)
            holder = QWidget()
            holder.setLayout(row)
            groups[group].addRow(label + ":", holder)
        else:
            groups[group].addRow(label + ":", edit)
        fields[key] = edit

    def collect() -> dict[str, str]:
        return {k: v.text().strip() for k, v in fields.items()}

    def save(close: bool) -> bool:
        values = collect()
        try:
            path = write_env(values)
        except OSError as e:
            QMessageBox.critical(win, "Xato", f".env yozib bo'lmadi: {e}")
            return False
        problems = missing_required(values)
        msg = f"Saqlandi: {path}"
        if problems:
            msg += "\n\nKam bo'lganlar:\n• " + "\n• ".join(problems)
            QMessageBox.warning(win, "Saqlandi (lekin tekshiring)", msg)
        else:
            QMessageBox.information(win, "Saqlandi", msg)
        if close and not problems:
            QApplication.quit()
        return True

    btns = QHBoxLayout()
    save_btn = QPushButton("Saqlash")
    save_btn.clicked.connect(lambda: save(False))
    save_close = QPushButton("Saqlash va yopish")
    save_close.clicked.connect(lambda: save(True))
    start = QPushButton("▶ Botni qayta ishga tushirish")
    start.clicked.connect(restart_bot)
    btns.addWidget(start)
    btns.addStretch(1)
    btns.addWidget(save_btn)
    btns.addWidget(save_close)
    lay.addLayout(btns)

    win.resize(560, 640)
    win.show()
    QApplication.exec()
    return 0


# ------------------------------- konsol rejimi -------------------------------

def run_cli() -> int:
    print("=" * 60)
    print("YUNA - kalitlarni sozlash (konsol rejimi)")
    print(HINTS)
    print(machine_note())
    print("=" * 60)
    current = read_env()
    values = dict(current)
    for _group, key, label, secret in FIELDS:
        tip = " (bo'sh = o'zgartirmaslik)" if key in current else ""
        raw = input(f"{label}{tip}: ").strip()
        if raw:
            values[key] = raw
    path = write_env(values)
    print(f"\nSaqlandi: {path}")
    problems = missing_required(values)
    for p in problems:
        print("  DIQQAT:", p)
    return 0 if not problems else 1


def restart_bot() -> None:
    """Bot + kampanionni qayta ishga tushiradi (scripts\\run_bot.bat)."""
    import subprocess

    bat = ROOT / "scripts" / "run_bot.bat"
    if not bat.is_file():
        print(f"Topilmadi: {bat}")
        return
    subprocess.Popen(  # noqa: S603, S607
        ["cmd", "/c", str(bat)], cwd=str(ROOT), close_fds=True)


def main() -> int:
    if "--cli" in sys.argv:
        return run_cli()
    try:
        return run_gui()
    except Exception as e:  # noqa: BLE001
        print(f"Grafik oyna ochilmadi ({e}) - konsol rejimi.")
        return run_cli()


if __name__ == "__main__":
    sys.exit(main())
