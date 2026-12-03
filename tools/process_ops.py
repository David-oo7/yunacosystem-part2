"""
Jarayonlar (processes) boshqaruvi - "Task Manager" imkoniyatlari:
top jarayonlar (CPU/RAM bo'yicha), batafsil ma'lumot, PID yoki nom
bo'yicha o'chirish (force bilan yoki unumli).
"""
from __future__ import annotations

import psutil


def _fmt_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.0f} GB"


def get_top_processes(sort_by: str = "cpu", limit: int = 15) -> str:
    """
    Eng ko'p resurs iste'mol qilayotgan jarayonlar.
    sort_by: 'cpu' | 'memory' | 'name'
    """
    sort_by = (sort_by or "cpu").strip().lower()
    limit = max(1, min(int(limit), 50))

    # Birinchi chaqiruvda cpu_percent 0 qaytaradi - ishga tushirib keyin o'qiymiz
    procs = []
    for p in psutil.process_iter(["pid", "name"]):
        try:
            p.cpu_percent(interval=None)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    # Qisqa kutish - foizlarga namuna to'planishi uchun
    import time

    time.sleep(0.4)

    for p in psutil.process_iter(["pid", "name", "memory_info"]):
        try:
            cpu = p.cpu_percent(interval=None)
            mem = p.memory_info().rss if p.memory_info() else 0
            name = p.info["name"] or "?"
            if name.lower() in ("system idle process", "system", "registry"):
                continue
            procs.append({"pid": p.pid, "name": name, "cpu": cpu, "mem": mem})
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    if sort_by == "memory":
        procs.sort(key=lambda x: x["mem"], reverse=True)
    elif sort_by == "name":
        procs.sort(key=lambda x: x["name"].lower())
    else:
        procs.sort(key=lambda x: x["cpu"], reverse=True)

    total_mem = psutil.virtual_memory().total
    lines = [f"{'Jarayon':<28} {'PID':<8} {'CPU%':>6} {'RAM':>10} {'RAM%':>6}"]
    lines.append("-" * 62)
    for p in procs[:limit]:
        mem_pct = (p["mem"] / total_mem * 100) if total_mem else 0
        lines.append(
            f"{p['name'][:27]:<28} {p['pid']:<8} {p['cpu']:>6.1f} "
            f"{_fmt_bytes(p['mem']):>10} {mem_pct:>6.1f}"
        )
    return "\n".join(lines)


def get_process_details(name_or_pid: str) -> str:
    """Bir jarayon (yoki shu nomli barcha nusxalar) haqida batafsil ma'lumot."""
    needle = str(name_or_pid).strip()
    if not needle:
        return "Xato: jarayon nomi yoki PID bering."

    targets = []
    for p in psutil.process_iter(["pid", "name"]):
        try:
            if needle.isdigit():
                if p.pid == int(needle):
                    targets.append(p)
            elif needle.lower().replace(".exe", "") in (p.info["name"] or "").lower().replace(".exe", ""):
                targets.append(p)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    if not targets:
        return f"'{name_or_pid}' nomli jarayon topilmadi."

    lines = []
    for p in targets[:10]:
        try:
            with p.oneshot():
                mem = p.memory_info()
                cpu = p.cpu_percent(interval=0.1)
                create_time = p.create_time()
                import datetime

                started = datetime.datetime.fromtimestamp(create_time).strftime("%H:%M:%S")
                exe = p.exe() if hasattr(p, "exe") else "?"
                lines.append(
                    f"{p.name()} (PID {p.pid})\n"
                    f"  CPU: {cpu:.1f}% | RAM: {_fmt_bytes(mem.rss)}\n"
                    f"  Ishga tushgan: {started} | Holat: {p.status()}\n"
                    f"  Yo'l: {exe}\n"
                    f"  Threadlar: {p.num_threads() if hasattr(p, 'num_threads') else '?'}"
                )
        except (psutil.NoSuchProcess, psutil.AccessDenied) as e:
            lines.append(f"PID {p.pid}: ma'lumot olishda ruxsat yo'q ({e.__class__.__name__})")
    return "\n\n".join(lines)


def kill_process(name_or_pid: str, force: bool = True) -> str:
    """
    Jarayonni o'chirish (kill). XAVFLI amal - tasdiq so'raladi.
    name_or_pid: PID raqami yoki jarayon nomi ('chrome', 'chrome.exe').
    force=True bo'lsa darhol o'chiradi (kill), aks holda unumli (terminate).
    """
    needle = str(name_or_pid).strip()
    if not needle:
        return "Xato: jarayon nomi yoki PID bering."

    # O'zimizni o'chirmaslik uchun himoya
    me = psutil.Process()
    if needle.isdigit() and int(needle) in (me.pid, me.ppid() if me.ppid() else -1):
        return "Xato: agentning o'z jarayonini o'chirishga ruxsat yo'q."

    killed = []
    errors = []
    for p in psutil.process_iter(["pid", "name"]):
        try:
            match = (
                (needle.isdigit() and p.pid == int(needle))
                or needle.lower().replace(".exe", "") in (p.info["name"] or "").lower().replace(".exe", "")
            )
            if not match:
                continue
            if p.pid in (me.pid, me.ppid() if me.ppid() else -1):
                continue
            if force:
                p.kill()
            else:
                p.terminate()
            killed.append(f"{p.info['name']} (PID {p.pid})")
        except psutil.NoSuchProcess:
            continue
        except psutil.AccessDenied:
            errors.append(f"{p.info['name']} (PID {p.pid}) - ruxsat yo'q (admin kerak bo'lishi mumkin)")
        except Exception as e:
            errors.append(f"PID {p.pid}: {e}")

    if not killed and not errors:
        return f"'{name_or_pid}' nomli ishlayotgan jarayon topilmadi."

    parts = []
    if killed:
        parts.append("✅ O'chirildi: " + ", ".join(killed))
    if errors:
        parts.append("⚠️ Muammo: " + "; ".join(errors))
    return "\n".join(parts)
