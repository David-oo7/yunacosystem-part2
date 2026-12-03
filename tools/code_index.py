"""Loyiha kodini indekslash: fayllar va simbollar SQLite indeksi.

Nima uchun indeks kerak: har safar diskni to'liq aylanish o'rniga kichik
index bazasi ishlatiladi, natija esa LLM'ga juda qisqa ko'rinishda
(`fayl:qator` ro'yxati) beriladi - bu AI tokenlarini kesam tejaydi.
Indeks `<loyiha>/.ai-agent/code_index.db` ichida saqlanadi va mtime/size
bo'yicha inkremental yangilanadi.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from pathlib import Path

from tools import dev_common as dc

# Indeksi eski deb hisoblanadigan vaqt (soniyada) - shundan keyin avto-yangilanadi
AUTO_REFRESH_AGE = 120
# Bitta faylda qidiruv uchun o'qiladigan maksimal qatorlar soni
MAX_SCAN_LINES = 5000

# Til bo'yicha belgi (symbol) ajratib oluvchi regex'lar: (til, [(tur, pattern), ...])
_SYMBOL_PATTERNS: dict[str, list[tuple[str, str]]] = {
    ".py": [("def", r"^\s*(?:async\s+)?def\s+([A-Za-z_]\w*)"),
            ("class", r"^\s*class\s+([A-Za-z_]\w*)")],
    ".js": [("func", r"^\s*(?:export\s+)?(?:async\s+)?function\s*\(?\s*([A-Za-z_$]\w*)"),
            ("class", r"^\s*(?:export\s+)?class\s+([A-Za-z_$]\w*)"),
            ("const", r"^\s*(?:export\s+)?const\s+([A-Za-z_$]\w*)\s*=\s*(?:async\s*)?\(")],
    ".jsx": None,  # .js bilan bir xil (quyi qatorda ko'chiriladi)
    ".ts": None,
    ".tsx": None,
    ".mjs": None,
    ".cjs": None,
    ".go": [("func", r"^func\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)"),
            ("type", r"^(?:type|interface)\s+([A-Za-z_]\w*)")],
    ".rs": [("fn", r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+([A-Za-z_]\w*)"),
            ("type", r"^\s*(?:pub\s+)?(?:struct|enum|trait)\s+([A-Za-z_]\w*)")],
    ".java": [("method", r"^\s*(?:public|private|protected|static)[^\s(]*\s+([A-Za-z_]\w*)\s*\("),
              ("class", r"^\s*(?:public|private)?\s*(?:abstract\s+)?(?:class|interface|enum)\s+([A-Za-z_]\w*)")],
    ".kt": None,
    ".c": [("func", r"^[A-Za-z_][\w\s\*]*\b([A-Za-z_]\w*)\s*\([^;]*$")],
    ".cpp": None,
    ".cs": [("method", r"^\s*(?:public|private|protected|internal)[^\s=]*\s+([A-Za-z_]\w*)\s*\("),
            ("class", r"^\s*(?:public|private|internal)?\s*(?:abstract\s+|sealed\s+)?(?:class|record|interface)\s+([A-Za-z_]\w*)")],
    ".php": [("func", r"^\s*(?:public|private|protected)?\s*function\s+([A-Za-z_]\w*)"),
             ("class", r"^\s*(?:abstract\s+)?class\s+([A-Za-z_]\w*)")],
    ".rb": [("def", r"^\s*def\s+([A-Za-z_]\w*)"), ("class", r"^\s*class\s+([A-Za-z_]\w*)")],
    ".vue": None,
    ".svelte": None,
}
for _alias, _target in ((".jsx", ".js"), (".ts", ".js"), (".tsx", ".js"),
                        (".mjs", ".js"), (".cjs", ".js"), (".kt", ".java"),
                        (".cpp", ".c"), (".hpp", ".c"), (".h", ".c"),
                        (".vue", ".js"), (".svelte", ".js")):
    _SYMBOL_PATTERNS[_alias] = _SYMBOL_PATTERNS[_target]

_COMPILED: dict[str, list[tuple[str, re.Pattern[str]]]] = {
    ext: [(kind, re.compile(pattern)) for kind, pattern in patterns]
    for ext, patterns in _SYMBOL_PATTERNS.items()
    if patterns
}


def _db_file(root: Path) -> Path:
    return root / ".ai-agent" / "code_index.db"


def _connect(root: Path) -> sqlite3.Connection:
    path = _db_file(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS files("
        "path TEXT PRIMARY KEY, lang TEXT, lines INTEGER, size INTEGER, mtime REAL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS symbols("
        "name TEXT, path TEXT, line INTEGER, kind TEXT)"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name)")
    conn.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")
    return conn


def _walk_code_files(root: Path) -> list[Path]:
    files = []
    for file_path in root.rglob("*"):
        if not file_path.is_file() or not dc.is_code_file(file_path):
            continue
        if dc.is_skipped(file_path, root):
            continue
        files.append(file_path)
    return files


def _extract_symbols(text: str, ext: str) -> list[tuple[str, int, str]]:
    """Fayl matnidan (ism, qator, tur) belgilar ro'yxatini ajratadi."""
    patterns = _COMPILED.get(ext.lower(), [])
    if not patterns:
        return []
    found: list[tuple[str, int, str]] = []
    for line_no, line in enumerate(text.splitlines()[:MAX_SCAN_LINES], 1):
        for kind, pattern in patterns:
            match = pattern.search(line)
            if match:
                name = match.group(1)
                if name and len(name) > 1:
                    found.append((name, line_no, kind))
                break
        if len(found) >= 200:
            break
    return found


def build_index(project_path: str) -> str:
    """Indeksni inkremental yangilaydi; juda qisqa hisobot qaytaradi."""
    try:
        root = dc.root_of(project_path)
    except ValueError as exc:
        return f"Xato: {exc}"
    started = time.time()
    conn = _connect(root)
    try:
        known = {row[0]: (row[1], row[2]) for row in conn.execute("SELECT path, size, mtime FROM files")}
        current = {dc.rel(p, root): p for p in _walk_code_files(root)}
        added = updated = removed = 0

        for path_str, file_path in current.items():
            previous = known.get(path_str)
            try:
                stat = file_path.stat()
            except OSError:
                continue
            fingerprint = (stat.st_size, round(stat.st_mtime, 3))
            if previous == fingerprint:
                continue
            text = dc.read_text(file_path)
            conn.execute("DELETE FROM symbols WHERE path=?", (path_str,))
            for name, line, kind in _extract_symbols(text, file_path.suffix):
                conn.execute("INSERT INTO symbols VALUES(?,?,?,?)", (name, path_str, line, kind))
            conn.execute(
                "INSERT OR REPLACE INTO files VALUES(?,?,?,?,?)",
                (path_str, file_path.suffix.lower(), text.count("\n") + 1 if text else 0,
                 fingerprint[0], fingerprint[1]),
            )
            added += previous is None
            updated += previous is not None

        for path_str in set(known) - set(current):
            conn.execute("DELETE FROM files WHERE path=?", (path_str,))
            conn.execute("DELETE FROM symbols WHERE path=?", (path_str,))
            removed += 1

        conn.execute("INSERT OR REPLACE INTO meta VALUES('built_at', ?)", (str(time.time()),))
        conn.execute("INSERT OR REPLACE INTO meta VALUES('root', ?)", (str(root),))
        conn.commit()
    finally:
        conn.close()
    total = len(current)
    parts = [f"fayllar: {total}"]
    if added:
        parts.append(f"yangi: {added}")
    if updated:
        parts.append(f"yangilangan: {updated}")
    if removed:
        parts.append(f"o'chirilgan: {removed}")
    if not (added or updated or removed):
        parts.append("o'zgarmagan")
    return "📦 Indeks: " + ", ".join(parts) + f", {time.time() - started:.1f}s"


def _index_age(root: Path) -> float:
    conn = _connect(root)
    try:
        row = conn.execute("SELECT value FROM meta WHERE key='built_at'").fetchone()
    finally:
        conn.close()
    if not row:
        return float("inf")
    try:
        return time.time() - float(row[0])
    except (TypeError, ValueError):
        return float("inf")


def _ensure_index(root: Path, refresh: bool) -> None:
    """Indeks yo'q yoki eskirgan bo'lsa - qaytadan quradi."""
    conn = _connect(root)
    try:
        has_files = conn.execute("SELECT 1 FROM files LIMIT 1").fetchone() is not None
    finally:
        conn.close()
    age = _index_age(root)
    if refresh or not has_files or age > AUTO_REFRESH_AGE:
        build_index(str(root))


def index_summary(project_path: str, refresh: bool = False) -> str:
    """Loyihaning qisqa xaritasi: tillar, papkalar, hajm - tree'dan aniq tez."""
    try:
        root = dc.root_of(project_path)
    except ValueError as exc:
        return f"Xato: {exc}"
    _ensure_index(root, refresh)
    conn = _connect(root)
    try:
        rows = conn.execute("SELECT path, lang, lines FROM files").fetchall()
        symbols = conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
    finally:
        conn.close()
    if not rows:
        return "Xato: indeks bo'sh - avval action='build' bilan quring."
    langs: dict[str, list[int]] = {}
    dirs: dict[str, int] = {}
    for path, lang, lines in rows:
        bucket = langs.setdefault(lang or "?", [0, 0])
        bucket[0] += 1
        bucket[1] += lines or 0
        top = path.split("/")[0] if "/" in path else "(root)"
        dirs[top] = dirs.get(top, 0) + 1
    lang_line = ", ".join(
        f"{lang} {v[0]}f/{v[1]}q" for lang, v in
        sorted(langs.items(), key=lambda kv: -kv[1][1])[:8]
    )
    dir_line = ", ".join(f"{d}({n})" for d, n in sorted(dirs.items(), key=lambda kv: -kv[1])[:10])
    biggest = ", ".join(p for p, _, _ in sorted(rows, key=lambda r: -(r[2] or 0))[:5])
    return (
        f"Loyiha: {root.name} | fayllar: {len(rows)}, qatorlar: {sum(r[2] or 0 for r in rows)}, "
        f"simbollar: {symbols}\nTillar: {lang_line}\nPapkalar: {dir_line}\nEng katta: {biggest}"
    )


def find_symbol(project_path: str, name: str, refresh: bool = False) -> str:
    """Funksiya/class nomini indeks bo'yicha topadi (diskni aylantirmaydi)."""
    try:
        root = dc.root_of(project_path)
    except ValueError as exc:
        return f"Xato: {exc}"
    name = (name or "").strip()
    if not name:
        return "Xato: name bo'sh."
    _ensure_index(root, refresh)
    conn = _connect(root)
    try:
        exact = conn.execute(
            "SELECT path, line, kind FROM symbols WHERE name=? ORDER BY path LIMIT 12", (name,)
        ).fetchall()
        rows = exact or conn.execute(
            "SELECT path, line, kind FROM symbols WHERE name LIKE ? ORDER BY name LIMIT 12",
            (f"%{name}%",),
        ).fetchall()
    finally:
        conn.close()
    if not rows:
        return f"Simbol topilmadi: {name} (indeksda yo'q yoki nomi noto'g'ri)"
    head = "" if exact else "Qisman mosliklar:\n"
    return head + "\n".join(f"{path}:{line} [{kind}]" for path, line, kind in rows)


def search_text(project_path: str, query: str, mode: str = "snippet",
                max_results: int = 8, refresh: bool = False) -> str:
    """Matnli qidiruv. mode='paths' -> faqat fayl:qator (eng oz token)."""
    try:
        root = dc.root_of(project_path)
    except ValueError as exc:
        return f"Xato: {exc}"
    query = (query or "").strip()
    if not query:
        return "Xato: qidiruv so'zi bo'sh."
    mode = (mode or "snippet").lower()
    limit = max(1, min(int(max_results), 40))
    needle = query.lower()
    # Indeks mavjud bo'lmasa - bir marta quramiz (keyingi chaqiruvlar tezkor)
    _ensure_index(root, refresh)

    # 1-qadam: indeksda belgi nomi bo'lsa - disk o'qilmaydi (eng tezkor yo'l)
    conn = _connect(root)
    try:
        has_index = conn.execute("SELECT 1 FROM files LIMIT 1").fetchone() is not None
        hits = conn.execute(
            "SELECT path, line, kind FROM symbols WHERE lower(name)=? ORDER BY path LIMIT ?",
            (needle, limit),
        ).fetchall() if has_index else []
    finally:
        conn.close()
    if hits:
        if mode == "paths":
            return "Belgi topildi:\n" + "\n".join(f"{p}:{ln}" for p, ln, _ in hits)
        return "Belgi topildi:\n" + "\n".join(f"{p}:{ln} [{k}]" for p, ln, k in hits)

    # 2-qadam: fayl kontentini ko'rib chiqish (faqat indekslangan fayllar)
    candidates = [root / p for p, in _indexed_paths(root)] or _walk_code_files(root)
    results: list[str] = []
    files_matched = 0
    for file_path in candidates:
        if not file_path.is_file():
            continue
        text = dc.read_text(file_path)
        if not text:
            continue
        lines = text.splitlines()[:MAX_SCAN_LINES]
        local: list[str] = []
        for line_no, line in enumerate(lines, 1):
            if needle in line.lower():
                rel = dc.rel(file_path, root)
                if mode == "paths":
                    local.append(f"{rel}:{line_no}")
                else:
                    start, end = max(0, line_no - 2), min(len(lines), line_no + 1)
                    body = "\n".join(f"{i + 1}: {lines[i]}" for i in range(start, end))
                    local.append(f"{rel}:{line_no}\n{body}")
                break
        if local:
            files_matched += 1
            results.extend(local)
            if len(results) >= limit:
                break
    if not results:
        return "Hech narsa topilmadi."
    header = f"{len(results)} ta moslik ({files_matched} fayl):"
    body = "\n".join(results) if mode == "paths" else "\n\n---\n\n".join(results)
    hint = "" if mode == "paths" else "\n(Ko'proq kerak bo'lsa mode='paths' bilan fayl:qator ro'yxatini oling.)"
    return dc.trim(f"{header}\n{body}{hint}", 2500)


def _indexed_paths(root: Path) -> list[tuple[str]]:
    conn = _connect(root)
    try:
        return conn.execute("SELECT path FROM files ORDER BY path").fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def index_status(project_path: str) -> str:
    """Indeks holati: necha fayl, qachon qurilgan (bir qator)."""
    try:
        root = dc.root_of(project_path)
    except ValueError as exc:
        return f"Xato: {exc}"
    conn = _connect(root)
    try:
        files = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        symbols = conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
    except sqlite3.Error:
        return "Indeks hali qurulmagan - action='build' ishlat."
    finally:
        conn.close()
    age = _index_age(root)
    age_text = "qurulmagan" if age == float("inf") else f"{int(age)}s oldin"
    return json.dumps(
        {"files": files, "symbols": symbols, "built": age_text, "path": str(_db_file(root))},
        ensure_ascii=False,
    )


def run_action(action: str, project_path: str, query: str = "", mode: str = "snippet",
               max_results: int = 8, refresh: bool = False) -> str:
    """code_index tool'ining yagona kirish nuqtasi (sxema tokenlarini tejaydi)."""
    action = (action or "").strip().lower()
    if action == "build":
        return build_index(project_path)
    if action == "status":
        return index_status(project_path)
    if action == "summary":
        return index_summary(project_path, refresh)
    if action == "symbol":
        return find_symbol(project_path, query, refresh)
    if action == "text":
        return search_text(project_path, query, mode, max_results, refresh)
    return "Xato: action build|status|summary|symbol|text bo'lishi kerak."
