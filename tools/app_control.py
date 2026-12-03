"""
Dasturlarni ochish/yopish, kompyuterni boshqarish (Windows uchun optimallashtirilgan).
"""
import os
import subprocess
import psutil


def open_app(app_name_or_path: str) -> str:
    try:
        os.startfile(app_name_or_path)  # noqa: (Windows-only, xato bo'lsa quyida ushlanadi)
        return f"Ochildi: {app_name_or_path}"
    except (AttributeError, FileNotFoundError, OSError):
        try:
            subprocess.Popen(["start", "", app_name_or_path], shell=True)
            return f"Ochishga urinildi: {app_name_or_path}"
        except Exception as e:
            return f"Xato: dasturni ochib bo'lmadi ({app_name_or_path}): {e}"


def close_app(process_name: str, force: bool = True) -> str:
    """Nom bo'yicha jarayonlarni yopadi. Avval unumli (terminate),
    3 soniyada o'chmasa force=True bo'lsa kill qiladi."""
    closed, waiting = [], []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            if process_name.lower().replace(".exe", "") in (proc.info["name"] or "").lower().replace(".exe", ""):
                proc.terminate()
                waiting.append(proc)
                closed.append(f"{proc.info['name']} (PID {proc.info['pid']})")
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    if not closed:
        return f"'{process_name}' nomli ishlayotgan jarayon topilmadi."
    if force and waiting:
        _gone, alive = psutil.wait_procs(waiting, timeout=3)
        for p in alive:
            try:
                p.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
    return "Yopildi: " + ", ".join(closed)


def list_running_apps() -> str:
    names = set()
    for proc in psutil.process_iter(["name"]):
        try:
            n = proc.info["name"]
            if n:
                names.add(n)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return "\n".join(sorted(names))


def shutdown_system() -> str:
    subprocess.Popen(["shutdown", "/s", "/t", "5"])
    return "Kompyuter 5 soniyadan so'ng o'chadi."


def restart_system() -> str:
    subprocess.Popen(["shutdown", "/r", "/t", "5"])
    return "Kompyuter 5 soniyadan so'ng qayta yuklanadi."
