"""Dasturchi vositalari uchun umumiy yordamchilar.

Maqsad - token tejamkorligi: har bir buyruq chiqishi aniq limit bilan
qisqaradi, xatolar bitta qatorlik qisqa xabar bo'ladi, uzun yo'llar
loyiha ildisiga nisbatan ko'rsatiladi.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

# Kod deb qaraladigan matn fayllari (indeks va qidiruv shu ro'yxatdan ishlaydi)
TEXT_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".rs", ".java",
    ".kt", ".c", ".h", ".cpp", ".hpp", ".cs", ".php", ".rb", ".swift", ".sql",
    ".html", ".css", ".scss", ".vue", ".svelte", ".md", ".json", ".yaml",
    ".yml", ".toml", ".ini", ".cfg", ".sh", ".ps1", ".bat", ".txt",
}

# Hech qachon indeks/qidiruvga arilmaydigan papkalar
SKIP_DIRS = {
    ".git", ".ai-agent", "node_modules", "venv", ".venv", "__pycache__",
    "dist", "build", ".next", ".nuxt", "target", "out", ".idea", ".vscode",
    "site-packages", ".mypy_cache", ".pytest_cache", "vendor", "coverage",
    "textures", "camera", "screenshots", "recordings",
}

# Maxfiylik uchun butunlay chetlanadigan fayl nomlari
SKIP_NAMES = {".env", ".env.local", ".env.production", "id_rsa", "credentials.json"}

# Bitta fayl indeks/qidiruv uchun o'qiladigan maksimal hajmi
MAX_FILE_BYTES = 400_000


def root_of(path: str) -> Path:
    """Loyiha papkasini tekshirib qaytaradi; yo'q bo'lsa qisqa xato matni."""
    root = Path(path).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError(f"Loyiha papkasi topilmadi: {path}")
    return root


def is_skipped(file_path: Path, root: Path) -> bool:
    """Indeks/qidiruv uchun chetlatish kerakligini tekshiradi."""
    if any(part in SKIP_DIRS for part in file_path.relative_to(root).parts):
        return True
    name = file_path.name.lower()
    if name in SKIP_NAMES or name.startswith(".env"):
        return True
    return False


def is_code_file(file_path: Path) -> bool:
    return file_path.suffix.lower() in TEXT_EXTENSIONS


def read_text(file_path: Path) -> str:
    """Faylni xavfsiz o'qiydi (katta fayllar va binarlar chetlanadi)."""
    try:
        if file_path.stat().st_size > MAX_FILE_BYTES:
            return ""
        return file_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def trim(text: str, limit: int = 2500) -> str:
    """Matnni oxiridan kesib, nechta belgi tashlab yuborilganini ko'rsatadi."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    removed = len(text) - limit
    return f"{text[:limit].rstrip()}\n…[{removed} belgi qisqartirildi]"


def run_cmd(args: list[str], cwd: Path, timeout: int = 45, limit: int = 2500) -> str:
    """Buyruqni ishga tushiradi va qisqartirilgan chiqishni qaytaradi.

    Chiqish formati: stdout (+ stderr alohida bo'limda) va oxirida exit code.
    """
    try:
        result = subprocess.run(
            args, cwd=cwd, capture_output=True, text=True,
            timeout=timeout, encoding="utf-8", errors="replace",
        )
    except FileNotFoundError:
        return f"Xato: '{args[0]}' o'rnatilmagan yoki PATH'da yo'q."
    except subprocess.TimeoutExpired:
        return f"Xato: buyruq {timeout} soniyada tugamadi."
    out = (result.stdout or "")
    if result.stderr:
        out += f"\n[stderr]\n{result.stderr}"
    out = (out.strip() or "(natija yo'q)")
    body = trim(out, limit)
    if result.returncode == 0:
        return body
    return f"{body}\n[exit {result.returncode}]"


def run_raw(args: list[str], cwd: Path, timeout: int = 60) -> tuple[int, str]:
    """Chiqishni umuman o'zgartirmaydi (Git .diff fayllari uchun muhim -
    oxirgi yangi qator yo'qolsa patch buziladi)."""
    try:
        result = subprocess.run(args, cwd=cwd, capture_output=True, timeout=timeout)
    except FileNotFoundError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, ""
    # Baytlardan dekod qilamiz: \r\n saqlanib, patch keyin buzilmaydi
    return result.returncode, (result.stdout or b"").decode("utf-8", errors="replace")


def rel(path: Path, root: Path) -> str:
    """Yo'lni loyiha ildisiga nisbatan qisqa ko'rinishda qaytaradi."""
    try:
        return str(path.relative_to(root)).replace("\\", "/")
    except ValueError:
        return str(path)
