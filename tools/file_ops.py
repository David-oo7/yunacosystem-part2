"""
Laptopdagi fayllar bilan ishlash: o'qish, yozish, ro'yxatlash, qidirish, o'chirish,
ma'lumot olish va Telegram orqali yuborishga tayyorlash.
Disk harfi (C, D, E...) bo'yicha qidirish qo'llab-quvvatlanadi.
"""
import os
import string
import time
from pathlib import Path

MAX_TELEGRAM_FILE_BYTES = 49 * 1024 * 1024


def _format_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def _normalize_drive(drive: str) -> str | None:
    """'D', 'D:', 'd:\\', 'disk D' kabi yozuvni 'D:' ga aylantiradi."""
    if not drive:
        return None
    s = drive.strip().upper()
    # "DISK D", "D DISK", "D:" va h.k.
    for ch in string.ascii_uppercase:
        if ch in s and (f"{ch}:" in s or s == ch or s.startswith(ch) or f"DISK {ch}" in s or f"{ch} DISK" in s):
            return f"{ch}:"
    # Faqat harf
    if len(s) == 1 and s.isalpha():
        return f"{s}:"
    if len(s) >= 2 and s[0].isalpha() and s[1] in (":", "\\", "/"):
        return f"{s[0]}:"
    return None


def get_available_drives() -> list[str]:
    """Windows da mavjud disk harflarini qaytaradi: ['C:', 'D:', ...]"""
    drives = []
    for letter in string.ascii_uppercase:
        root = f"{letter}:\\"
        if os.path.exists(root):
            drives.append(f"{letter}:")
    return drives


def read_file(path: str, max_chars: int = 20000) -> str:
    p = Path(path).expanduser()
    if not p.exists():
        return f"Xato: fayl topilmadi: {path}"
    if not p.is_file():
        return f"Xato: bu fayl emas: {path}"
    text = p.read_text(encoding="utf-8", errors="replace")
    if len(text) > max_chars:
        text = text[:max_chars] + f"\n... [{len(text) - max_chars} belgi qisqartirildi]"
    return text


def write_file(path: str, content: str, overwrite: bool = True) -> str:
    p = Path(path).expanduser()
    # Agar faqat fayl nomi berilgan bo'lsa (papka/disk ko'rsatilmagan), uni
    # avtomatik ravishda joriy foydalanuvchining Desktop papkasiga joylashtiramiz —
    # AI'dan yoki foydalanuvchidan foydalanuvchi nomini so'rash shart emas,
    # chunki Path.home() joriy Windows foydalanuvchisini o'zi aniqlaydi.
    if not p.is_absolute() and p.parent == Path("."):
        desktop = Path.home() / "Desktop"
        desktop.mkdir(parents=True, exist_ok=True)
        p = desktop / p.name

    if p.exists() and not overwrite:
        return f"Xato: fayl allaqachon mavjud va overwrite=False: {p}"

    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"Yozildi: {p} ({len(content)} belgi)"
    except PermissionError:
        # Odatda: himoyalangan papka (Windows, Program Files, System32),
        # yoki fayl boshqa dastur tomonidan qulflangan (masalan, o'sha fayl
        # boshqa nusxada ochiq va faqat o'qish uchun bo'lgan).
        fallback_dir = Path.home() / "Desktop"
        try:
            fallback_dir.mkdir(parents=True, exist_ok=True)
            fallback_path = fallback_dir / p.name
            fallback_path.write_text(content, encoding="utf-8")
            return (
                f"Xato: '{path}' manziliga yozishga ruxsat yo'q (himoyalangan papka "
                f"yoki fayl boshqa joyda ochiq/qulflangan bo'lishi mumkin).\n"
                f"O'rniga Desktop'ga yozildi: {fallback_path}"
            )
        except Exception as e2:
            return (
                f"Xato: '{path}' manziliga yozishga ruxsat yo'q va zaxira "
                f"(Desktop) manzilga ham yozib bo'lmadi: {e2}\n"
                f"Tavsiya: boshqa papka ko'rsating (masalan Documents yoki Desktop) "
                f"yoki dasturni administrator sifatida ishga tushiring."
            )
    except OSError as e:
        return f"Xato: '{path}' manziliga yozib bo'lmadi: {e}"


def list_dir(path: str = ".") -> str:
    p = Path(path).expanduser()
    if not p.exists():
        return f"Xato: papka topilmadi: {path}"
    entries = sorted(p.iterdir(), key=lambda x: (x.is_file(), x.name.lower()))
    lines = []
    for e in entries:
        marker = "[DIR] " if e.is_dir() else "      "
        lines.append(f"{marker}{e.name}")
    return "\n".join(lines) if lines else "(bo'sh papka)"


def search_files(path: str, pattern: str, max_results: int = 50) -> str:
    p = Path(path).expanduser()
    if not p.exists():
        return f"Xato: papka topilmadi: {path}"
    matches = list(p.rglob(pattern))[:max_results]
    if not matches:
        return "Hech narsa topilmadi."
    return "\n".join(str(m) for m in matches)


def _resolve_search_roots(drive: str | None) -> list[Path] | None:
    """
    'drive' qiymatini qidiruv root'lariga aylantiradi:
    - None/bo'sh -> laptopdagi barcha mavjud disklar (global qidiruv)
    - 'D', 'D:', 'disk D' -> shu disk root'i
    - 'D:\\Projects' kabi to'liq/qisman yo'l -> aynan shu papka
    Topilmasa None qaytaradi (chaqiruvchi xatoni ishlaydi).
    """
    if not drive or not drive.strip():
        return [Path(f"{d}\\") for d in get_available_drives()]

    s = drive.strip()
    if len(s) > 2 and s[1] == ":" and ("\\" in s or "/" in s):
        p = Path(s).expanduser()
        return [p] if p.exists() else None

    d = _normalize_drive(s)
    if not d:
        return None
    root = Path(f"{d}\\")
    return [root] if root.exists() else None


def find_file(
    name_or_pattern: str = "",
    drive: str | None = None,
    extension: str | None = None,
    search_content: bool = False,
    modified_after: str | None = None,
    modified_before: str | None = None,
    min_size: int | None = None,
    max_size: int | None = None,
    max_results: int = 100,
    page: int = 1,
    page_size: int = 50,
    user_id: int | None = None,
) -> str:
    """
    Global fayl qidiruv (READ-ONLY): `drive` berilmasa laptopdagi BARCHA mavjud
    disklar bo'ylab, berilsa faqat o'sha disk/papka ichida chuqur (recursive)
    qidiradi. To'liq yo'l kerak emas — nom yoki pattern yetarli.

    - name_or_pattern: 'report.pdf', '*.docx', 'foto' (qisman nom ham bo'ladi), yoki
      bo'sh ("") — faqat extension bo'yicha qidirish uchun.
    - drive: 'D', 'D:', 'disk D', to'liq papka yo'li, yoki None (barcha disklar).
    - extension: '.pdf', 'pdf', '*.jpg' kabi — faqat shu kengaytmadagi fayllar.
    - search_content: True bo'lsa, matn fayllari ICHIDAGI matn ham qidiriladi.
    - modified_after / modified_before: 'YYYY-MM-DD' formatida sana filtri.
    - min_size / max_size: baytlarda hajm filtri.
    - page / page_size: ko'p natija bo'lganda sahifalab ko'rish uchun.
    """
    # To'liq/aniq yo'l to'g'ridan-to'g'ri berilgan bo'lsa (masalan
    # "D:\Projects\report.pdf"), qidirmasdan darhol tekshiramiz.
    pattern = (name_or_pattern or "").strip()
    if pattern and ("\\" in pattern or "/" in pattern) and len(pattern) > 1 and pattern[1] == ":":
        p = Path(pattern).expanduser()
        if p.exists():
            return str(p.resolve())
        return f"Xato: fayl topilmadi: {pattern}"

    roots = _resolve_search_roots(drive)
    if roots is None:
        available = ", ".join(get_available_drives()) or "hech qanday"
        return f"Xato: '{drive}' disk yoki yo'l topilmadi. Mavjud disklar: {available}"
    if not roots:
        return "Xato: hech qanday disk topilmadi."

    from tools import file_search  # aylanma import'dan qochish uchun shu yerda import qilinadi

    return file_search.search(
        query=pattern,
        roots=roots,
        extension=extension,
        search_content=search_content,
        modified_after=modified_after,
        modified_before=modified_before,
        min_size=min_size,
        max_size=max_size,
        max_results=max_results,
        page=page,
        page_size=page_size,
        user_id=user_id,
    )


def list_drives() -> str:
    drives = get_available_drives()
    if not drives:
        return "Hech qanday disk topilmadi."
    return "Mavjud disklar: " + ", ".join(drives)


def delete_file(path: str) -> str:
    p = Path(path).expanduser()
    if not p.exists():
        return f"Xato: fayl topilmadi: {path}"
    if p.is_dir():
        return f"Xato: bu papka, delete_folder ishlating: {path}"
    p.unlink()
    return f"O'chirildi: {path}"


def get_file_info(path: str, max_scan_items: int = 20000) -> str:
    p = Path(path).expanduser()
    if not p.exists():
        return f"Xato: topilmadi: {path}"

    modified = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(p.stat().st_mtime))

    if p.is_file():
        size = p.stat().st_size
        return (
            f"📄 {p.name}\n"
            f"Yo'l: {p}\n"
            f"Hajmi: {_format_size(size)} ({size} bayt)\n"
            f"Oxirgi o'zgartirilgan: {modified}"
        )

    file_count = 0
    dir_count = 0
    total_size = 0
    truncated = False
    scanned = 0
    for item in p.rglob("*"):
        scanned += 1
        if scanned > max_scan_items:
            truncated = True
            break
        try:
            if item.is_dir():
                dir_count += 1
            else:
                file_count += 1
                total_size += item.stat().st_size
        except OSError:
            continue

    result = (
        f"📁 {p.name}\n"
        f"Yo'l: {p}\n"
        f"Ichida: {file_count} fayl, {dir_count} papka\n"
        f"Umumiy hajmi: {_format_size(total_size)}\n"
        f"Oxirgi o'zgartirilgan: {modified}"
    )
    if truncated:
        result += f"\n(Diqqat: {max_scan_items} dan ko'p element bor, hisob to'liq bo'lmasligi mumkin)"
    return result


def prepare_send(path: str) -> str:
    p = Path(path).expanduser()
    if not p.exists():
        return f"Xato: fayl topilmadi: {path}"
    if p.is_dir():
        return f"Xato: bu papka, alohida fayl tanlang: {path}"
    size = p.stat().st_size
    if size > MAX_TELEGRAM_FILE_BYTES:
        return (
            f"Xato: fayl juda katta ({_format_size(size)}), Telegram orqali "
            f"yuborib bo'lmaydi (limit ~49MB): {path}"
        )
    return str(p.resolve())


def delete_folder(path: str) -> str:
    import shutil

    p = Path(path).expanduser()
    if not p.exists():
        return f"Xato: papka topilmadi: {path}"
    shutil.rmtree(p)
    return f"Papka o'chirildi: {path}"
