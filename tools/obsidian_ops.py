"""
Obsidian Vault integratsiyasi.

Mavjud AI agent tizimiga (API/LLM/orchestrator/tool_registry) qo'shimcha
capability sifatida qo'shiladi - mavjud provider, API key yoki chat logic'ga
tegmaydi. Barcha operatsiyalar faqat `OBSIDIAN_VAULT_PATH` (.env) ichida,
faqat .md fayllar bilan ishlaydi va path traversal / symlink orqali vault
tashqarisiga chiqishga yo'l qo'ymaydi.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path

from core.config import config

logger = logging.getLogger(__name__)

ALLOWED_EXTENSION = ".md"


class VaultError(Exception):
    """Vault konfiguratsiyasi yoki xavfsizlik bilan bog'liq xatolar uchun."""


# ---------------------------------------------------------------------------
# Vault konfiguratsiyasi va xavfsiz yo'l aniqlash
# ---------------------------------------------------------------------------

def _get_vault_root() -> Path:
    raw = config.obsidian_vault_path
    if not raw:
        raise VaultError(
            "Obsidian Vault yo'li sozlanmagan. .env faylida OBSIDIAN_VAULT_PATH "
            "ni to'ldiring (masalan: OBSIDIAN_VAULT_PATH=C:\\Users\\...\\ObsidianVault)."
        )
    root = Path(raw).expanduser()
    if not root.exists():
        raise VaultError(f"Obsidian Vault topilmadi: {raw}")
    if not root.is_dir():
        raise VaultError(f"OBSIDIAN_VAULT_PATH papka emas: {raw}")
    return root


def _safe_resolve(relative_path: str, must_have_md_extension: bool = True) -> Path:
    """`relative_path`ni Vault ichidagi haqiqiy (real, symlink'siz) yo'lga
    aylantiradi va Vault chegarasidan chiqmasligini tekshiradi.

    Path traversal ('..'), absolute path va symlink orqali Vault tashqarisiga
    chiqishning barchasi shu yerda bloklanadi.
    """
    if relative_path is None or str(relative_path).strip() == "":
        raise VaultError("Fayl yo'li bo'sh bo'lishi mumkin emas.")

    relative_path = str(relative_path).strip().replace("\\", "/")

    vault_root = _get_vault_root()
    vault_real = vault_root.resolve()

    candidate = Path(relative_path)
    if candidate.is_absolute():
        raise VaultError("Absolute yo'llarga ruxsat yo'q - faqat Vault ichidagi nisbiy yo'l bering.")

    if ".." in candidate.parts:
        raise VaultError(f"Xavfsizlik: path traversal aniqlandi va rad etildi: {relative_path}")

    if must_have_md_extension and candidate.suffix.lower() != ALLOWED_EXTENSION:
        candidate = candidate.with_suffix(ALLOWED_EXTENSION)

    full_path = (vault_root / candidate)

    # Symlink orqali chiqishni ham tekshirish uchun mavjud bo'lsa resolve
    # qilamiz; mavjud bo'lmasa (masalan yangi fayl yaratilayotgan bo'lsa)
    # eng yaqin mavjud ota-papkani resolve qilib, undan keyingi qismni
    # qo'shamiz - shunda ham symlink jamlanmasligini tekshiramiz.
    if full_path.exists():
        real = full_path.resolve()
    else:
        existing = full_path.parent
        remainder = [full_path.name]
        while not existing.exists():
            remainder.insert(0, existing.name)
            existing = existing.parent
        real = existing.resolve().joinpath(*remainder)

    try:
        real.relative_to(vault_real)
    except ValueError:
        raise VaultError(
            f"Xavfsizlik: bu yo'l Vault chegarasidan tashqariga chiqadi: {relative_path}"
        )

    return full_path


def _log(operation: str, file_path: str, success: bool, error: str = ""):
    if success:
        logger.info("Obsidian %s: %s -> OK", operation, file_path)
    else:
        logger.warning("Obsidian %s: %s -> XATO: %s", operation, file_path, error)


# ---------------------------------------------------------------------------
# Frontmatter / metadata
# ---------------------------------------------------------------------------

_FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n?", re.DOTALL)


def _parse_frontmatter(content: str) -> tuple[dict, str]:
    match = _FRONTMATTER_RE.match(content)
    if not match:
        return {}, content
    raw = match.group(1)
    body = content[match.end():]
    meta: dict = {}
    current_list_key = None
    for line in raw.splitlines():
        if line.startswith("- ") and current_list_key:
            meta.setdefault(current_list_key, []).append(line[2:].strip())
            continue
        if ":" in line:
            key, _, value = line.partition(":")
            key = key.strip()
            value = value.strip()
            if value == "":
                current_list_key = key
                meta[key] = []
            else:
                current_list_key = None
                meta[key] = value
    return meta, body


def _render_frontmatter(meta: dict) -> str:
    lines = ["---"]
    for key, value in meta.items():
        if isinstance(value, (list, tuple)):
            lines.append(f"{key}:")
            for item in value:
                lines.append(f"  - {item}")
        else:
            lines.append(f"{key}: {value}")
    lines.append("---\n")
    return "\n".join(lines)


def _build_note_content(title: str | None, content: str, frontmatter: dict | None) -> str:
    meta = {
        "title": title or "",
        "created": datetime.now().strftime("%Y-%m-%d"),
    }
    if not title:
        meta.pop("title")
    if frontmatter:
        # Foydalanuvchi/agent bergan metadata ustuvor bo'ladi.
        meta.update(frontmatter)
    body = content or ""
    if title and not body.lstrip().startswith("#"):
        body = f"# {title}\n\n{body}"
    return _render_frontmatter(meta) + "\n" + body.strip() + "\n"


# ---------------------------------------------------------------------------
# Wikilink yordamchilari
# ---------------------------------------------------------------------------

_WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")


def extract_wikilinks(content: str) -> list[str]:
    return list(dict.fromkeys(m.strip() for m in _WIKILINK_RE.findall(content)))


# ---------------------------------------------------------------------------
# Asosiy operatsiyalar
# ---------------------------------------------------------------------------

def read_note(relative_path: str) -> str:
    try:
        path = _safe_resolve(relative_path)
    except VaultError as e:
        _log("read_note", relative_path, False, str(e))
        return f"Xato: {e}"

    if not path.exists():
        _log("read_note", relative_path, False, "topilmadi")
        return f"Xato: note topilmadi: {relative_path}"
    if not path.is_file():
        _log("read_note", relative_path, False, "fayl emas")
        return f"Xato: bu fayl emas: {relative_path}"

    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        _log("read_note", relative_path, False, str(e))
        return f"Xato: faylni o'qib bo'lmadi ({e})."

    meta, body = _parse_frontmatter(raw)
    _log("read_note", relative_path, True)
    result = f"Fayl: {path.relative_to(_get_vault_root())}\n"
    if meta:
        result += f"Metadata: {meta}\n"
    result += f"Wikilinklar: {extract_wikilinks(body)}\n\n---\n\n{body.strip()}"
    return result


def create_note(
    relative_path: str,
    content: str = "",
    title: str | None = None,
    frontmatter: dict | None = None,
    overwrite: bool = False,
) -> str:
    try:
        path = _safe_resolve(relative_path)
    except VaultError as e:
        _log("create_note", relative_path, False, str(e))
        return f"Xato: {e}"

    if path.exists() and not overwrite:
        _log("create_note", relative_path, False, "mavjud, overwrite=False")
        return (
            f"Xato: note allaqachon mavjud: {relative_path}. "
            "Ustidan yozish uchun overwrite=true bering, yoki update_note ishlating."
        )

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        full_content = _build_note_content(title, content, frontmatter)
        path.write_text(full_content, encoding="utf-8")
    except OSError as e:
        _log("create_note", relative_path, False, str(e))
        return f"Xato: note yaratib bo'lmadi ({e})."

    _log("create_note", relative_path, True)
    return f"✅ Note yaratildi: {path.relative_to(_get_vault_root())}"


def update_note(relative_path: str, content: str, mode: str = "append") -> str:
    if mode not in ("append", "prepend", "replace"):
        return f"Xato: noto'g'ri mode: {mode} (append/prepend/replace bo'lishi kerak)"

    try:
        path = _safe_resolve(relative_path)
    except VaultError as e:
        _log("update_note", relative_path, False, str(e))
        return f"Xato: {e}"

    if not path.exists():
        _log("update_note", relative_path, False, "topilmadi")
        return f"Xato: note topilmadi: {relative_path}. Avval create_note bilan yarating."

    try:
        existing = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        _log("update_note", relative_path, False, str(e))
        return f"Xato: faylni o'qib bo'lmadi ({e})."

    meta, body = _parse_frontmatter(existing)
    frontmatter_raw = existing[: len(existing) - len(body)]

    if mode == "append":
        new_body = body.rstrip("\n") + "\n\n" + content.strip() + "\n"
    elif mode == "prepend":
        new_body = content.strip() + "\n\n" + body.lstrip("\n")
    else:  # replace
        new_body = content.strip() + "\n"

    try:
        path.write_text(frontmatter_raw + new_body, encoding="utf-8")
    except OSError as e:
        _log("update_note", relative_path, False, str(e))
        return f"Xato: faylni yangilab bo'lmadi ({e})."

    _log("update_note", relative_path, True)
    return f"✅ Note yangilandi ({mode}): {path.relative_to(_get_vault_root())}"


def delete_note(relative_path: str) -> str:
    """Note'ni o'chiradi. Bu XAVFLI operatsiya - orchestrator darajasida
    (config.yaml -> dangerous_tools) confirmation talab qilinishi kerak,
    xuddi delete_file/delete_folder kabi."""
    try:
        path = _safe_resolve(relative_path)
    except VaultError as e:
        _log("delete_note", relative_path, False, str(e))
        return f"Xato: {e}"

    if not path.exists():
        _log("delete_note", relative_path, False, "topilmadi")
        return f"Xato: note topilmadi: {relative_path}"
    if not path.is_file():
        _log("delete_note", relative_path, False, "fayl emas")
        return f"Xato: bu fayl emas: {relative_path}"

    try:
        path.unlink()
    except OSError as e:
        _log("delete_note", relative_path, False, str(e))
        return f"Xato: note o'chirilmadi ({e})."

    _log("delete_note", relative_path, True)
    return f"✅ Note o'chirildi: {relative_path}"


def list_notes(folder: str = "", extension: str = ALLOWED_EXTENSION, recursive: bool = True) -> str:
    try:
        vault_root = _get_vault_root()
        base = _safe_resolve(folder, must_have_md_extension=False) if folder else vault_root
    except VaultError as e:
        _log("list_notes", folder, False, str(e))
        return f"Xato: {e}"

    if not base.exists():
        _log("list_notes", folder, False, "papka topilmadi")
        return f"Xato: papka topilmadi: {folder or '.'}"
    if not base.is_dir():
        _log("list_notes", folder, False, "papka emas")
        return f"Xato: bu papka emas: {folder}"

    ext = extension if extension.startswith(".") else f".{extension}"
    pattern = f"**/*{ext}" if recursive else f"*{ext}"
    files = sorted(base.glob(pattern))

    if not files:
        _log("list_notes", folder, True)
        return f"'{folder or '.'}' papkasida {ext} fayllar topilmadi."

    vault_root = _get_vault_root()
    lines = [str(f.relative_to(vault_root)) for f in files if f.is_file()]
    _log("list_notes", folder, True)
    return f"Topilgan fayllar ({len(lines)}):\n" + "\n".join(lines)


def search_notes(query: str, search_content: bool = True, tag: str | None = None) -> str:
    if not query and not tag:
        return "Xato: qidiruv uchun 'query' yoki 'tag' berilishi kerak."

    try:
        vault_root = _get_vault_root()
    except VaultError as e:
        _log("search_notes", query, False, str(e))
        return f"Xato: {e}"

    query_lower = (query or "").lower()
    results = []

    for path in vault_root.rglob(f"*{ALLOWED_EXTENSION}"):
        if not path.is_file():
            continue
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        meta, body = _parse_frontmatter(raw)
        rel_path = str(path.relative_to(vault_root))
        title = str(meta.get("title", path.stem))
        tags = meta.get("tags", [])
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",")]

        if tag:
            if tag.lower() not in [t.lower() for t in tags]:
                continue

        matched_snippet = None
        if query:
            haystack_name = path.stem.lower()
            haystack_title = title.lower()
            wikilinks = [w.lower() for w in extract_wikilinks(body)]

            if query_lower in haystack_name or query_lower in haystack_title:
                matched_snippet = title
            elif query_lower in wikilinks:
                matched_snippet = f"[[{query}]] ga wikilink bor"
            elif search_content and query_lower in body.lower():
                idx = body.lower().find(query_lower)
                start = max(0, idx - 40)
                end = min(len(body), idx + len(query) + 40)
                matched_snippet = "..." + body[start:end].replace("\n", " ").strip() + "..."

            if matched_snippet is None:
                continue
        else:
            matched_snippet = title

        results.append(f"- {rel_path} ({title}): {matched_snippet}")

    _log("search_notes", query or f"tag:{tag}", True)
    if not results:
        return f"'{query or tag}' bo'yicha hech narsa topilmadi."
    return f"Topildi ({len(results)}):\n" + "\n".join(results[:30])


def create_daily_note(content: str = "", date: str | None = None) -> str:
    day = date or datetime.now().strftime("%Y-%m-%d")
    folder = config.obsidian_daily_notes_folder
    relative_path = f"{folder}/{day}.md" if folder else f"{day}.md"

    try:
        path = _safe_resolve(relative_path)
    except VaultError as e:
        _log("create_daily_note", relative_path, False, str(e))
        return f"Xato: {e}"

    if path.exists():
        _log("create_daily_note", relative_path, True)
        return read_note(relative_path.replace(ALLOWED_EXTENSION, ""))

    return create_note(
        relative_path,
        content=content,
        title=day,
        frontmatter={"tags": ["daily-note"]},
    )
