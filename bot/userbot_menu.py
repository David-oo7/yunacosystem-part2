"""
Userbot sozlamalari menyusi (python-telegram-bot).

Oqim: 📋 Menyu -> 👤 Userbot -> akkaunt ulash / holat / sozlamalar / uzish.
Kod va 2FA parol oddiy matn sifatida qabul qilinadi (1-2-3-4-5 ko'rinishida
ham), o'qilgach foydalanuvchining xabari darhol o'chiriladi va hech qayerda
saqlanmaydi. Faqat OWNER_ID ishlata oladi.
"""
import asyncio
import logging
import os
import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from core.config import config
from userbot import manager, store
from userbot.logic import mask_phone, normalize_code

logger = logging.getLogger(__name__)

STATE_KEY = "userbot_state"
STATE_TS_KEY = "userbot_state_at"
STATE_TTL = 300  # 5 daqiqa - shundan keyin oqim avtomatik bekor (3.6)
PAUSE_CHOICES = (5, 15, 30, 60)
REPLY_DELAY_CHOICES = (0, 5, 15, 30, 60, 180, 300)


def _owner(user_id: int) -> bool:
    return bool(config.owner_id) and user_id == config.owner_id


def _state(context) -> tuple[str, str]:
    value = context.user_data.get(STATE_KEY) or ("", "")
    return value if isinstance(value, tuple) and len(value) == 2 else ("", "")


def _set_state(context, kind: str, extra: str = ""):
    context.user_data[STATE_KEY] = (kind, extra)
    context.user_data[STATE_TS_KEY] = time.time()


def _clear_state(context):
    context.user_data.pop(STATE_KEY, None)
    context.user_data.pop(STATE_TS_KEY, None)


def _menu_keyboard() -> InlineKeyboardMarkup:
    owner = config.owner_id
    public = store.get_account_public(owner) if owner else None
    rows = []
    if public is None:
        rows.append([InlineKeyboardButton("➕ Akkaunt ulash", callback_data="ub_connect")])
    else:
        settings = store.get_settings(int(public["id"]))
        rows.append([
            InlineKeyboardButton("🔄 Holat", callback_data="ub_status"),
            InlineKeyboardButton("🗑 Uzish", callback_data="ub_disconnect"),
        ])
        rows.append([
            InlineKeyboardButton(
                f"Javoblar: {'ON ✅' if settings['replies_enabled'] else 'OFF ⛔'}",
                callback_data="ub_toggle_replies",
            ),
            InlineKeyboardButton(
                f"Faqat private: {'ON' if settings['only_private_chats'] else 'OFF'}",
                callback_data="ub_toggle_private",
            ),
        ])
        rows.append([InlineKeyboardButton("🗂 Chat qoidalari", callback_data="ub_rules")])
        rows.append([InlineKeyboardButton("🧩 Lokal javoblar", callback_data="ub_local")])
        rows.append([
            InlineKeyboardButton(
                f"⏸ Pauza: {settings['pause_minutes_after_my_reply']} daq",
                callback_data="ub_pause",
            ),
        ])
        rows.append([
            InlineKeyboardButton(
                f"⏱ Javob: {settings['reply_delay_seconds']} soniya",
                callback_data="ub_reply_delay",
            ),
        ])
    rows.append([InlineKeyboardButton("🩺 Server holati", callback_data="ub_servers")])
    rows.append([InlineKeyboardButton("✖️ Yopish", callback_data="ub_close")])
    return InlineKeyboardMarkup(rows)


def _rules_keyboard() -> InlineKeyboardMarkup:
    owner = config.owner_id
    public = store.get_account_public(owner) if owner else None
    rows = [
        [
            InlineKeyboardButton("⛔ Qora ro'yxatga", callback_data="ub_rule_deny"),
            InlineKeyboardButton("✅ Oq ro'yxatga", callback_data="ub_rule_allow"),
        ]
    ]
    if public is not None:
        for peer_id, mode in store.list_rules(int(public["id"])).items():
            label = {"allow": "✅", "deny": "⛔", "on": "▶️", "off": "⏹"}.get(mode, "•")
            rows.append([InlineKeyboardButton(
                f"{label} {peer_id} — o'chirish", callback_data=f"ub_rule_del:{peer_id}"
            )])
    rows.append([InlineKeyboardButton("⬅️ Orqaga", callback_data="ub_menu")])
    return InlineKeyboardMarkup(rows)


def _local_keyboard() -> InlineKeyboardMarkup:
    """Lokal zaxira bo'limi tugmalari."""
    from userbot.local_reply import state as local_state

    toggle = "⛔ O'chirish" if local_state.enabled() else "✅ Yoqish"
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(toggle, callback_data="ub_local_toggle")],
        [InlineKeyboardButton("❓ Javobsiz xabarlar", callback_data="ub_local_unknown")],
        [InlineKeyboardButton("⬅️ Orqaga", callback_data="ub_menu")],
    ])


def _local_text() -> str:
    from userbot.local_reply import engine as local_engine

    parts = [local_engine.status_text(), f"Javobsiz xabarlar: {store.count_unanswered()}"]
    return "\n".join(parts)


def _confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Ha, uzaman", callback_data="ub_disconnect_yes"),
            InlineKeyboardButton("❌ Bekor", callback_data="ub_menu"),
        ]
    ])


async def _safe_delete(message):
    """Kod/parol yozilgan xabarni darhol o'chiradi (5.3)."""
    try:
        await message.delete()
    except Exception:
        pass


async def _show_menu(update: Update, context: ContextTypes.DEFAULT_TYPE, query=None):
    text = manager.status_text(config.owner_id)
    markup = _menu_keyboard()
    if query is not None:
        try:
            await query.edit_message_text(text, reply_markup=markup, parse_mode=None)
            return
        except Exception:
            await query.message.reply_text(text, reply_markup=markup, parse_mode=None)
            return
    await update.message.reply_text(text, reply_markup=markup, parse_mode=None)


async def userbot_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _owner(update.effective_user.id):
        return
    _clear_state(context)
    await _show_menu(update, context)


async def handle_pending(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> bool:
    """Kutilayotgan telefon/kod/parol/chat ID ni ishlaydi. True = ishlatildi."""
    kind, extra = _state(context)
    if not kind:
        return False
    if not _owner(update.effective_user.id):
        _clear_state(context)
        return False

    started = float(context.user_data.get(STATE_TS_KEY) or 0)
    if started and time.time() - started > STATE_TTL:
        _clear_state(context)
        await update.message.reply_text(
            "⌛ 5 daqiqa o'tdi — ulash oqimi bekor qilindi. Qayta boshlash: /userbot"
        )
        return True

    user_text = (text or "").strip()

    if kind == "phone":
        _clear_state(context)
        phone = user_text.replace(" ", "")
        await _safe_delete(update.message)
        if not phone.startswith("+"):
            phone = "+" + "".join(ch for ch in phone if ch.isdigit())
        if len(normalize_code(phone)) < 8:
            await update.message.reply_text(
                "⚠️ Telefon raqami noto'g'ri. Masalan: +998901234567",
                reply_markup=_menu_keyboard(),
            )
            return True
        await update.message.reply_text(
            f"📲 {mask_phone(phone)} raqamiga kod yuborilmoqda...", parse_mode=None
        )
        try:
            manager.send_code(phone)
        except manager.UserbotError as exc:
            await update.message.reply_text(f"⚠️ {exc}", reply_markup=_menu_keyboard(), parse_mode=None)
            return True
        except Exception as exc:
            logger.error("Userbot send_code xatosi: %s", type(exc).__name__)
            await update.message.reply_text(
                "⚠️ Kod yuborilmadi. Telefon raqamini va internetni tekshiring.",
                reply_markup=_menu_keyboard(),
            )
            return True
        _set_state(context, "code", phone)
        await update.message.reply_text(
            "✉️ Telegram kodni yubordi.\n"
            "Kodni shu yerga yozing — «1-2-3-4-5» ko'rinishida ham bo'ladi.\n"
            "Xabar o'qilgach darhol o'chiriladi.\n\n"
            "Bekor qilish: /userbot",
            reply_markup=None,
        )
        return True

    if kind == "code":
        await _safe_delete(update.message)
        code = normalize_code(user_text)
        if len(code) < 3:
            await update.message.reply_text(
                "⚠️ Kodni raqamlar bilan yozing (masalan 1-2-3-4-5)."
            )
            return True
        try:
            manager.submit_code(code)
        except manager.PasswordNeeded:
            _set_state(context, "password", code)
            await update.message.reply_text(
                "🔐 Akkauntda 2 bosqichli parol bor. Parolni yozing "
                "(xabar o'qilgach o'chiriladi):"
            )
            return True
        except manager.UserbotError as exc:
            await update.message.reply_text(
                f"⚠️ {exc}\nQaytadan kod yuboring yoki /userbot bilan qayta boshlang.",
                reply_markup=_menu_keyboard(),
                parse_mode=None,
            )
            return True
        except Exception as exc:
            logger.error("Userbot sign_in xatosi: %s", type(exc).__name__)
            await update.message.reply_text(
                "⚠️ Kirishda xato. /userbot bilan qayta urinib ko'ring.",
                reply_markup=_menu_keyboard(),
            )
            return True
        _clear_state(context)
        await update.message.reply_text(
            "✅ Userbot ulandi va ishga tushdi.\n" + manager.status_text(config.owner_id),
            reply_markup=_menu_keyboard(),
            parse_mode=None,
        )
        return True

    if kind == "password":
        await _safe_delete(update.message)
        if not user_text:
            await update.message.reply_text("⚠️ Parolni yozing.")
            return True
        try:
            manager.submit_code(extra or "", password=user_text)
        except manager.UserbotError as exc:
            await update.message.reply_text(f"⚠️ {exc}", parse_mode=None)
            return True
        except Exception as exc:
            logger.error("Userbot 2FA xatosi: %s", type(exc).__name__)
            await update.message.reply_text(
                "⚠️ Parol bilan kirib bo'lmadi. /userbot bilan qayta boshlang."
            )
            return True
        _clear_state(context)
        await update.message.reply_text(
            "✅ Userbot ulandi va ishga tushdi.\n" + manager.status_text(config.owner_id),
            reply_markup=_menu_keyboard(),
            parse_mode=None,
        )
        return True

    if kind in ("rule_deny", "rule_allow"):
        _clear_state(context)
        mode = "deny" if kind == "rule_deny" else "allow"
        public = store.get_account_public(config.owner_id)
        if public is None:
            await update.message.reply_text("Avval akkauntni ulang.")
            return True
        try:
            peer_id, name = manager.resolve_chat(user_text)
            store.set_rule(int(public["id"]), peer_id, mode)
        except manager.UserbotError as exc:
            await update.message.reply_text(f"⚠️ {exc}", parse_mode=None)
            return True
        except Exception as exc:
            logger.error("Userbot qoida xatosi: %s", type(exc).__name__)
            await update.message.reply_text("⚠️ Chatni aniqlab bo'lmadi.")
            return True
        label = "qora ro'yxatga" if mode == "deny" else "oq ro'yxatga"
        await update.message.reply_text(
            f"✅ {peer_id} ({name or 'chat'}) {label} qo'shildi.\n\n" + manager.rules_text(config.owner_id),
            reply_markup=_rules_keyboard(),
            parse_mode=None,
        )
        return True

    _clear_state(context)
    return False


async def servers_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """`/servers` — server holati (faqat egasi)."""
    if update.effective_user is None or not _owner(update.effective_user.id):
        return
    await update.message.reply_text(status_text(), parse_mode=None)


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    await query.answer()
    if not _owner(user_id):
        return

    data = query.data or ""
    owner = config.owner_id
    public = store.get_account_public(owner)

    if data == "ub_menu" or data == "ub_status":
        _clear_state(context)
        await _show_menu(update, context, query)
        return

    if data == "ub_servers":
        # Kuzatuv holati: qaysi xizmat ishlayapti, AI rejimi, oxirgi tekshiruv.
        from cloud import watchdog

        await query.edit_message_text(
            watchdog.render_services_text(), parse_mode=None
        )
        return

    if data.startswith("fx_"):
        # Tuzatuvchi taklifi: [Qo'llash] [Rad etish] [Diff].
        from cloud.incidents import incident_text
        from laptop_agent import repair

        action, _, incident_id = data.partition(":")
        worker = repair.RepairWorker()
        store_ = worker.store
        incident = store_.get(incident_id)
        if incident is None:
            await query.message.reply_text("Taklif topilmadi (muddati o'tgan).")
            return
        if action == "fx_diff":
            detail = (
                f"{incident_text(incident)}\n\nFayl/satr: {incident.get('diff_stat') or '?'}"
            )
            await query.message.reply_text(detail[:4000], parse_mode=None)
            return
        if action == "fx_apply":
            await query.message.reply_text("⏳ Branch master'ga qo'shilmoqda...")
            result = await asyncio.to_thread(worker.apply, incident_id)
            text = (
                "✅ Qo'llandi. Render deploy kuzatiladi."
                if result.get("ok")
                else f"⚠️ Qo'llanmadi: {result.get('reason')}"
            )
            await query.message.reply_text(text, parse_mode=None)
            return
        if action == "fx_reject":
            result = await asyncio.to_thread(worker.reject, incident_id)
            text = "❌ Rad etildi." if result.get("ok") else "⚠️ Rad etib bo'lmadi."
            await query.message.reply_text(text, parse_mode=None)
            return

    if data == "ub_close":
        _clear_state(context)
        try:
            await query.message.delete()
        except Exception:
            await query.edit_message_text("Userbot menyusi yopildi.")
        return

    if data == "ub_connect":
        error = manager.configured_error()
        if error:
            await query.message.reply_text(error, parse_mode=None)
            return
        if public is not None:
            await query.message.reply_text(
                "Akkaunt allaqachon ulangan. Boshqasini ulash uchun avval «Uzish» ni bosing."
            )
            return
        _set_state(context, "phone")
        await query.message.reply_text(
            "📱 Telegram akkaunt telefon raqamini yozing:\n"
            "Masalan: +998901234567\n\n"
            "Bekor qilish: /userbot",
            parse_mode=None,
        )
        return

    if data == "ub_disconnect":
        if public is None:
            await query.message.reply_text("Ulangan akkaunt yo'q.")
            return
        await query.message.reply_text(
            "⚠️ Akkauntni uzasizmi?\nSessiya bazadan o'chadi va Telegram tomonida "
            "ham chiqiladi (log_out).",
            reply_markup=_confirm_keyboard(),
        )
        return

    if data == "ub_disconnect_yes":
        manager.cancel_login()
        try:
            manager.logout(owner)
        except Exception:
            logger.exception("Userbot uzishda xato")
        _clear_state(context)
        await query.edit_message_text(
            "✅ Userbot uzildi, sessiya bazadan o'chirildi.",
            reply_markup=_menu_keyboard(),
        )
        return

    if public is None:
        await _show_menu(update, context, query)
        return

    account_id = int(public["id"])
    settings = store.get_settings(account_id)

    if data == "ub_toggle_replies":
        store.update_settings(account_id, replies_enabled=not settings["replies_enabled"])
        await _show_menu(update, context, query)
        return

    if data == "ub_toggle_private":
        store.update_settings(
            account_id, only_private_chats=not settings["only_private_chats"]
        )
        await _show_menu(update, context, query)
        return

    if data == "ub_pause":
        current = int(settings["pause_minutes_after_my_reply"])
        try:
            index = PAUSE_CHOICES.index(current)
        except ValueError:
            index = 1
        nxt = PAUSE_CHOICES[(index + 1) % len(PAUSE_CHOICES)]
        store.update_settings(account_id, pause_minutes_after_my_reply=nxt)
        await _show_menu(update, context, query)
        return

    if data == "ub_reply_delay":
        current = int(settings.get("reply_delay_seconds", 180))
        try:
            index = REPLY_DELAY_CHOICES.index(current)
        except ValueError:
            index = REPLY_DELAY_CHOICES.index(180)
        nxt = REPLY_DELAY_CHOICES[(index + 1) % len(REPLY_DELAY_CHOICES)]
        store.update_settings(account_id, reply_delay_seconds=nxt)
        await _show_menu(update, context, query)
        return

    if data == "ub_rules":
        await query.edit_message_text(
            manager.rules_text(owner), reply_markup=_rules_keyboard(), parse_mode=None
        )
        return

    if data == "ub_local":
        await query.edit_message_text(
            _local_text(), reply_markup=_local_keyboard(), parse_mode=None
        )
        return

    if data == "ub_local_toggle":
        from userbot.local_reply import state as local_state

        os.environ["USERBOT_LOCAL_FALLBACK"] = "0" if local_state.enabled() else "1"
        await query.edit_message_text(
            _local_text(), reply_markup=_local_keyboard(), parse_mode=None
        )
        return

    if data == "ub_local_unknown":
        items = store.list_unanswered(10)
        if not items:
            await query.message.reply_text("Javobsiz xabar yo'q.")
            return
        lines = ["❓ Javobsiz xabarlar (yangi \u2192 eski):"]
        for item in items:
            when = time.strftime("%d.%m %H:%M", time.localtime(float(item["created_at"])))
            lines.append(f"• {when} [{item['peer_id']}] {item['text'][:160]}")
        await query.message.reply_text("\n".join(lines), parse_mode=None)
        return

    if data in ("ub_rule_deny", "ub_rule_allow"):
        _set_state(context, data.replace("ub_rule_", "rule_"))
        await query.message.reply_text(
            "Chatni @username, t.me havola yoki raqamli ID bilan yozing:\n"
            "Masalan: @ali_aka yoki 123456789",
            parse_mode=None,
        )
        return

    if data.startswith("ub_rule_del:"):
        try:
            peer_id = int(data.split(":", 1)[1])
        except ValueError:
            return
        store.delete_rule(account_id, peer_id)
        await query.edit_message_text(
            manager.rules_text(owner), reply_markup=_rules_keyboard(), parse_mode=None
        )
        return


def status_text() -> str:
    """/status uchun qisqa matn: serverlar, AI rejimi va tuzatish takliflari."""
    from cloud import watchdog

    lines = [watchdog.render_services_text()]
    try:
        from userbot.local_reply import state as local_state

        lines.append("Rejim: Deterministik (AI'siz)")
    except Exception:  # noqa: BLE001 - holat matni botni yiqitmasin
        pass
    return "\n".join(line for line in lines if line)


def register(app: Application):
    app.add_handler(CommandHandler("userbot", userbot_command))
    app.add_handler(CommandHandler("servers", servers_command))
    app.add_handler(CallbackQueryHandler(handle_callback, pattern=r"^ub_"))
    app.add_handler(CallbackQueryHandler(handle_callback, pattern=r"^fx_"))
