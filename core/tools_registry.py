"""
Barcha tool'larning OpenAI-uslubidagi schema ta'riflari va ularni haqiqiy
Python funksiyalarga bog'lovchi dispatch jadvali.
"""
from tools import (
    file_ops, terminal_ops, app_control, screenshot_ops, camera_ops,
    system_ops, window_ops, ui_control, process_ops,
    browser_ops, power_ops, web_search, music_ops,
)
from memory import db as memory_db

# Sxema cloud'da ham kerak: u Windows kutubxonalarini import qilmaydi.
from core.tools_schema import FILE_SEND_TOOLS, TOOLS_SCHEMA  # noqa: F401

def _format_memories(memories: list[dict]) -> str:
    if not memories:
        return "Xotira topilmadi."
    return "\n".join(
        f"#{item['id']} [{item['category']}, muhimlik: {item['importance']}] {item['content']}"
        for item in memories
    )


def _save_memory(arguments: dict) -> str:
    item = memory_db.save_memory(
        arguments["_user_id"], arguments["content"], arguments.get("category", "other"), arguments.get("importance", 3)
    )
    return f"✅ Xotira saqlandi: #{item['id']} [{item['category']}] {item['content']}"


def _search_memories(arguments: dict) -> str:
    memories = memory_db.search_memories(arguments["_user_id"], arguments["query"], limit=10, category=arguments.get("category"))
    return _format_memories(memories)


def _list_memories(arguments: dict) -> str:
    return _format_memories(memory_db.list_memories(arguments["_user_id"], category=arguments.get("category")))


def _delete_memory(arguments: dict) -> str:
    if memory_db.delete_memory(arguments["_user_id"], arguments["memory_id"]):
        return f"✅ Xotira #{arguments['memory_id']} o'chirildi."
    return "Xato: xotira topilmadi yoki sizga tegishli emas."


def _voiceprint_ops():
    """tools.voiceprint_ops'ni kech (lazy) import qiladi: u resemblyzer va
    librosa'ni yuklaydi (ular og'ir), shuning uchun kerak bo'lgandagina."""
    from tools import voiceprint_ops
    return voiceprint_ops

DISPATCH = {
    "read_file": lambda a: file_ops.read_file(a["path"]),
    "write_file": lambda a: file_ops.write_file(a["path"], a["content"]),
    "list_dir": lambda a: file_ops.list_dir(a.get("path", ".")),
    "search_files": lambda a: file_ops.search_files(a["path"], a["pattern"]),
    "find_file": lambda a: file_ops.find_file(
        a.get("name_or_pattern", ""),
        a.get("drive"),
        extension=a.get("extension"),
        search_content=a.get("search_content", False),
        modified_after=a.get("modified_after"),
        modified_before=a.get("modified_before"),
        min_size=a.get("min_size"),
        max_size=a.get("max_size"),
        max_results=a.get("max_results", 100),
        page=a.get("page", 1),
        page_size=a.get("page_size", 50),
        user_id=a.get("_user_id"),
    ),
    "list_drives": lambda a: file_ops.list_drives(),
    "get_file_info": lambda a: file_ops.get_file_info(a["path"]),
    "send_file": lambda a: file_ops.prepare_send(a["path"]),
    "take_and_send_screenshot": lambda a: screenshot_ops.capture_screenshot(),
    "delete_file": lambda a: file_ops.delete_file(a["path"]),
    "delete_folder": lambda a: file_ops.delete_folder(a["path"]),
    "run_terminal_command": lambda a: terminal_ops.run_terminal_command(a["command"]),
    "open_app": lambda a: app_control.open_app(a["app_name_or_path"]),
    "close_app": lambda a: app_control.close_app(a["process_name"]),
    "list_running_apps": lambda a: app_control.list_running_apps(),
    "analyze_screenshot": lambda a: screenshot_ops.analyze_screenshot(
        a.get("prompt", "Ushbu skrinshotda nima ko'rinyapti? Batafsil tushuntir.")
    ),
    "take_camera_photo": lambda a: camera_ops.capture_camera_frame(),
    "analyze_camera": lambda a: camera_ops.analyze_camera(
        a.get("prompt", "Kamerada hozir nima ko'rinyapti? Batafsil tushuntir.")
    ),
    # voiceprint_ops (resemblyzer/librosa) og'ir - kech (lazy) import qilinadi,
    # aks holda har bir jarayon (bot) ishga tushganda 1-2 s kutadi.
    "manage_voice_lock": lambda a: _voiceprint_ops().manage(
        a.get("action", "status"), a.get("threshold")),
    # ---- Tizim monitoring va quvvat ----
    "get_system_stats": lambda a: system_ops.get_system_stats(),
    "cancel_shutdown": lambda a: system_ops.cancel_shutdown(),
    "power_ops": lambda a: power_ops.power_ops(
        a["action"], time=a.get("time", ""), mode=a.get("mode", "daily"),
        delay=a.get("delay", 0),
    ),
    "control_volume": lambda a: system_ops.control_volume(
        a["action"], level=a.get("level", 0)
    ),
    "set_brightness": lambda a: system_ops.set_brightness(a["level"]),
    "get_brightness": lambda a: system_ops.get_brightness(),
    "media_control": lambda a: system_ops.media_control(a["action"]),
    "read_clipboard": lambda a: system_ops.read_clipboard(),
    "write_clipboard": lambda a: system_ops.write_clipboard(a["text"]),
    "show_notification": lambda a: system_ops.show_notification(
        a.get("title", "AI Agent"), a["message"]
    ),
    # ---- Oynalar boshqaruvi ----
    "list_windows": lambda a: window_ops.list_windows(),
    "focus_window": lambda a: window_ops.focus_window(a["title_part"]),
    "window_action": lambda a: window_ops.window_action(a["title_part"], a["action"]),
    # ---- Sichqoncha / klaviatura ----
    "type_text": lambda a: ui_control.type_text(a["text"]),
    "press_key": lambda a: ui_control.press_key(a["key"], times=a.get("times", 1)),
    "press_hotkey": lambda a: ui_control.press_hotkey(a["keys"]),
    "record_screen": lambda a: ui_control.record_screen(
        a.get("duration", 10), fps=a.get("fps", 10)
    ),
    # ---- Jarayonlar ----
    "get_top_processes": lambda a: process_ops.get_top_processes(
        a.get("sort_by", "cpu"), limit=a.get("limit", 15)
    ),
    "get_process_details": lambda a: process_ops.get_process_details(a["name_or_pid"]),
    "kill_process": lambda a: process_ops.kill_process(
        a["name_or_pid"], force=a.get("force", True)
    ),
    # ---- Tarmoq / WiFi ----
    # ---- Brauzer ----
    "open_url": lambda a: browser_ops.open_url(a["url"], browser=a.get("browser", "")),
    # ---- Onlayn qidiruv va musiqa ----
    "web_search": lambda a: web_search.search(
        a["query"],
        engine=a.get("engine", "auto"),
        max_results=a.get("max_results", 6),
        user_id=a.get("_user_id"),
    ),
    "read_url": lambda a: web_search.read_url(
        a["url"], max_chars=a.get("max_chars", 6000)
    ),
    "music_ops": lambda a: music_ops.music_ops(
        a["action"],
        query=a.get("query", ""),
        target=a.get("target", ""),
        source=a.get("source", "youtube"),
        max_results=a.get("max_results", 8),
        user_id=a.get("_user_id"),
    ),
    # ---- Uzoq muddatli xotira ----
    "save_memory": _save_memory,
    "search_memories": _search_memories,
    "list_memories": _list_memories,
    "delete_memory": _delete_memory,
    # ---- Dasturchi vositalari ----
}


# ESKIRTILGAN: telefonni masofadan boshqaruvchi mobile_* tool'lari (mobil
# ilova sinxron Supabase orqali ishlaydi). Telefon
# boshqaruvi endi faqat telefon ichida (mahalliy) ishlaydi.


def execute_tool(name: str, arguments: dict, user_id: int | None = None) -> str:
    fn = DISPATCH.get(name)
    if not fn:
        return f"Xato: noma'lum tool: {name}"
    try:
        # user_id'ni argumentlarga qo'shib beramiz (masalan find_file uchun
        # pagination keshini foydalanuvchi bo'yicha ajratish uchun kerak).
        # Boshqa tool'lar bu qo'shimcha kalitni shunchaki e'tiborsiz qoldiradi.
        call_args = {**arguments, "_user_id": user_id}
        return str(fn(call_args))
    except Exception as e:
        return f"Xato ({name}): {e}"
