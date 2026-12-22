"""Response Engine: tool natijasi, FAQ va kontekstdan yakuniy javob shakllantiradi.

Noma'lum ma'lumot to'qib chiqarilmaydi. Manba (`source`) saqlanadi.
"""
from __future__ import annotations

from dataclasses import dataclass

from core.text_normalize import normalize


@dataclass(frozen=True)
class Response:
    text: str
    source: str = "deterministic"
    tool_name: str = ""
    success: bool = True


def is_error_result(result: str) -> bool:
    text = (result or "").strip().lower()
    return text.startswith("xato") or text.startswith("error")


def from_tool(tool_name: str, result: str, intent: str = "") -> Response:
    """Tool natijasini foydalanuvchiga tayyor javobga aylantiradi."""
    body = (result or "").strip()
    if not body:
        body = "Amal bajarildi, lekin natija bo'sh qaytdi."
    if is_error_result(body):
        return Response(text=body, source="tool_error", tool_name=tool_name, success=False)
    return Response(text=body, source="tool", tool_name=tool_name, success=True)


def unknown_text(lang: str = "uz") -> str:
    if lang == "ru":
        return (
            "Не понял команду. Я работаю по правилам и локальной базе. "
            "Напишите, например: «открой Chrome», «скриншот», «система» или «помощь»."
        )
    if lang == "en":
        return (
            "I did not understand that command. I work with rules and a local database. "
            "Try: «open Chrome», «screenshot», «system status» or «help»."
        )
    return (
        "Bu buyruqni tushunmadim. Men qoidalar va lokal baza asosida ishlayman. "
        "Masalan: «Chrome ni och», «skrinshot ol», «tizim holati», «qo'shiq qo'yib ber ...» "
        "yoki «yordam» deb yozing."
    )


def offline_text(lang: str = "uz") -> str:
    """Kompyuter (laptop agent) ulanmagan payt javobi."""
    if lang == "ru":
        return "Компьютер сейчас не подключён, команда не может выполниться."
    if lang == "en":
        return "The computer is offline now. The command cannot run."
    return "Kompyuter hozir ulanmagan (oflayn). Buyruqni hozir bajara olmayman."


def missing_argument(intent: str, lang: str = "uz") -> str:
    prompts = {
        "find_file": ("Qaysi faylni topishim kerak? Masalan: «D diskdan hisobot.pdf ni top».", "Which file should I find?"),
        "read_file": ("Qaysi faylni o'qishim kerak? Fayl nomi yoki yo'lini yozing.", "Which file should I read?"),
        "send_file": ("Qaysi faylni yuborishim kerak? Fayl nomi yoki yo'lini yozing.", "Which file should I send?"),
        "delete_file": ("Qaysi faylni o'chirishim kerak? Fayl nomi yoki yo'lini yozing.", "Which file should I delete?"),
        "delete_folder": ("Qaysi papkani o'chirishim kerak? Papka yo'lini yozing.", "Which folder should I delete?"),
        "open_url": ("Qaysi saytni ochishim kerak? URL yozing.", "Which site should I open?"),
        "web_search": ("Nima haqida qidiraymi? Masalan: «internetdan ob-havo qidir».", "What should I search for?"),
        "music_search": ("Qaysi qo'shiqni qo'yay? Masalan: «Sevara ni qo'yib ber».", "Which song should I play?"),
        "save_memory": ("Nimani eslab qolishim kerak? Masalan: «esda saqla: ertaga uchrashuv».", "What should I remember?"),
        "close_app": ("Qaysi dasturni yopishim kerak?", "Which app should I close?"),
        "kill_process": ("Qaysi dastur yoki jarayonni yopishim kerak?", "Which process should I kill?"),
        "run_terminal_command": ("Qanday buyruqni bajaray? «terminal: buyruq» shaklida yozing.", "Which command should I run?"),
        "write_clipboard": ("Nimani nusxalab qo'yay?", "What should I copy?"),
    }
    uz, en = prompts.get(intent, ("Buyruq uchun ma'lumot yetishmayapti.", "Missing command parameters."))
    return en if lang == "en" else uz


def follow_up_prompt(intent: str, lang: str = "uz") -> str:
    if lang == "en":
        return "Say the number from the list (for example: 2)."
    if lang == "ru":
        return "Напишите номер из списка (например: 2)."
    return "Ro'yxatdagi raqamni yozing (masalan: 2)."


def normalize_key(text: str) -> str:
    return normalize(text)
