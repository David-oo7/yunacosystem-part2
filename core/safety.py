"""
Xavfli amallar uchun tasdiq mexanizmi.
Orchestrator xavfli tool chaqirilganda shu yerga murojaat qiladi;
haqiqiy bajarish faqat foydalanuvchi Telegram tugmasi orqali "Ha" bosgandan keyin sodir bo'ladi.
Tasdiqlar 10 daqiqadan keyin avtomatik eskiradi (eski so'rovlar yig'ilib qolmasligi uchun).
"""
import time
import uuid
from core.config import config

# pending[confirmation_id] = {"user_id": int, "tool_name": str, "arguments": dict, "created": float}
_pending: dict[str, dict] = {}

# Tasdiq so'rovining umri (soniyalarda)
CONFIRMATION_TTL = 600

# Action-based tool'lardagi faqat o'qiydigan (xavfsiz) amallar ro'yxati.
# Core'dan tashqaridagi modullardan o'qiladi - ularni import qilib siklik
# bog'lanish yaratmaslik uchun bu ro'yxat shu yerda ushlab turiladi.
_READONLY_ACTIONS: dict[str, set[str]] = {
    "git_ops": {"branch_list", "show", "remote", "stash_list", "patch_list", "patch_save", "tag_list"},
    # power_ops: holat/reja ko'rish va imkoniyatlarni tekshirish tasdiq so'lamaydi,
    # uyg'onish rejasi/yaratish/o'chirish va quvvat amallari so'raydi.
    "power_ops": {"status", "wake_plan", "wake_capabilities"},
}


def _cleanup_expired():
    """Muddati o'tgan tasdiqlarni o'chiradi."""
    now = time.time()
    expired = [cid for cid, p in _pending.items() if now - p["created"] > CONFIRMATION_TTL]
    for cid in expired:
        _pending.pop(cid, None)


def is_dangerous(tool_name: str, arguments: dict | None = None) -> bool:
    """Tool xavflimi - ba'zi action-based tool'larda faqat yozuvchi amallar.

    Masalan git_ops(action='show') tasdiq talab qilmaydi, lekin
    git_ops(action='commit') talab qiladi. Shu orqali biz xavfsiz
    o'qish amallarini alohida tool sxemalari sifatida yuborishimiz shart emas
    (har bir qo'shimcha sxema - qo'shimcha token).
    """
    if tool_name not in config.dangerous_tools:
        return False
    if arguments is not None:
        safe_actions = _READONLY_ACTIONS.get(tool_name)
        if safe_actions:
            action = str(arguments.get("action", "")).strip().lower()
            if action in safe_actions:
                return False
    return True


def create_pending_confirmation(user_id: int, tool_name: str, arguments: dict) -> str:
    _cleanup_expired()
    confirmation_id = uuid.uuid4().hex[:8]
    _pending[confirmation_id] = {
        "user_id": user_id,
        "tool_name": tool_name,
        "arguments": arguments,
        "created": time.time(),
    }
    return confirmation_id


def pop_pending(confirmation_id: str) -> dict | None:
    _cleanup_expired()
    return _pending.pop(confirmation_id, None)


def peek_pending(confirmation_id: str) -> dict | None:
    _cleanup_expired()
    return _pending.get(confirmation_id)
