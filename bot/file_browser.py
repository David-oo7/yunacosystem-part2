"""
Telegram orqali papkalarda yurish va fayl yuborish (file_browser).

Buyruqlar (faqat egasi uchun):
  /pwd                - hozirgi papka
  /ls [sahifa]        - papka ichini raqamlab ko'rsatish
  /cd <nom|raqam|..>  - papkaga kirish / orqaga qaytish
  /cd                 - Ish stoli (faqat ish stolidagi fayllar)
  /get <nom|raqam>    - faylni Telegram orqali yuborish
  /find <so'z>        - hozirgi papka ichidan nom bo'yicha qidirish

Xavfsizlik (rejaning 3-bosqichi):
  - faqat FILE_OWNER_ID (berilmasa ALLOWED_USER_IDS) egasi javob oladi;
  - faqat FILE_ROOTS ichidagi papkalar ochiladi; yo'l `resolve()` qilinadi,
    shuning uchun ".." yoki symlink orqali tashqariga chiqib bo'lmaydi;
  - sirli fayllar (.env, *.pem, *.key, id_rsa, credentials.json, .ssh/...)
    hech qachon yuborilmaydi;
  - 49 MB dan katta fayl yuborilmaydi (Telegram Bot API chegarasi);
  - har bir /get urinishi memory/file_browser.log ga yoziladi.

Router tartibi: `register(app)` matn handler'idan OLDIN chaqiriladi, aks holda
buyruqlar LLM router'iga tushib ketadi.
"""
from __future__ import annotations

import logging
import math
import os
import time
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes

from core.config import config

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
TRANSFER_LOG = BASE_DIR / "memory" / "file_browser.log"

# Telegram Bot API orqali bot 50 MB gacha fayl yubora oladi - chegarani
# biroz pastroq qo'yamiz (rejada ~49 MB).
MAX_FILE_BYTES = 49 * 1024 * 1024
PAGE_SIZE = 40
MAX_FIND_RESULTS = 40
MAX_FIND_DEPTH = 6

# Sirli fayllar: nomi, prefiksi yoki kengaytmasi bo'yicha.
_BLOCKED_NAMES = {
    ".env",
    ".netrc",
    ".pgpass",
    "credentials.json",
    "client_secret.json",
    "service_account.json",
    "secrets.json",
    "security.json",
    "auth.json",
    "tokens.json",
    "token.json",
    "ntuser.dat",
}
_BLOCKED_PREFIXES = (
    ".env",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "credentials",
    "passwords",
    "parollar",
)
_BLOCKED_SUFFIXES = {
    ".session",
    ".pem",
    ".key",
    ".pfx",
    ".p12",
    ".keystore",
    ".jks",
    ".kdbx",
    ".ppk",
    ".ovpn",
}
_BLOCKED_DIRS = {".ssh", ".gnupg", ".aws", ".azure", ".git"}

# user_id -> {"cwd": Path, "entries": list[Path]} (oxirgi /ls yoki /find natijasi)
_STATE: dict[int, dict] = {}
_ROOTS_CACHE: list[Path] | None = None


# --------------------------------------------------------------------------
# Egasi va ruxsat etilgan papkalar
# --------------------------------------------------------------------------


def owner_allowed(user_id: int) -> bool:
    """Faqat egasi ishlata oladi (rejaning 3.1-bandi)."""
    if config.file_owner_id:
        return user_id == config.file_owner_id
    return user_id in config.allowed_user_ids


def _default_root_candidates() -> list[Path]:
    home = Path.home()
    return [
        home / "Desktop",
        home / "OneDrive" / "Desktop",
        home / "Documents",
        home / "OneDrive" / "Documents",
        home / "Downloads",
        home / "OneDrive" / "Downloads",
    ]


def desktop_dir() -> Path | None:
    """Ish stoli papkasini qaytaradi (yo'q bo'lsa None)."""
    home = Path.home()
    # OneDrive Desktop birinchi tekshiriladi - Windows ko'p hollarda shuni
    # ishlatadi; u yo'q bo'lsa oddiy Desktop olinadi.
    candidates = [home / "OneDrive" / "Desktop", home / "Desktop"]
    candidates += [r for r in configured_roots() if r.name.lower() == "desktop"]
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved.is_dir():
            return resolved
    return None


def _desktop_keyboard() -> InlineKeyboardMarkup:
    """Faqat ish stolini ko'rsatadigan tugma."""
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("🖥 Ish stoli", callback_data="fb_desktop")]]
    )


def configured_roots(force: bool = False) -> list[Path]:
    """Oq ro'yxatdagi papkalar (FILE_ROOTS yoki standart papkalar)."""
    global _ROOTS_CACHE
    if _ROOTS_CACHE is not None and not force:
        return list(_ROOTS_CACHE)

    raw = config.file_roots
    if raw:
        candidates = [Path(os.path.expandvars(p)).expanduser() for p in raw]
    else:
        candidates = _default_root_candidates()

    roots: list[Path] = []
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved.is_dir() and resolved not in roots:
            roots.append(resolved)

    if not roots:
        # Sozlama buzuq bo'lsa ham tizim ildizini ochib qo'ymaymiz - faqat
        # foydalanuvchining uy papkasi.
        try:
            roots = [Path.home().resolve()]
        except OSError:
            roots = []

    _ROOTS_CACHE = roots
    return list(roots)


def root_of(path: Path) -> Path | None:
    """Yo'l qaysi oq ro'yxat papkasiga tegishli ekanini qaytaradi."""
    for root in configured_roots():
        try:
            path.relative_to(root)
            return root
        except ValueError:
            continue
    return None


def resolve_any(raw: str, base: Path | None = None) -> Path | None:
    """Foydalanuvchi yozgan yo'lni cheklovsiz resolve qiladi (/cd uchun).

    `..` va symlink'lar `resolve()` bilan yechiladi; natija diskdagi
    istalgan papka bo'lishi mumkin.
    """
    raw = (raw or "").strip().strip('"')
    if not raw:
        return None
    path = Path(os.path.expandvars(raw)).expanduser()
    if not path.is_absolute():
        path = (base or Path.cwd()) / path
    try:
        return path.resolve()
    except OSError:
        return None


def resolve_in_roots(raw: str, base: Path | None = None) -> Path | None:
    """Foydalanuvchi yozgan yo'lni oq ro'yxat ichida resolve qiladi.

    `..` va symlink'lar `resolve()` bilan yechiladi; natija ruxsat etilgan
    papkalardan tashqarida bo'lsa None qaytadi (rejaning 3.2-bandi).
    """
    resolved = resolve_any(raw, base)
    if resolved is None:
        return None
    return resolved if root_of(resolved) is not None else None


def is_blocked(path: Path) -> bool:
    """Sirli fayl/papka mi? (rejaning 3.3-bandi)."""
    name = path.name.lower()
    if name in _BLOCKED_NAMES or name.startswith(_BLOCKED_PREFIXES):
        return True
    if path.suffix.lower() in _BLOCKED_SUFFIXES:
        return True
    return any(part.lower() in _BLOCKED_DIRS for part in path.parts)


def log_transfer(user_id: int, path: Path | str, result: str, size: int = 0) -> None:
    """Har bir /get urinishini (rad etilganlari ham) jurnalga yozadi (3.5)."""
    line = (
        f"{time.strftime('%Y-%m-%d %H:%M:%S')} user={user_id} "
        f"size={size} result={result} file={path}\n"
    )
    try:
        TRANSFER_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(TRANSFER_LOG, "a", encoding="utf-8") as f:
            f.write(line)
    except OSError as exc:
        logger.warning("file_browser.log ga yozib bo'lmadi: %s", exc)
    logger.info("file_browser: %s", line.strip())


# --------------------------------------------------------------------------
# Ko'rinish uchun yordamchilar
# --------------------------------------------------------------------------


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


def _cwd(user_id: int) -> Path:
    state = _STATE.setdefault(user_id, {})
    cwd = state.get("cwd")
    # /cd bilan istalgan papkaga kirilgan bo'lsa, shu papka saqlanadi.
    if isinstance(cwd, Path) and cwd.is_dir():
        return cwd
    roots = configured_roots()
    cwd = roots[0] if roots else Path.home()
    state["cwd"] = cwd
    return cwd


def _set_cwd(user_id: int, cwd: Path) -> None:
    state = _STATE.setdefault(user_id, {})
    state["cwd"] = cwd
    state["entries"] = []


def _entries(directory: Path) -> list[Path]:
    items: list[Path] = []
    for entry in directory.iterdir():
        try:
            entry.is_dir()
        except OSError:
            continue
        items.append(entry)
    items.sort(key=lambda p: (not _safe_is_dir(p), p.name.lower()))
    return items


def _safe_is_dir(path: Path) -> bool:
    try:
        return path.is_dir()
    except OSError:
        return False


def _display_path(path: Path) -> str:
    root = root_of(path)
    if root is None:
        return str(path)
    try:
        rel = path.relative_to(root)
    except ValueError:
        return str(path)
    return f"/{rel.as_posix()}" if rel.parts else "/"


def _entry_label(index: int, entry: Path) -> str:
    name = entry.name if len(entry.name) <= 60 else entry.name[:57] + "..."
    if _safe_is_dir(entry):
        icon = "🔒" if is_blocked(entry) else "📁"
        return f"{index}. {icon} {name}/"
    icon = "🔒" if is_blocked(entry) else "📄"
    try:
        size = human_size(entry.stat().st_size)
    except OSError:
        size = "?"
    return f"{index}. {icon} {name}  ({size})"


def format_listing(cwd: Path, entries: list[Path], page: int = 1) -> str:
    """`/ls` javobi: raqamlangan ro'yxat + sahifalash."""
    pages = max(1, math.ceil(len(entries) / PAGE_SIZE))
    page = max(1, min(page, pages))
    start = (page - 1) * PAGE_SIZE
    lines = [f"📂 {cwd}", f"Ildiz: {root_of(cwd) or '-'}", ""]
    if not entries:
        lines.append("(papka bo'sh)")
    else:
        for index, entry in enumerate(entries[start:start + PAGE_SIZE], start + 1):
            lines.append(_entry_label(index, entry))
        lines.append("")
        lines.append(f"Sahifa {page}/{pages}")
    if pages > 1:
        nav = []
        if page > 1:
            nav.append(f"/ls {page - 1}")
        if page < pages:
            nav.append(f"/ls {page + 1}")
        if nav:
            lines.append("Sahifa: " + " · ".join(nav))
    lines.append(
        "Kirish: /cd <raqam|nom> · Yuborish: /get <raqam|nom>\n"
        "Yuqoriga: /cd .. · Ish stoli: 🖥 tugmasi"
    )
    return "\n".join(lines)


def _number_from_state(user_id: int, raw: str) -> Path | None:
    if not raw.isdigit():
        return None
    entries = _STATE.get(user_id, {}).get("entries") or []
    index = int(raw)
    if 1 <= index <= len(entries):
        return entries[index - 1]
    return None


# --------------------------------------------------------------------------
# Buyruqlar
# --------------------------------------------------------------------------


async def pwd_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not owner_allowed(user_id):
        return
    cwd = _cwd(user_id)
    await update.message.reply_text(
        f"📂 {cwd}\nIldiz: {root_of(cwd) or '-'}", parse_mode=None
    )


async def ls_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not owner_allowed(user_id):
        return
    page = 1
    args = context.args or []
    if args and args[0].isdigit():
        page = max(1, int(args[0]))
    cwd = _cwd(user_id)
    try:
        entries = _entries(cwd)
    except OSError as exc:
        await update.message.reply_text(f"⚠️ Papkani o'qib bo'lmadi: {exc}", parse_mode=None)
        return
    _STATE.setdefault(user_id, {})["entries"] = entries
    await update.message.reply_text(format_listing(cwd, entries, page), parse_mode=None)


async def cd_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not owner_allowed(user_id):
        return
    cwd = _cwd(user_id)
    raw = " ".join(context.args or []).strip()

    if not raw:
        # Argument yo'q - Ish stoliga o'tamiz (topilmasa - ildiz papka).
        roots = configured_roots()
        target = desktop_dir() or root_of(cwd) or (roots[0] if roots else Path.home())
        if not target.is_dir():
            await update.message.reply_text("⚠️ Ish stoli topilmadi.", parse_mode=None)
            return
        _set_cwd(user_id, target)
        try:
            entries = _entries(target)
        except OSError as exc:
            await update.message.reply_text(f"⚠️ {exc}", parse_mode=None)
            return
        _STATE[user_id]["entries"] = entries
        await update.message.reply_text(
            format_listing(target, entries, 1),
            parse_mode=None,
            reply_markup=_desktop_keyboard(),
        )
        return

    # /cd har qanday papkaga kiradi (FILE_ROOTS cheklovi yo'q).
    target = _number_from_state(user_id, raw) or resolve_any(raw, base=cwd)
    if target is None:
        await update.message.reply_text(
            "❌ Yo'lni tushunmadim. Masalan: /cd .. yoki /cd C:\\Users",
            parse_mode=None,
        )
        return
    if is_blocked(target):
        await update.message.reply_text("🔒 Bu papka maxfiy - ochilmaydi.", parse_mode=None)
        return
    if not target.exists():
        await update.message.reply_text("❌ Bunday papka topilmadi.", parse_mode=None)
        return
    if not target.is_dir():
        await update.message.reply_text(
            "📄 Bu fayl, papka emas. Yuborish uchun: /get " + (raw or target.name),
            parse_mode=None,
        )
        return

    _set_cwd(user_id, target)
    try:
        entries = _entries(target)
    except OSError as exc:
        await update.message.reply_text(f"⚠️ Papkani o'qib bo'lmadi: {exc}", parse_mode=None)
        return
    _STATE[user_id]["entries"] = entries
    await update.message.reply_text(
        format_listing(target, entries, 1),
        parse_mode=None,
        reply_markup=_desktop_keyboard(),
    )


async def browser_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Tugmalar: 🖥 Ish stoli - faqat ish stolidagi fayllarni ko'rsatadi."""
    query = update.callback_query
    user_id = query.from_user.id
    if not owner_allowed(user_id):
        await query.answer("Ruxsat yo'q.", show_alert=True)
        return
    if query.data != "fb_desktop":
        await query.answer()
        return
    desktop = desktop_dir()
    if desktop is None:
        await query.answer("Ish stoli papkasi topilmadi.", show_alert=True)
        return
    _set_cwd(user_id, desktop)
    try:
        entries = _entries(desktop)
    except OSError as exc:
        await query.answer(f"Papkani o'qib bo'lmadi: {exc}", show_alert=True)
        return
    _STATE[user_id]["entries"] = entries
    await query.answer()
    await query.edit_message_text(
        format_listing(desktop, entries, 1),
        parse_mode=None,
        reply_markup=_desktop_keyboard(),
    )


async def get_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not owner_allowed(user_id):
        return
    raw = " ".join(context.args or []).strip()
    if not raw:
        await update.message.reply_text(
            "Ishlatish: /get <raqam|nom>. Avval /ls bilan ro'yxatni ko'ring.",
            parse_mode=None,
        )
        return

    cwd = _cwd(user_id)
    target = _number_from_state(user_id, raw) or resolve_in_roots(raw, base=cwd)
    if target is None:
        log_transfer(user_id, raw, "denied_outside_roots")
        await update.message.reply_text(
            "❌ Ruxsat yo'q: bu fayl ochiq papkalar ichida emas.", parse_mode=None
        )
        return
    if is_blocked(target):
        log_transfer(user_id, target, "denied_secret")
        await update.message.reply_text(
            "🔒 Maxfiy fayl (.env, kalitlar, sessiyalar) yuborilmaydi.", parse_mode=None
        )
        return
    if not target.exists():
        log_transfer(user_id, target, "missing")
        await update.message.reply_text("❌ Fayl topilmadi.", parse_mode=None)
        return
    if target.is_dir():
        log_transfer(user_id, target, "denied_directory")
        await update.message.reply_text(
            "📁 Bu papka. Ichini ko'rish uchun /cd, ro'yxat uchun /ls.", parse_mode=None
        )
        return

    try:
        size = target.stat().st_size
    except OSError as exc:
        log_transfer(user_id, target, "stat_error")
        await update.message.reply_text(f"⚠️ Fayl hajmini o'qib bo'lmadi: {exc}", parse_mode=None)
        return
    if size > MAX_FILE_BYTES:
        log_transfer(user_id, target, "denied_too_large", size)
        await update.message.reply_text(
            f"⚠️ Fayl juda katta: {human_size(size)}. "
            f"Telegram orqali {human_size(MAX_FILE_BYTES)} gacha yuboriladi.",
            parse_mode=None,
        )
        return

    log_transfer(user_id, target, "sent", size)
    try:
        with open(target, "rb") as f:
            await update.message.reply_document(
                document=f,
                filename=target.name,
                caption=f"📄 {target.name} ({human_size(size)})",
            )
    except Exception as exc:  # noqa: BLE001 - foydalanuvchiga sabab ko'rsatamiz
        logger.warning("Faylni yuborishda xato (%s): %s", target, exc)
        await update.message.reply_text(f"⚠️ Faylni yuborib bo'lmadi: {exc}", parse_mode=None)


async def find_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not owner_allowed(user_id):
        return
    term = " ".join(context.args or []).strip().lower()
    if not term:
        await update.message.reply_text(
            "Ishlatish: /find <so'z> - hozirgi papka ichidan nom bo'yicha qidiradi.",
            parse_mode=None,
        )
        return

    base = _cwd(user_id)
    results: list[Path] = []
    full = False
    for dirpath, dirnames, filenames in os.walk(base):
        if full:
            break
        current = Path(dirpath)
        try:
            depth = len(current.relative_to(base).parts)
        except ValueError:
            depth = 0
        if depth >= MAX_FIND_DEPTH:
            dirnames[:] = []
        dirnames[:] = sorted(
            d for d in dirnames if d.lower() not in _BLOCKED_DIRS
        )
        for name in dirnames + sorted(filenames):
            if term in name.lower():
                results.append(current / name)
                if len(results) >= MAX_FIND_RESULTS:
                    full = True
                    break

    _STATE.setdefault(user_id, {})["entries"] = results
    if not results:
        await update.message.reply_text(
            f"🔎 «{term}» bo'yicha hech narsa topilmadi.\nPapka: {base}", parse_mode=None
        )
        return

    lines = [f"🔎 «{term}» bo'yicha natijalar ({len(results)}):", f"Papka: {base}", ""]
    for index, entry in enumerate(results, 1):
        try:
            rel = entry.relative_to(base)
        except ValueError:
            rel = entry
        name = rel.as_posix()
        if len(name) > 70:
            name = "..." + name[-67:]
        icon = "📁" if _safe_is_dir(entry) else "📄"
        lines.append(f"{index}. {icon} {name}")
    if full:
        lines.append(f"\n(ko'pi bilan {MAX_FIND_RESULTS} ta natija ko'rsatildi)")
    lines.append("\nYuborish: /get <raqam>")
    await update.message.reply_text("\n".join(lines), parse_mode=None)


def register(app) -> None:
    """Buyruqlarni botga qo'shadi. Matn handler'idan OLDIN chaqirilishi kerak."""
    app.add_handler(CommandHandler("pwd", pwd_command))
    app.add_handler(CommandHandler("ls", ls_command))
    app.add_handler(CommandHandler("cd", cd_command))
    app.add_handler(CallbackQueryHandler(browser_callback, pattern=r"^fb_"))
    app.add_handler(CommandHandler("get", get_command))
    app.add_handler(CommandHandler("find", find_command))
