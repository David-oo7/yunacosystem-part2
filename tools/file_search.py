"""
Global file search engine: laptopdagi barcha mavjud disklar (yoki berilgan
aniq disk/papka) bo'ylab fayllarni chuqur (recursive) qidiradi.

READ-ONLY: bu modul hech qanday faylni o'chirmaydi, ko'chirmaydi, nomini
o'zgartirmaydi yoki ustidan yozmaydi — faqat o'qiydi va metadata qaytaradi.

Qo'llab-quvvatlaydi:
- fayl nomi bo'yicha qidirish (to'liq yoki qisman, case-insensitive)
- glob pattern ("*.pdf", "report_*.docx")
- kengaytma bo'yicha filtr (extension)
- fayl matni ichidan qidirish (search_content, faqat matn fayllar uchun)
- o'zgartirilgan sana oralig'i (modified_after / modified_before)
- hajm oralig'i (min_size / max_size)
- pagination (page / page_size)
- permission error, symlink/junction recursion va boshqa xatolarni
  dastur to'xtamasdan skip qilish
- bir xil faylning bir necha marta chiqmasligi (dedup)
- vaqt byudjeti (time_budget_seconds) — juda katta disklarda cheksiz
  osilib qolmaslik uchun
"""
from __future__ import annotations

import fnmatch
import os
import time
from pathlib import Path

from tools.file_ops import _format_size, get_available_drives

# Kontent qidirish faqat shu kengaytmalardagi fayllarda ishlaydi (binary
# fayllarni majburan text sifatida o'qimaslik uchun).
TEXT_EXTENSIONS = {
    ".txt", ".py", ".js", ".jsx", ".ts", ".tsx", ".json", ".csv", ".md",
    ".xml", ".html", ".htm", ".yaml", ".yml", ".ini", ".cfg", ".conf",
    ".log", ".css", ".java", ".c", ".cpp", ".h", ".hpp", ".sql", ".sh",
    ".bat", ".ps1", ".kt", ".gradle", ".env",
}

# Media kategoriyalari — foydalanuvchi "rasmlarimni top", "videolarimni top",
# "qo'shiqlarimni top", "ovozli xabarlarimni top" kabi so'raganda, extension
# parametriga aynan kengaytma emas, shu kategoriya nomini berish kifoya.
IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff", ".tif",
    ".svg", ".heic", ".heif", ".ico",
}
VIDEO_EXTENSIONS = {
    ".mp4", ".avi", ".mkv", ".mov", ".wmv", ".flv", ".webm", ".m4v",
    ".3gp", ".mpg", ".mpeg",
}
# Musiqa/qo'shiqlar uchun odatiy audio formatlar.
AUDIO_EXTENSIONS = {
    ".mp3", ".wav", ".m4a", ".flac", ".aac", ".wma", ".opus", ".mid", ".midi",
}
# Telegram va boshqa messenjerlardagi ovozli xabarlar odatda shu formatlarda saqlanadi.
VOICE_EXTENSIONS = {".ogg", ".oga", ".opus", ".amr", ".m4a", ".wav"}

CATEGORY_ALIASES: dict[str, set[str]] = {
    "rasm": IMAGE_EXTENSIONS, "rasmlar": IMAGE_EXTENSIONS, "rasim": IMAGE_EXTENSIONS,
    "surat": IMAGE_EXTENSIONS, "suratlar": IMAGE_EXTENSIONS, "foto": IMAGE_EXTENSIONS,
    "fotolar": IMAGE_EXTENSIONS, "image": IMAGE_EXTENSIONS, "images": IMAGE_EXTENSIONS,
    "photo": IMAGE_EXTENSIONS, "photos": IMAGE_EXTENSIONS, "picture": IMAGE_EXTENSIONS,
    "pictures": IMAGE_EXTENSIONS,

    "video": VIDEO_EXTENSIONS, "videolar": VIDEO_EXTENSIONS, "videos": VIDEO_EXTENSIONS,
    "klip": VIDEO_EXTENSIONS, "kliplar": VIDEO_EXTENSIONS,

    "audio": AUDIO_EXTENSIONS, "audios": AUDIO_EXTENSIONS, "qoshiq": AUDIO_EXTENSIONS,
    "qo'shiq": AUDIO_EXTENSIONS, "qoshiqlar": AUDIO_EXTENSIONS, "qo'shiqlar": AUDIO_EXTENSIONS,
    "musiqa": AUDIO_EXTENSIONS, "musika": AUDIO_EXTENSIONS, "music": AUDIO_EXTENSIONS,
    "mp3": AUDIO_EXTENSIONS, "qushiq": AUDIO_EXTENSIONS, "qoshiqlarim": AUDIO_EXTENSIONS,

    "ovozli_xabar": VOICE_EXTENSIONS, "ovozli_xabarlar": VOICE_EXTENSIONS,
    "ovozli": VOICE_EXTENSIONS, "voice": VOICE_EXTENSIONS, "voice_message": VOICE_EXTENSIONS,
    "voice_messages": VOICE_EXTENSIONS, "ovoz": VOICE_EXTENSIONS,
}

MAX_CONTENT_SCAN_BYTES = 2 * 1024 * 1024  # 2MB dan katta faylni matn sifatida skanerlamaymiz
DEFAULT_TIME_BUDGET_SECONDS = 25.0
HARD_CAP_MATCHES = 2000  # bitta qidiruvda xotirada saqlanadigan natijalar chegarasi
_CACHE_TTL_SECONDS = 300  # pagination uchun natijalarni necha soniya keshda saqlash

_isjunction = getattr(os.path, "isjunction", lambda p: False)  # Python 3.12+ da mavjud

# search_key -> {"matches": [...], "ts": float, "truncated": bool}
_cache: dict[str, dict] = {}


def _cache_key(user_id, roots, query, ext_set, search_content,
               modified_after, modified_before, min_size, max_size) -> str:
    roots_key = "|".join(sorted(str(r) for r in roots))
    ext_key = ",".join(sorted(ext_set)) if ext_set else ""
    return "|".join(str(x) for x in (
        user_id, roots_key, (query or "").lower(), ext_key,
        search_content, modified_after, modified_before, min_size, max_size,
    ))


def _parse_date(s: str | None) -> float | None:
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d.%m.%Y"):
        try:
            return time.mktime(time.strptime(s, fmt))
        except ValueError:
            continue
    return None


def _normalize_extensions(ext: str | None) -> set[str] | None:
    """
    'extension' parametrini fayl kengaytmalari to'plamiga aylantiradi:
    - '.pdf', 'pdf', '*.pdf' -> {'.pdf'}
    - 'jpg,png,gif' -> {'.jpg', '.png', '.gif'} (vergul bilan bir nechta kengaytma)
    - 'rasm' / 'video' / 'qoshiq' / 'ovozli' kabi kategoriya nomi -> shu
      kategoriyaga tegishli barcha kengaytmalar (rasmlar, videolar,
      qo'shiqlar/musiqa, ovozli xabarlar).
    """
    if not ext or not ext.strip():
        return None
    raw = ext.strip().lower()

    alias = CATEGORY_ALIASES.get(raw)
    if alias:
        return set(alias)

    parts = [p.strip().lstrip("*") for p in raw.split(",") if p.strip()]
    result: set[str] = set()
    for p in parts:
        alias = CATEGORY_ALIASES.get(p)
        if alias:
            result |= alias
            continue
        if not p.startswith("."):
            p = "." + p
        result.add(p)
    return result or None


def _name_matches(filename: str, query: str) -> bool:
    if not query:
        return True
    if "*" in query or "?" in query:
        return fnmatch.fnmatch(filename.lower(), query.lower())
    return query.lower() in filename.lower()


def _content_matches(path: Path, query: str) -> bool:
    if not query:
        return False
    try:
        if path.stat().st_size > MAX_CONTENT_SCAN_BYTES:
            return False
        text = path.read_text(encoding="utf-8", errors="ignore")
        return query.lower() in text.lower()
    except (OSError, UnicodeDecodeError, PermissionError):
        return False


def search(
    query: str = "",
    roots: list[Path] | None = None,
    extension: str | None = None,
    search_content: bool = False,
    modified_after: str | None = None,
    modified_before: str | None = None,
    min_size: int | None = None,
    max_size: int | None = None,
    max_results: int = 100,
    page: int = 1,
    page_size: int = 50,
    user_id=None,
    time_budget_seconds: float = DEFAULT_TIME_BUDGET_SECONDS,
) -> str:
    """
    `roots` bo'ylab (masalan barcha disklar yoki bitta papka) chuqur qidiradi
    va natijani sahifalab (pagination) matn ko'rinishida qaytaradi.
    """
    if not roots:
        return "Xato: qidiriladigan disk/papka topilmadi."

    extension_set = _normalize_extensions(extension)
    after_ts = _parse_date(modified_after)
    before_ts = _parse_date(modified_before)
    page = max(1, page)
    page_size = max(1, min(page_size, 200))
    max_results = max(1, min(max_results, HARD_CAP_MATCHES))

    key = _cache_key(user_id, roots, query, extension_set, search_content,
                      modified_after, modified_before, min_size, max_size)
    cached = _cache.get(key)

    if cached and (time.time() - cached["ts"]) < _CACHE_TTL_SECONDS and page > 1:
        matches, truncated = cached["matches"], cached["truncated"]
    else:
        matches, truncated = _run_scan(
            roots, query, extension_set, search_content, after_ts, before_ts,
            min_size, max_size, max_results, time_budget_seconds,
        )
        _cache[key] = {"matches": matches, "ts": time.time(), "truncated": truncated}

    total = len(matches)
    if total == 0:
        return "Hech narsa topilmadi."

    start = (page - 1) * page_size
    if start >= total:
        last_page = (total - 1) // page_size + 1
        return f"Bu sahifada natija yo'q (jami {total} ta natija, {last_page} sahifa mavjud)."

    page_items = matches[start:start + page_size]
    header = f"Topildi: {total} ta natija"
    if truncated:
        header += f" (chegara — {max_results} tagacha hisoblandi, ko'proq bo'lishi mumkin)"
    header += f" — {page}-sahifa:\n"

    lines = [header]
    for i, m in enumerate(page_items, start=start + 1):
        lines.append(
            f"{i}. {m['name']}\n"
            f"   {m['path']}\n"
            f"   Hajmi: {_format_size(m['size'])} | O'zgartirilgan: {m['modified']}"
        )

    remaining = total - (start + len(page_items))
    if remaining > 0:
        lines.append(
            f"\nYana {remaining} ta natija bor. Keyingi sahifani ko'rish uchun "
            f"page={page + 1} bilan qayta so'ra."
        )
    return "\n".join(lines)


def _run_scan(roots, query, extension_set, search_content, after_ts, before_ts,
              min_size, max_size, max_results, time_budget_seconds):
    matches: list[dict] = []
    seen: set[str] = set()
    visited_real_dirs: set[str] = set()
    start_time = time.time()
    truncated = False

    for root in roots:
        if truncated:
            break
        for dirpath, dirnames, filenames in os.walk(
            str(root), topdown=True, onerror=lambda e: None
        ):
            if time.time() - start_time > time_budget_seconds:
                truncated = True
                break
            if len(matches) >= max_results:
                truncated = True
                break

            try:
                real_dir = os.path.normcase(os.path.realpath(dirpath))
            except OSError:
                real_dir = os.path.normcase(dirpath)
            if real_dir in visited_real_dirs:
                # Symlink/junction orqali allaqachon ko'rilgan papkaga qaytish —
                # cheksiz recursionni oldini olish uchun bu shoxni kesamiz.
                dirnames[:] = []
                continue
            visited_real_dirs.add(real_dir)

            pruned_dirs = []
            for d in dirnames:
                full = os.path.join(dirpath, d)
                try:
                    if os.path.islink(full) or _isjunction(full):
                        target = os.path.normcase(os.path.realpath(full))
                        if target in visited_real_dirs or target == real_dir:
                            continue
                except OSError:
                    continue
                pruned_dirs.append(d)
            dirnames[:] = pruned_dirs

            for fname in filenames:
                if len(matches) >= max_results:
                    truncated = True
                    break

                fpath = Path(dirpath) / fname
                suffix = fpath.suffix.lower()

                if extension_set and suffix not in extension_set:
                    continue

                if search_content:
                    if suffix not in TEXT_EXTENSIONS:
                        continue
                    if query and not (_name_matches(fname, query) or _content_matches(fpath, query)):
                        continue
                else:
                    if query and not _name_matches(fname, query):
                        continue

                try:
                    st = fpath.stat()
                except OSError:
                    continue

                if min_size is not None and st.st_size < min_size:
                    continue
                if max_size is not None and st.st_size > max_size:
                    continue
                if after_ts is not None and st.st_mtime < after_ts:
                    continue
                if before_ts is not None and st.st_mtime > before_ts:
                    continue

                try:
                    real_file = os.path.normcase(os.path.realpath(str(fpath)))
                except OSError:
                    real_file = os.path.normcase(str(fpath))
                if real_file in seen:
                    continue
                seen.add(real_file)

                matches.append({
                    "name": fname,
                    "path": str(fpath),
                    "ext": suffix,
                    "size": st.st_size,
                    "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)),
                })

    return matches, truncated
