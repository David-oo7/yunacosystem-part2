"""Dasturchilar uchun lokal Git, test, kod qidiruvi va dev-server vositalari."""
from __future__ import annotations

import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from tools import code_index, dev_common as dc

# Barcha ichki subprocess timeoutlari outer tool_timeout_seconds (90s) ichida
# tugashi kerak - aks holda natija LLM'ga yetmaydi.
_MAX_TIMEOUT = 80
_DEV_SERVERS: dict[str, dict] = {}


def _root(path: str) -> Path:
    return dc.root_of(path)


def _run(args: list[str], cwd: Path, timeout: int = 45, limit: int = 8000) -> str:
    return dc.run_cmd(args, cwd, timeout=min(int(timeout), _MAX_TIMEOUT), limit=limit)


def git_status(project_path: str) -> str:
    """Branch, o'zgargan fayllar va remote holatini ko'rsatadi."""
    return _run(["git", "status", "--short", "--branch"], _root(project_path), limit=2000)


def git_diff(project_path: str, path: str = "", staged: bool = False,
             context_lines: int = 2, max_chars: int = 2500) -> str:
    """Commit qilinmagan patch preview'ni qisqa ko'rsatadi (token-tejamkor)."""
    root = _root(project_path)
    context = max(0, min(int(context_lines), 10))
    flag = f"-U{context}"
    cached = ["--cached"] if staged else []
    summary = _run(["git", "diff", "--stat", *cached], root, limit=800)
    detail_args = ["git", "diff", "--no-ext-diff", flag, *cached]
    if path:
        detail_args += ["--", path]
    details = _run(detail_args, root, limit=max(300, min(int(max_chars), 4000)))
    return f"{summary}\n\n--- PATCH ---\n{details}"


def git_log(project_path: str, limit: int = 10) -> str:
    return _run(["git", "log", f"-n{max(1, min(int(limit), 30))}", "--oneline", "--decorate"],
                _root(project_path), limit=1200)


# ---- Test freymvorklarini avtomatik aniqlash --------------------------------

_FRAMEWORK_COMMANDS: dict[str, list[str]] = {
    "pytest": [sys.executable, "-m", "pytest", "-q"],
    "unittest": [sys.executable, "-m", "unittest", "discover", "-v"],
    "jest": ["npx", "jest"],
    "vitest": ["npx", "vitest", "run"],
    "npm": ["npm", "test", "--silent"],
    "go": ["go", "test", "./..."],
    "cargo": ["cargo", "test"],
    "dotnet": ["dotnet", "test", "--nologo"],
    "maven": ["mvn", "-q", "test"],
    "gradle": ["gradle", "test"],
}


def _detect_framework(root: Path) -> str:
    """Loyiha fayllaridan test freymvorkini aniqlaydi (Python - JS - Go - Rust - .NET)."""
    if (root / "pytest.ini").exists() or (root / "conftest.py").exists():
        return "pytest"
    package_json = root / "package.json"
    if package_json.exists():
        text = dc.read_text(package_json).lower()
        if "vitest" in text:
            return "vitest"
        if "jest" in text:
            return "jest"
        return "npm"
    if (root / "go.mod").exists():
        return "go"
    if (root / "Cargo.toml").exists():
        return "cargo"
    if (root / "pom.xml").exists():
        return "maven"
    if (root / "build.gradle").exists() or (root / "build.gradle.kts").exists():
        return "gradle"
    if list(root.glob("*.sln")) or list(root.glob("*.csproj")):
        return "dotnet"
    if list(root.glob("test_*.py")) or (root / "tests").is_dir():
        return "pytest"
    return "unittest"


def run_project_tests(project_path: str, framework: str = "auto", target: str = "",
                      keyword: str = "") -> str:
    """Loyiha testlarini cheklangan timeout va qisqa natija bilan ishga tushiradi."""
    root = _root(project_path)
    framework = (framework or "auto").lower()
    if framework == "auto":
        framework = _detect_framework(root)
    if framework not in _FRAMEWORK_COMMANDS:
        return f"Xato: noto'g'ri framework. Boralari: auto, {', '.join(_FRAMEWORK_COMMANDS)}"
    args = list(_FRAMEWORK_COMMANDS[framework])
    keyword = (keyword or "").strip()
    target = (target or "").strip()
    if framework == "pytest":
        if keyword:
            args += ["-k", keyword]
        if target:
            args.append(target)
    elif framework in {"unittest"}:
        if target:
            args = [sys.executable, "-m", "unittest", target.replace(".py", "").replace("/", ".").strip(".")]
    elif framework in {"jest", "vitest"}:
        if keyword:
            args += ["-t", keyword]
        if target:
            args.append(target)
    elif framework == "go" and target:
        args = ["go", "test", target]
    result = _run(args, root, timeout=_MAX_TIMEOUT, limit=2500)
    return f"[{framework}]\n{result}"


# ---- Kod o'qish / qidirish (token-tejamkor) --------------------------------

def search_code(project_path: str, query: str, max_results: int = 8, mode: str = "snippet") -> str:
    """Indeks bo'yicha qidiradi. mode='paths' -> faqat fayl:qator (eng oz token)."""
    return code_index.search_text(project_path, query, mode=mode, max_results=max_results)


def read_code_window(project_path: str, relative_file: str, start_line: int = 1,
                     lines: int = 40) -> str:
    """Faylning faqat kerakli oynasini raqamlangan qilib qaytaradi (butun fayl emas)."""
    try:
        root = _root(project_path)
    except ValueError as exc:
        return f"Xato: {exc}"
    file_path = (root / relative_file).resolve()
    if root not in file_path.parents and file_path != root:
        return "Xato: fayl loyiha papkasi tashqarisida."
    if not file_path.is_file():
        return f"Xato: fayl topilmadi: {relative_file}"
    text = dc.read_text(file_path)
    if not text:
        return "Xato: fayl o'qilmadi yoki juda katta."
    all_lines = text.splitlines()
    start = max(1, min(int(start_line), len(all_lines)))
    count = max(1, min(int(lines), 120))
    chunk = all_lines[start - 1:start - 1 + count]
    body = "\n".join(f"{number}: {line}" for number, line in enumerate(chunk, start))
    return dc.trim(f"{relative_file} ({len(all_lines)} qator, {start}-{start + len(chunk) - 1} ko'rsatilgan)\n{body}", 3000)


def inspect_dependencies(project_path: str) -> str:
    """Dependency manifestlari va pip moslik holatini ko'rsatadi."""
    root = _root(project_path)
    manifests = [path.name for path in (root / "requirements.txt", root / "pyproject.toml", root / "package.json") if path.exists()]
    pip_check = _run([sys.executable, "-m", "pip", "check"], root, timeout=60, limit=1200)
    return f"Topilgan manifestlar: {', '.join(manifests) or 'topilmadi'}\n\nPip tekshiruvi:\n{pip_check}"


def inspect_sqlite_database(db_path: str) -> str:
    """SQLite jadval va ustunlarini o'qiydi; ma'lumot mazmunini ko'rsatmaydi."""
    path = Path(db_path).expanduser().resolve()
    if not path.exists() or not path.is_file():
        return f"Xato: database topilmadi: {db_path}"
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
            lines = [f"SQLite: {path.name}"]
            for table in tables:
                columns = [f"{row[1]} ({row[2]})" for row in conn.execute(f'PRAGMA table_info("{table}")')]
                lines.append(f"- {table}: {', '.join(columns)}")
            return "\n".join(lines)
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return f"Xato: SQLite o'qilmadi: {exc}"


def _port_open(port: int, host: str = "127.0.0.1") -> bool:
    """Port jonlimi - qisqa TCP urinish orqali tekshiriladi."""
    if not port:
        return False
    try:
        with socket.create_connection((host, int(port)), timeout=0.35):
            return True
    except OSError:
        return False


def _kill_tree(process) -> None:
    """Windows'da shell orqali ochilgan bolali jarayonlarni ham yopadi."""
    if sys.platform == "win32":
        dc.run_cmd(["taskkill", "/T", "/F", "/PID", str(process.pid)],
                   Path.cwd(), timeout=20, limit=300)
    else:
        process.terminate()
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        process.kill()


def _tail_errors(text: str, limit: int = 12) -> str:
    """Logdan faqat xato/ogohlantirish qatorlarini qisqartirib oladi."""
    keys = ("error", "exception", "traceback", "failed", "fatal", "critical", "xato")
    picked = [line.strip() for line in text.splitlines() if any(k in line.lower() for k in keys)]
    return "\n".join(picked[-limit:])


def start_dev_server(name: str, command: str, project_path: str, port: int = 0) -> str:
    """Nomlangan fon dev-serverini ishga tushiradi; command confirmation talab qiladi."""
    root = _root(project_path)
    name = (name or "").strip()
    if not name or not command:
        return "Xato: name va command kerak."
    existing = _DEV_SERVERS.get(name)
    if existing and existing["process"].poll() is None:
        return f"'{name}' serveri allaqachon ishlayapti (PID {existing['process'].pid})."
    log_dir = root / ".ai-agent" / "dev-logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{name}.log"
    handle = log_path.open("a", encoding="utf-8")
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    process = subprocess.Popen(
        command, cwd=root, shell=True, stdout=handle, stderr=subprocess.STDOUT,
        text=True, creationflags=flags,
    )
    _DEV_SERVERS[name] = {
        "process": process, "log_path": log_path, "started_at": time.time(),
        "handle": handle, "command": command, "project_path": str(root),
        "port": max(0, int(port or 0)),
    }
    # Birinchi tekshiruv: server darhol o'lib qolsa sababni shu yerda aytamiz
    time.sleep(1.5)
    note = ""
    if process.poll() is not None:
        note = f"\n⚠️ Server {process.returncode} exit bilan darhol to'xtadi.\n{_tail_errors(dc.read_text(log_path)) or '(xato satri topilmadi)'}"
    elif port:
        note = f"\nPort {port} hozircha ochilmadi (sekin ochilishi mumkin)" if not _port_open(port) else f"\nPort {port} jonli."
    return f"✅ '{name}' serveri ishga tushdi (PID {process.pid}). Log: {log_path.name}{note}"


def list_dev_servers() -> str:
    """Dev-serverlar holati: jonlilik, port, uptime va oxirgi xato satri."""
    if not _DEV_SERVERS:
        return "Bu agent ishga tushganidan beri dev-server yo'q."
    lines = []
    for name, info in _DEV_SERVERS.items():
        process = info["process"]
        alive = process.poll() is None
        port = info.get("port") or 0
        if alive:
            uptime = int(time.time() - info["started_at"])
            health = f"jonli {uptime}s"
            if port:
                health += ", port {} {}".format(port, "OCHIQ" if _port_open(port) else "YOQ")
        else:
            health = f"TO'XTAGAN (exit {process.returncode})"
            errors = _tail_errors(dc.read_text(info["log_path"]), 4)
            if errors:
                health += f" | oxirgi xato: {errors.splitlines()[-1][:120]}"
        lines.append(f"- {name}: {health}, PID {process.pid}, log: {info['log_path'].name}")
    return "Dev-serverlar:\n" + "\n".join(lines)


def read_dev_server_log(name: str, lines: int = 40, pattern: str = "") -> str:
    """Dev-server logini o'qiydi; pattern berilsa faqat mos qatorlar (oz token)."""
    info = _DEV_SERVERS.get((name or "").strip())
    if not info:
        return "Xato: bunday dev-server topilmadi."
    try:
        content = info["log_path"].read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return f"Xato: log o'qilmadi: {exc}"
    count = max(1, min(int(lines), 200))
    pattern = (pattern or "").strip().lower()
    if pattern:
        matched = [line for line in content if pattern in line.lower()]
        return dc.trim("\n".join(matched[-count:]) or "(mos qator yo'q)", 2500)
    return dc.trim("\n".join(content[-count:]) or "(log bo'sh)", 2500)


def stop_dev_server(name: str) -> str:
    """Nomlangan dev-serverni to'xtatadi; confirmation talab qiladi."""
    info = _DEV_SERVERS.get((name or "").strip())
    if not info:
        return "Xato: bunday dev-server topilmadi."
    process = info["process"]
    if process.poll() is None:
        _kill_tree(process)
    try:
        info["handle"].close()
    except OSError:
        pass
    return f"✅ '{name}' serveri to'xtatildi."


def restart_dev_server(name: str) -> str:
    """Bu agent ochgan dev-serverni xuddi shu buyruq bilan qayta ishga tushiradi."""
    info = _DEV_SERVERS.get((name or "").strip())
    if not info:
        return "Xato: bunday dev-server topilmadi (avval start_dev_server ishlat)."
    if info["process"].poll() is None:
        _kill_tree(info["process"])
        try:
            info["handle"].close()
        except OSError:
            pass
    return start_dev_server(name, info["command"], info["project_path"], info.get("port", 0))


def dev_server_doctor(name: str = "") -> str:
    """Barcha (yoki bitta) serverni qisqa tekshiradi: jonlilik + port + xatolar."""
    names = [name.strip()] if name and name.strip() else list(_DEV_SERVERS)
    if not names:
        return "Dev-server yo'q."
    report = []
    for item in names:
        info = _DEV_SERVERS.get(item)
        if not info:
            report.append(f"- {item}: topilmadi")
            continue
        alive = info["process"].poll() is None
        port = info.get("port") or 0
        state = "ISHLAYAPTI" if alive else f"TO'XTAGAN (exit {info['process'].returncode})"
        port_state = "" if not port else (f", port {port}: " + ("ochiq" if _port_open(port) else "yopiq"))
        line = f"- {item}: {state}{port_state}"
        if not alive:
            errors = _tail_errors(dc.read_text(info["log_path"]), 8)
            line += f"\n{errors or '(xato satri topilmadi)'}"
        elif port and not _port_open(port):
            line += "\n" + (_tail_errors(dc.read_text(info["log_path"]), 5) or "port hali ochilmagan")
        report.append(line)
    return dc.trim("Dev-server tahlili:\n" + "\n".join(report), 2500)
