"""
Userbot menejeri: akkaunt ulash/uzish, sessiyani bazadan olish va javob yo'li.

Telethon o'z event loop'ini talab qiladi, bot esa python-telegram-bot loop'ida
ishlaydi. Shuning uchun userbot alohida DAEMON thread'da, o'z loop'i bilan
yashaydi; tashqi kod unga `run_coroutine_threadsafe` orqali murojaat qiladi.
Shu tufayli botning asosiy loop'i bloklanmaydi.
"""
import asyncio
import logging
import os
import random
import re
import threading
import time
from collections import deque

from core.config import config
from providers.base import looks_like_error_reply
from userbot import chat_state, store
from userbot.local_reply import engine as local_engine
from userbot.local_reply import state as local_state
from userbot.logic import (
    INTRO_TEXT,
    pause_seconds,
    scrub_secrets,
    should_reply,
    split_reply,
    with_intro,
)
from userbot.rules import USERBOT_RULES, detect_alerts, report_text

logger = logging.getLogger(__name__)

# Qoidalar `userbot/rules.py` da (YUNA_QOIDALARI.txt asosida).
SYSTEM_PROMPT = USERBOT_RULES

# Bir chatdan bir xil sabab bilan hisobot 10 daqiqada bir martadan ko'p ketmasin.
REPORT_COOLDOWN = 600

# Ketma-ket lokal javoblar shu soniyada bir martadan ko'p ogohlantirmaydi.
LOCAL_ALERT_AFTER_DEFAULT = 10
LOCAL_ALERT_COOLDOWN_DEFAULT = 3600

# Kontaktga javobdan oldin kutish (soniya): egasi ulgurib yozishi uchun.
REPLY_DELAY_SECONDS_DEFAULT = 180
_pending_tokens: dict[int, int] = {}


def reply_delay_seconds() -> float:
    raw = os.getenv("USERBOT_REPLY_DELAY_SECONDS", "").strip()
    try:
        return max(0.0, float(raw or REPLY_DELAY_SECONDS_DEFAULT))
    except ValueError:
        return float(REPLY_DELAY_SECONDS_DEFAULT)


async def _wait_before_reply(account_id: int, peer_id: int, token: int) -> bool:
    """Kontaktga javobdan oldin kutadi.

    False -> egasi shu chatda yozdi yoki yangi xabar keldi; javob berilmaydi.
    """
    delay = reply_delay_seconds()
    if delay > 0:
        await asyncio.sleep(delay)
    if _pending_tokens.get(peer_id) != token:
        return False
    fresh = store.get_chat_state(account_id, peer_id)
    if time.time() < float(fresh.get("paused_until") or 0):
        logger.info(
            "Userbot: egasi javob yozdi, kontaktga javob berilmadi (peer=%s)",
            peer_id,
        )
        return False
    return True

_state = {
    "thread": None,
    "loop": None,
    "client": None,
    "login_client": None,
    "login_phone": "",
    "phone_code_hash": "",
    "owner": 0,
    "account_id": 0,
    "monitor": None,
    "fails": 0,
    "started_at": None,
}
_guard = threading.RLock()
_notifier = None
_recent_sent: dict[tuple[int, str], float] = {}
_reports: dict[tuple[int, tuple[str, ...]], float] = {}
_local_streak = 0
_local_alert_at = 0.0


class UserbotError(Exception):
    """Foydalanuvchiga ko'rsatish mumkin bo'lgan xato."""


class PasswordNeeded(UserbotError):
    """Akkauntda 2 bosqichli parol bor - parol so'ralishi kerak."""


# ---- Thread / loop boshqaruvi ----

def _loop_main(loop: asyncio.AbstractEventLoop):
    asyncio.set_event_loop(loop)
    loop.run_forever()


def _ensure_loop() -> asyncio.AbstractEventLoop:
    with _guard:
        thread = _state["thread"]
        if thread is not None and thread.is_alive() and _state["loop"] is not None:
            return _state["loop"]
        loop = asyncio.new_event_loop()
        thread = threading.Thread(target=_loop_main, args=(loop,), name="userbot", daemon=True)
        _state["loop"] = loop
        _state["thread"] = thread
        thread.start()
        return loop


def _call(coro, timeout: float = 120):
    loop = _ensure_loop()
    future = asyncio.run_coroutine_threadsafe(coro, loop)
    return future.result(timeout)


# ---- Konfiguratsiya ----

def api_configured() -> bool:
    return bool(config.tg_api_id and config.tg_api_hash)


def configured_error() -> str:
    if not api_configured():
        return (
            "⚠️ TG_API_ID va TG_API_HASH sozlanmagan.\n"
            "Ularni https://my.telegram.org -> API development tools dan oling va "
            ".env fayliga yozing, so'ng botni qayta ishga tushiring."
        )
    return ""


def set_notifier(fn):
    """fn(owner_tg_id, text) - ulanish uzilganda egasiga xabar yuboradi."""
    global _notifier
    _notifier = fn


def _notify(owner: int, text: str) -> bool:
    """Egasiga xabar yuboradi. True -> yuborishga urinildi (va'da uchun)."""
    if not _notifier:
        return False
    try:
        _notifier(owner, text)
        return True
    except Exception:
        logger.warning("Userbot ogohlantirishini yuborib bo'lmadi")
        return False


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "").strip() or default)
    except (TypeError, ValueError):
        return default


def _local_alert_after() -> int:
    return max(1, _env_int("LOCAL_FALLBACK_ALERT_AFTER", LOCAL_ALERT_AFTER_DEFAULT))


def _local_alert_cooldown() -> int:
    return max(
        0, _env_int("LOCAL_FALLBACK_ALERT_COOLDOWN", LOCAL_ALERT_COOLDOWN_DEFAULT)
    )


def _note_ai_reply_ok() -> None:
    global _local_streak
    _local_streak = 0


def _note_local_reply_sent(owner: int) -> None:
    """Ketma-ket lokal javoblarni sanaydi; chegarada egaga ogohlantiradi."""
    global _local_streak, _local_alert_at
    _local_streak += 1
    if _local_streak < _local_alert_after():
        return
    now = time.time()
    if now - _local_alert_at < _local_alert_cooldown():
        return
    if _notify(
        owner,
        f"⚠️ AI uzoq vaqt ishlamayapti: {_local_streak} ta xabar lokal rejimda "
        "javoblandi. AI'ni tekshiring.",
    ):
        _local_alert_at = now


def running() -> bool:
    client = _state.get("client")
    return bool(client is not None and client.is_connected())


def status() -> dict:
    owner = _state.get("owner") or 0
    public = store.get_account_public(owner) if owner else None
    return {
        "running": running(),
        "owner": owner,
        "account": public,
        "started_at": _state.get("started_at"),
    }


# ---- Login oqimi ----

async def _send_code_async(phone: str):
    from telethon import TelegramClient
    from telethon.errors import PhoneNumberInvalidError
    from telethon.sessions import StringSession

    client = _state.get("login_client")
    if client is None:
        client = TelegramClient(StringSession(), config.tg_api_id, config.tg_api_hash)
        _state["login_client"] = client
    if not client.is_connected():
        await client.connect()
    try:
        sent = await client.send_code_request(phone)
    except PhoneNumberInvalidError as exc:
        raise UserbotError("Telefon raqami noto'g'ri. Masalan: +998901234567") from exc
    _state["login_phone"] = phone
    _state["phone_code_hash"] = getattr(sent, "phone_code_hash", "")


def send_code(phone: str):
    """Telegram'ga tasdiqlash kodini yuboradi."""
    phone = (phone or "").strip()
    if not phone:
        raise UserbotError("Telefon raqamini yozing.")
    if not api_configured():
        raise UserbotError(configured_error())
    _call(_send_code_async(phone))


async def _sign_in_async(code: str, password: str):
    from telethon import errors
    from telethon.sessions import StringSession

    client = _state.get("login_client")
    if client is None or not client.is_connected():
        raise UserbotError("Kod so'rovi topilmadi. Qaytadan «Akkaunt ulash» ni bosing.")
    phone = _state.get("login_phone", "")
    try:
        await client.sign_in(phone=phone, code=code,
                             phone_code_hash=_state.get("phone_code_hash") or None)
    except errors.SessionPasswordNeededError as exc:
        if not password:
            raise PasswordNeeded("Akkauntda 2 bosqichli parol bor. Parolni yuboring.") from exc
        try:
            await client.sign_in(password=password)
        except errors.PasswordHashInvalidError as e2:
            raise UserbotError("Parol noto'g'ri.") from e2
    except errors.PhoneCodeInvalidError as exc:
        raise UserbotError("Kod noto'g'ri. Qaytadan yuboring.") from exc
    except errors.PhoneCodeExpiredError as exc:
        raise UserbotError("Kod muddati o'tgan. «Akkaunt ulash» ni qaytadan boshlang.") from exc

    me = await client.get_me()
    session_string = client.session.save()
    # Birinchi ulashda bazada akkaunt yo'q, shuning uchun `_state["owner"]`
    # hali bo'sh bo'ladi — sozlamadagi OWNER_ID ga tayanamiz.
    owner = int(_state.get("owner") or config.owner_id or 0)
    if not owner:
        raise UserbotError("OWNER_ID aniqlanmadi.")
    store.save_account(owner, phone, session_string, getattr(me, "username", "") or "")
    _state["login_phone"] = ""
    _state["phone_code_hash"] = ""
    await client.disconnect()
    _state["login_client"] = None
    await _start_async(owner)


def submit_code(code: str, password: str = ""):
    """Kodni (va kerak bo'lsa 2FA parolni) qabul qilib, akkauntni ulaydi."""
    code = (code or "").strip()
    if not code:
        raise UserbotError("Kodni yozing.")
    _call(_sign_in_async(code, (password or "").strip()))


def cancel_login():
    client = _state.get("login_client")
    _state["login_phone"] = ""
    _state["phone_code_hash"] = ""
    _state["login_client"] = None
    if client is not None:
        _call(client.disconnect(), timeout=15)


def login_pending() -> bool:
    return bool(_state.get("login_phone"))


# ---- Ishga tushirish / to'xtatish ----

def _build_client(session_string: str):
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    return TelegramClient(StringSession(session_string), config.tg_api_id, config.tg_api_hash)


async def _start_async(owner: int):
    from telethon import events

    account = store.get_account(owner)
    if account is None:
        raise UserbotError("Ulangan akkaunt topilmadi.")
    await _stop_async()
    client = _build_client(account["session"])
    client.add_event_handler(_on_incoming, events.NewMessage(incoming=True))
    client.add_event_handler(_on_outgoing, events.NewMessage(outgoing=True))
    await client.connect()
    if not await client.is_user_authorized():
        await client.disconnect()
        store.set_status(owner, "xato")
        raise UserbotError("Sessiya yaroqsiz. Akkauntni qaytadan ulang.")
    _state.update(
        client=client,
        owner=int(owner),
        account_id=int(account["id"]),
        started_at=time.time(),
        fails=0,
    )
    store.set_status(owner, "connected")
    store.touch(owner)
    _state["monitor"] = asyncio.create_task(_monitor(client, int(owner)))
    logger.info("Userbot ishga tushdi (akkaunt id=%s)", account["id"])


async def _stop_async():
    monitor = _state.get("monitor")
    if monitor is not None:
        monitor.cancel()
        _state["monitor"] = None
    client = _state.get("client")
    _state["client"] = None
    if client is not None:
        try:
            await client.disconnect()
        except Exception:
            pass


def start(owner: int) -> bool:
    """Bazadagi sessiya bo'yicha userbotni ishga tushiradi."""
    if not api_configured():
        logger.info("Userbot ishga tushmadi: TG_API_ID/TG_API_HASH yo'q")
        return False
    account = store.get_account_public(owner)
    if account is None:
        return False
    try:
        _call(_start_async(int(owner)), timeout=90)
    except Exception as e:
        logger.error("Userbot ishga tushmadi: %s", type(e).__name__)
        store.set_status(int(owner), "xato")
        return False
    return True


def stop():
    try:
        _call(_stop_async(), timeout=30)
    except Exception:
        logger.warning("Userbotni to'xtatishda muammo")


def logout(owner: int):
    """Telegram tomonida ham chiqib, sessiyani bazadan o'chiradi."""
    account = store.get_account_public(owner)
    if account is not None:
        try:
            session = store.get_account(owner)
        except ValueError:
            # Kalit o'zgargan bo'lsa sessiya ochilmaydi - baribir o'chiramiz.
            session = None
        if session:
            async def _log_out():
                client = _build_client(session["session"])
                try:
                    await client.connect()
                    if await client.is_user_authorized():
                        await client.log_out()
                except Exception:
                    logger.warning("Telegram log_out bajarilmadi")
                finally:
                    await client.disconnect()

            try:
                _call(_log_out(), timeout=60)
            except Exception:
                logger.warning("log_out chaqiruvida xato")
    stop()
    store.delete_account(owner)


# ---- Entity (chat) aniqlash: qoidalar menyusi uchun ----

async def _resolve_async(identifier: str) -> tuple[int, str]:
    client = _state.get("client")
    if client is None or not client.is_connected():
        raise UserbotError("Userbot ulanmagan. Avval akkauntni ulang.")
    ident = (identifier or "").strip()
    if "t.me/" in ident:
        ident = ident.split("t.me/", 1)[1].strip("/").split("/")[0]
    if ident.startswith("@") or ident.lstrip("-").isdigit():
        try:
            entity = await client.get_entity(ident if not ident.lstrip("-").isdigit() else int(ident))
        except Exception as exc:
            raise UserbotError(f"«{identifier}» topilmadi. @username yoki chat ID yozing.") from exc
    else:
        raise UserbotError("Chatni @username yoki raqamli ID bilan yozing.")
    name = getattr(entity, "title", None) or getattr(entity, "first_name", None) or ""
    return int(entity.id), str(name)


def resolve_chat(identifier: str) -> tuple[int, str]:
    """@username / t.me havola / raqamli ID -> (peer_id, nom)."""
    return _call(_resolve_async(identifier), timeout=30)


# ---- Javob yo'li ----

def _chat_with_timeout(provider, messages: list[dict], timeout: float):
    """AI javobini ko'pi bilan `timeout` soniyada oladi.

    Model osilib qolsa asosiy oqim kutib qolmaydi: TimeoutError ko'tariladi
    va lokal rejimga o'tiladi.
    """
    outcome: dict = {}

    def runner() -> None:
        try:
            outcome["value"] = provider.chat(messages)
        except BaseException as exc:  # noqa: BLE001 - chaqiruvchiga uzatamiz
            outcome["error"] = exc

    thread = threading.Thread(target=runner, daemon=True, name="userbot-ai")
    thread.start()
    thread.join(max(0.0, timeout))
    if thread.is_alive():
        raise TimeoutError(f"{timeout:.0f} soniyada javob kelmadi")
    if "error" in outcome:
        raise outcome["error"]
    return outcome.get("value")


def _error_reason(exc: Exception) -> str:
    """AI xatosini qisqa turga ajratadi: 401/402/429/5xx/timeout/other."""
    text = f"{type(exc).__name__}: {exc}".lower()
    for code in ("401", "403", "402", "429"):
        if code in text:
            return code
    if "timeout" in text or "vaqt" in text or "kutmadi" in text:
        return "timeout"
    if any(
        word in text
        for word in ("model_not_found", "model not found", "modelnotfound", "does not exist")
    ):
        return "model_not_found"
    if any(
        word in text
        for word in ("content_policy", "content policy", "content_filter", "safety", "blocked by policy")
    ):
        return "content_policy"
    match = re.search(r"\b5\d\d\b", text)
    if match:
        return "5xx"
    return "other"


def _fallback_category(reason: str) -> str:
    """Log uchun sabab turi: auth/quota_exceeded/payment/timeout/server/..."""
    return {
        "401": "auth",
        "403": "auth",
        "429": "quota_exceeded",
        "402": "payment",
        "timeout": "timeout",
        "5xx": "server",
    }.get(reason, reason or "other")


def _generate_reply(
    text: str,
    history: list[dict] | None = None,
    hint: str = "",
    peer_id: int = 0,
    owner: int = 0,
) -> tuple[str, str]:
    """Javob qaytaradi: (matn, manba). Manba: ai / local / hold / ''.

    Tartib: AI -> (xato bo'lsa) lokal tizim -> "ushlab turish" -> jim.
    Lokal rejim faqat AI ishlamaganda ishlaydi; probe muvaffaqiyatli bo'lsa
    AI'ga avtomatik qaytiladi.
    """
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    if hint:
        messages.append({"role": "system", "content": hint})
    messages.extend(history or [])
    messages.append({"role": "user", "content": scrub_secrets(text)[:4000]})

    skip_ai = (
        local_state.mode() == local_state.MODE_LOCAL and not local_state.probe_due()
    )
    last_error = ""
    if not skip_ai:
        if local_state.mode() == local_state.MODE_LOCAL:
            local_state.mark_probe()
        provider = None
        try:
            from providers.factory import get_active_provider

            provider = get_active_provider()
            if hasattr(provider, "set_origin"):
                provider.set_origin("userbot")
        except Exception as exc:  # noqa: BLE001 - provider yaratilmasa lokal rejim
            last_error = _error_reason(exc)
            logger.warning(
                "Userbot AI provider yaratilmadi (%s): %s", last_error, str(exc)[:160]
            )
        if provider is not None:
            for attempt in (0, 1):
                try:
                    response = _chat_with_timeout(
                        provider, messages, local_state.ai_timeout()
                    )
                    body = (getattr(response, "text", "") or "").strip()
                    if not body or looks_like_error_reply(body):
                        raise RuntimeError("bo'sh yoki xato javob")
                except Exception as exc:  # noqa: BLE001 - keyingi urinish/lokal rejim
                    last_error = _error_reason(exc)
                    logger.warning(
                        "Userbot AI xatosi (%s): %s", last_error, str(exc)[:160]
                    )
                    if attempt == 0:
                        time.sleep(1.0)
                    continue
                _note_ai_reply_ok()
                if local_state.on_ai_success():
                    _notify(owner, "✅ AI tiklandi. Odatdagi rejimga qaytdim.")
                # Uslub o'rganish: AI javob bergan xabarlar ham hisobga olinadi.
                try:
                    from core.local_reply import lrn

                    lrn.observe(peer_id, text)
                except Exception:  # noqa: BLE001 - kuzatuv javobga ta'sir qilmasin
                    pass
                return body, "ai"

        if local_state.on_ai_failure(last_error):
            _notify(
                owner,
                f"⚠️ AI ishlamayapti (sabab: {last_error}). Lokal rejimga o'tdim.",
            )

    if not local_state.enabled():
        return "", ""
    result = local_engine.get_local_reply(
        text, peer_id=peer_id, owner_id=owner or None
    )
    if result is None:
        return "", ""
    reason = "circuit_open" if skip_ai else _fallback_category(last_error)
    logger.info("local_fallback: sabab=%s, kategoriya=%s", reason, result.intent)
    if result.notify:
        _notify(
            owner,
            f"⚠️ Lokal rejim: xabar egasiga yo'naltirildi (sabab: {result.intent}).",
        )
    _note_local_reply_sent(owner)
    return result.text, result.kind


def _sender_label(sender, peer_id: int) -> str:
    """Hisobot uchun: ism (@username), bo'lmasa chat ID."""
    name = " ".join(
        part for part in (
            getattr(sender, "first_name", None), getattr(sender, "last_name", None),
        ) if part
    ).strip()
    username = (getattr(sender, "username", None) or "").strip()
    if name and username:
        return f"{name} (@{username})"
    return name or (f"@{username}" if username else str(peer_id))


def _report(owner: int, peer_id: int, reasons: list[str], sender: str,
            incoming: str, reply: str, source: str = "ai"):
    """Muhim xabar haqida egaga xabar (9-bo'lim), takrorlanmasdan."""
    if not reasons:
        return
    key = (int(peer_id), tuple(reasons))
    now = time.time()
    if now - float(_reports.get(key) or 0) < REPORT_COOLDOWN:
        return
    _reports[key] = now
    if source == "local":
        reply = f"(lokal javob) {reply}"
    elif source == "hold":
        reply = f"(lokal javob) {reply}"
    if len(_reports) > 100:
        cutoff = now - REPORT_COOLDOWN
        for k in [k for k, ts in _reports.items() if ts < cutoff]:
            _reports.pop(k, None)
    _notify(owner, report_text(sender, incoming, reply, reasons))


def _remember_sent(peer_id: int, text: str):
    key = (int(peer_id), " ".join((text or "").split())[:200])
    _recent_sent[key] = time.time()
    if len(_recent_sent) > 50:
        cutoff = time.time() - 120
        for k in [k for k, ts in _recent_sent.items() if ts < cutoff]:
            _recent_sent.pop(k, None)


def _recently_sent(peer_id: int, text: str) -> bool:
    key = (int(peer_id), " ".join((text or "").split())[:200])
    ts = _recent_sent.get(key)
    return bool(ts and time.time() - ts < 120)


async def _on_outgoing(event):
    """Egasi o'zi yozsa - shu chatda N daqiqa jim turamiz (5.3)."""
    if not _state.get("client"):
        return
    peer_id = event.chat_id
    text = (event.raw_text or "").strip()
    if _recently_sent(peer_id, text):
        return
    try:
        settings = store.get_settings(_state["account_id"])
        minutes = int(settings.get("pause_minutes_after_my_reply") or 0)
        if minutes > 0:
            store.set_paused_until(
                _state["account_id"], peer_id, time.time() + pause_seconds(minutes)
            )
    except Exception:
        logger.warning("Pauza holatini yozib bo'lmadi")


async def _on_incoming(event):
    """Kelgan xabarga javob: filtr -> AI -> tabiiy kechikish -> yuborish."""
    client = _state.get("client")
    account_id = _state.get("account_id")
    owner = _state.get("owner")
    if client is None or not account_id:
        return
    message = event.message

    text = (message.raw_text or "").strip()
    if not text or text.startswith("/"):
        return  # faqat matn; buyruqlarga javob berilmaydi

    peer_id = int(event.chat_id)
    try:
        sender = await event.get_sender()
    except Exception:
        sender = None
    is_private = bool(event.is_private)
    sender_is_bot = bool(getattr(sender, "bot", False))
    sender_is_self = bool(getattr(sender, "is_self", False)) or bool(event.out)
    if getattr(sender, "id", None) == owner:
        sender_is_self = True

    settings = store.get_settings(account_id)
    rules = store.list_rules(account_id)
    state = store.get_chat_state(account_id, peer_id)
    ok, reason = should_reply(
        settings, rules, peer_id,
        is_private=is_private,
        sender_is_bot=sender_is_bot,
        sender_is_self=sender_is_self,
        now=time.time(),
        paused_until=float(state.get("paused_until") or 0),
    )
    if not ok:
        logger.debug("Userbot javob bermadi: %s (peer=%s)", reason, peer_id)
        return

    token = int(_pending_tokens.get(peer_id) or 0) + 1
    _pending_tokens[peer_id] = token

    sender_label = _sender_label(sender, peer_id)
    now = time.time()
    reply = ""
    source = ""

    awaiting = (
        str(state.get("state") or "") == chat_state.STATE_AWAITING
        and now < float(state.get("state_until") or 0)
    )

    if awaiting:
        # Xabar kutish holati: har qanday xabar egasiga yetkaziladi.
        forwarded = int(state.get("forwarded") or 0) + 1
        _notify(owner, chat_state.forward_text(sender_label, text))
        if forwarded >= chat_state.MAX_FORWARDED:
            reply = chat_state.DELIVERED_REPLY
            store.update_chat_state(
                account_id, peer_id,
                state=chat_state.STATE_IDLE, state_until=0, forwarded=0,
            )
        else:
            reply = chat_state.WAITING_REPLY
            store.update_chat_state(account_id, peer_id, forwarded=forwarded)
        source = "state"
    else:
        intent = chat_state.detect_owner_intent(text)
        if intent:
            # "Dostonga xabarim bor": darhol ogohlantirish + kutish holati.
            alert_sent = False
            last_alert = float(state.get("last_alert_at") or 0)
            if now - last_alert >= chat_state.ALERT_COOLDOWN:
                alert_sent = _notify(
                    owner, chat_state.urgent_alert_text(sender_label, text)
                )
                if alert_sent:
                    store.update_chat_state(account_id, peer_id, last_alert_at=now)
            store.update_chat_state(
                account_id, peer_id,
                state=chat_state.STATE_AWAITING,
                state_until=now + chat_state.AWAITING_TTL,
                forwarded=0,
            )
            # Va'da faqat ogohlantirish ketgandan keyin beriladi.
            reply = (
                chat_state.PROMISE_REPLY if alert_sent
                else chat_state.NO_PROMISE_REPLY
            )
            source = "state"
        else:
            greeted = chat_state.greeted_recently(
                float(state.get("last_greeting_at") or 0), now
            )
            if chat_state.is_greeting(text):
                store.update_chat_state(account_id, peer_id, last_greeting_at=now)
                greeted = True
            history = store.get_history(account_id, peer_id)
            hint = chat_state.style_hint(greeted)
            try:
                reply, source = await asyncio.to_thread(
                    _generate_reply, text, history, hint, peer_id, owner
                )
            except Exception:
                logger.exception("Userbot: AI javobi olinmadi")
                reply, source = "", ""
            if reply:
                reply = chat_state.post_check(reply, greeted)
                if not reply:
                    # Faqat salom/keraksiz savoldan iborat javob qoldi.
                    reply = "Eshitaman sizni."
            if not reply:
                # AI ham, lokal tizim ham javob bera olmadi: jim qolamiz va
                # xabarni "javobsiz" ro'yxatiga yozamiz.
                store.add_unanswered(account_id, peer_id, text)
                _report(
                    owner, peer_id, [*detect_alerts(text), "unanswered"],
                    sender_label, text, "", "hold",
                )
                logger.info("Userbot: javob berilmadi (peer=%s)", peer_id)
                return

    if not await _wait_before_reply(account_id, peer_id, token):
        return

    body = with_intro(reply, bool(state.get("intro_sent")))
    parts = split_reply(body)
    try:
        await client.send_read_acknowledge(peer_id)
    except Exception:
        pass

    try:
        for index, part in enumerate(parts):
            _remember_sent(peer_id, part)
            async with client.action(peer_id, "typing"):
                # 5.7: tabiiy kechikish, ketma-ket xabar spam qilinmaydi.
                await asyncio.sleep(random.uniform(1.0, 4.0) if index == 0 else 0.5)
                await client.send_message(peer_id, part)
        store.mark_intro_sent(account_id, peer_id)
        store.mark_replied(account_id, peer_id)
        store.touch(owner)
        store.add_history(account_id, peer_id, "user", scrub_secrets(text))
        store.add_history(account_id, peer_id, "assistant", reply)
        reasons = detect_alerts(text)
        if source == "hold":
            reasons = [*reasons, "unanswered"]
        _report(owner, peer_id, reasons, sender_label, text, reply, source)
    except Exception:
        logger.exception("Userbot: javobni yuborib bo'lmadi (peer=%s)", peer_id)


async def _monitor(client, owner: int):
    """Ulanish uzilsa qayta ulanadi; 3 urinishdan keyin egasiga xabar beradi."""
    while _state.get("client") is client:
        await asyncio.sleep(30)
        if client.is_connected():
            _state["fails"] = 0
            continue
        try:
            await client.connect()
        except Exception:
            pass
        if client.is_connected():
            _state["fails"] = 0
            logger.info("Userbot qayta ulandi")
            continue
        _state["fails"] = int(_state.get("fails") or 0) + 1
        if _state["fails"] >= 3:
            _state["fails"] = 0
            _notify(owner, "⚠️ Userbot uzildi va qayta ulanmadi. /userbot -> Holat orqali tekshiring yoki qayta ulang.")


# ---- Menyu uchun yordamchi matnlar ----

def status_text(owner: int) -> str:
    public = store.get_account_public(owner)
    if public is None:
        return "🔌 Userbot: ulanmagan.\nAkkauntni ulash uchun «Akkaunt ulash» tugmasini bosing."
    phone = ""
    try:
        account = store.get_account(owner)
        phone = store.mask_phone(account["phone"]) if account else ""
    except Exception:
        phone = "***"
    settings = store.get_settings(int(public["id"]))
    connection = "ishlayapti" if running() else "to'xtagan"
    username = f" (@{public['username']})" if public.get("username") else ""
    return (
        f"🔌 Userbot: {connection}\n"
        f"Akkaunt: {phone}{username}\n"
        f"Holat: {public.get('status', '-')} | oxirgi faollik: {public.get('last_seen_at') or '-'}\n"
        f"Javoblar: {'ON ✅' if settings['replies_enabled'] else 'OFF ⛔'}\n"
        f"Faqat private: {'ON' if settings['only_private_chats'] else 'OFF'}\n"
        f"Pauza (men yozgandan keyin): {settings['pause_minutes_after_my_reply']} daq."
    )


def rules_text(owner: int) -> str:
    public = store.get_account_public(owner)
    if public is None:
        return "Avval akkauntni ulang."
    rules = store.list_rules(int(public["id"]))
    if not rules:
        return "Chat qoidalari yo'q. Barcha shaxsiy chatlarga javob beriladi."
    labels = {"allow": "oq ro'yxat", "deny": "qora ro'yxat", "on": "majburan ON", "off": "o'chirilgan"}
    lines = ["Chat qoidalari:"]
    for peer_id, mode in rules.items():
        lines.append(f"• {peer_id} — {labels.get(mode, mode)}")
    if any(m == "allow" for m in rules.values()):
        lines.append("\nOq ro'yxat yoqilgan: faqat «allow» chatlarga javob beriladi.")
    return "\n".join(lines)
