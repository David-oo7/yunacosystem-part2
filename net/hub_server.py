"""Hub server: barcha agent'larni ushlab turadi va ularning ustidan buyruq yuboradi.

Hub - admin laptopdagi yolg'iz jarayon bo'lib, Telegram va LLM'ni egallaydi.
Agentlar bu yerga chiquvchi (outbound) TCP ulanish ochadilar va faqat hub
buyruqlarini bajaradilar. Server alohida fon event loop'ida ishlaydi; orchestrator
ning worker thread'idan xavfsiz chaqirish uchun `dispatch_tool`
`run_coroutine_threadsafe(...).result()` ko'prigini ishlatadi.
"""
import asyncio
import logging
import threading
import time
import uuid
from dataclasses import dataclass, field

from core.config import config
from net import protocol
from net import security

logger = logging.getLogger(__name__)

# Mobil yuboradigan ODDIY laptop buyruqlari uchun OQ RO'YXAT (xavfsizlik).
# Faqat shu nomdagi tool'larni execute_tool orqali bajaramiz; qolgani rad etiladi.
# set_reminder maxsus ishlanadi (quyidagi _schedule_reminder).
LAPTOP_CMD_ALLOWED = {
    "open_app", "close_app", "list_running_apps", "lock_workstation",
    "shutdown_system", "restart_system", "cancel_shutdown",
    "show_notification", "get_system_stats",
    "set_reminder",
}


def _schedule_reminder(message: str, minutes: float) -> str:
    """Laptopda oddiy eslatma: minutes daqiqadan so'ng Windows bildirishnmasi.
    (minutes<=0 bo'lsa darhol ko'rsatiladi.)"""
    from tools import system_ops
    if not message:
        return "Xato: eslatma matni bo'sh."
    if minutes and minutes > 0:
        def _fire():
            try:
                system_ops.show_notification("Yuna eslatma", message)
            except Exception:  # noqa: BLE001
                logger.exception("Eslatma bildirishnomasi xatosi")
        timer = threading.Timer(minutes * 60.0, _fire)
        timer.daemon = True
        timer.start()
        return f"Eslatma qo'yildi: {int(minutes)} daqiqadan so'ng - '{message}'"
    return str(system_ops.show_notification("Yuna eslatma", message))


@dataclass
class AgentConn:
    """Bitta ulangan agent/mobil holati."""
    device_id: str
    name: str
    writer: asyncio.StreamWriter
    last_seen: float
    # Ushbu agent'ning o'qish task'i yopilganda signallanadi (offline).
    disconnected: bool = False
    # 'agent' (boshqa laptop) yoki 'mobile' (telefon mijoz).
    role: str = "agent"


class Hub:
    def __init__(self, host: str | None = None, port: int | None = None):
        self.host = host if host is not None else config.hub_bind
        self.port = port if port is not None else config.hub_port
        self._agents: dict[str, AgentConn] = {}
        # Mobil mijozlar (telefonlar) - agent'lardan alohida, lekin xuddi
        # shu AgentConn turi bilan saqlanadi.
        self._mobiles: dict[str, AgentConn] = {}
        # user_id -> mobil device_id (mobil suhbat/fayl kimga tegishli).
        self._mobile_by_user: dict[int, str] = {}
        self._pending: dict[str, asyncio.Future] = {}  # req_id -> Future
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._server: asyncio.AbstractServer | None = None
        self._lock = threading.Lock()  # _agents'ga thread'lardan kirish uchun
        self.bound_port: int | None = None  # port=0 bo'lsa, haqiqiy band qilingan port
        self._ready = threading.Event()

    # ---- Ishga tushirish ----

    def start_in_thread(self) -> None:
        """Server'ni daemon thread ichidagi alohida event loop'da ochadi."""
        if self._thread is not None:
            return
        self._ready.clear()
        self._thread = threading.Thread(
            target=self._run_loop, name="hub-server", daemon=True
        )
        self._thread.start()
        # Server haqiqatan band bo'lguniga qadar kutamiz.
        if not self._ready.wait(timeout=5):
            raise RuntimeError("Hub event loop/server ishga tushmadi")

    def _run_loop(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.create_task(self._start_server())
        self._loop.run_forever()

    async def _start_server(self) -> None:
        try:
            self._server = await asyncio.start_server(
                self._handle_connection, self.host, self.port
            )
            # port=0 bo'lsa haqiqiy band qilingan portni saqlaymiz.
            try:
                self.bound_port = self._server.sockets[0].getsockname()[1]
            except Exception:
                self.bound_port = self.port
            logger.info(
                "Hub server %s:%s manzilida tinglayapti", self.host, self.bound_port or self.port
            )
        except OSError as e:
            logger.error("Hub server'ni ochib bo'lmadi (%s:%s): %s", self.host, self.port, e)
        finally:
            self._ready.set()

    def stop(self) -> None:
        """Server'ni va loop'ni to'xtatadi (test'lar va to'g'ri yopilish uchun)."""
        if self._loop is None:
            return
        loop = self._loop
        thread = self._thread

        async def _shutdown():
            if self._server:
                self._server.close()
                await self._server.wait_closed()
            for conn in list(self._agents.values()) + list(self._mobiles.values()):
                try:
                    conn.writer.close()
                except Exception:
                    pass
            # Windows'da accept korutinasi osilib qolmasligi uchun barcha
            # qolgan task'larni bekor qilamiz (aks holda "Task was destroyed
            # but it is pending" ogohlantirishi chiqadi).
            current = asyncio.current_task()
            pending = [t for t in asyncio.all_tasks(loop) if t is not current]
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            loop.stop()

        try:
            loop.call_soon_threadsafe(lambda: loop.create_task(_shutdown()))
        except RuntimeError:
            # Loop allaqachon yopilgan.
            self._loop = None
            self._thread = None
            return
        if thread is not None:
            thread.join(timeout=5)
        self._loop = None
        self._thread = None

    # ---- Ulanish va autentifikatsiya ----

    async def _handle_connection(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        peer = writer.get_extra_info("peername")
        try:
            hello = await protocol.read_msg(reader)
        except protocol.ProtocolError as e:
            logger.warning("Hub: yaroqsiz HELLO (%s): %s", peer, e)
            writer.close()
            return
        if not hello or hello.get("kind") != protocol.KIND_HELLO:
            await _safe_send(writer, {"kind": protocol.KIND_HELLO_ACK, "ok": False, "reason": "HELLO kutilgan"})
            writer.close()
            return

        token = hello.get("token", "")
        device_id = (hello.get("device_id") or "").strip()
        name = (hello.get("name") or device_id).strip()
        role = (hello.get("role") or "agent").strip().lower()
        is_mobile = role == "mobile"
        # Mobil o'z user_id'ini HELLO'da ham berishi mumkin (u holda avtomatik
        # bog'lanadi; aks holda birinchi CHAT_REQ'da bog'lanadi).
        hello_user_id = hello.get("user_id")

        if not config.agent_token or token != config.agent_token:
            logger.warning("Hub: noto'g'ri token bilan ulanish urinishi (%s)", peer)
            security.log_event("AUTH_FAIL", f"{device_id or '?'} peer={peer}")
            await _safe_send(writer, {"kind": protocol.KIND_HELLO_ACK, "ok": False, "reason": "token xato"})
            writer.close()
            return
        if not device_id:
            await _safe_send(writer, {"kind": protocol.KIND_HELLO_ACK, "ok": False, "reason": "device_id bo'sh"})
            writer.close()
            return
        # P7: revoke qilingan qurilma qayta ulana olmaydi.
        if security.is_revoked(device_id):
            logger.warning("Hub: revoke qilingan qurilma urindi: %s (%s)", device_id, peer)
            security.log_event("REVOKED_CONNECT", device_id)
            await _safe_send(writer, {"kind": protocol.KIND_HELLO_ACK, "ok": False, "reason": "qurilma bekor qilindi"})
            writer.close()
            return

        # Bir xil device_id bilan eski ulanish bo'lsa, uni yopamiz (qayta ulanish).
        store = self._mobiles if is_mobile else self._agents
        with self._lock:
            old = store.get(device_id)
            conn = AgentConn(device_id, name, writer, time.time(), role=("mobile" if is_mobile else "agent"))
            store[device_id] = conn
            if is_mobile and hello_user_id is not None:
                try:
                    self._mobile_by_user[int(hello_user_id)] = device_id
                except (TypeError, ValueError):
                    pass
        if old is not None:
            try:
                old.writer.close()
            except Exception:
                pass

        security.register_device(device_id, name, "mobile" if is_mobile else "agent")
        security.log_event("CONNECT", f"{name} ({device_id}) role={'mobile' if is_mobile else 'agent'}")
        await _safe_send(writer, {"kind": protocol.KIND_HELLO_ACK, "ok": True, "reason": ""})
        logger.info("Hub: %s '%s' (%s) ulandi", "mobil" if is_mobile else "agent", name, device_id)

        try:
            if is_mobile:
                await self._read_loop_mobile(conn, reader)
            else:
                await self._read_loop(conn, reader)
        finally:
            with self._lock:
                if store.get(device_id) is conn:
                    del store[device_id]
                # Bu mobilga bog'langan user_id'larni tozalaymiz.
                for uid, dev in list(self._mobile_by_user.items()):
                    if dev == device_id:
                        del self._mobile_by_user[uid]
            conn.disconnected = True
            self._fail_all_for(device_id, "ulanish uzildi")
            try:
                writer.close()
            except Exception:
                pass
            security.log_event("DISCONNECT", f"{name} ({device_id})")
            logger.info("Hub: %s '%s' (%s) uzildi", "mobil" if is_mobile else "agent", name, device_id)

    async def _read_loop(self, conn: AgentConn, reader: asyncio.StreamReader) -> None:
        while True:
            try:
                msg = await protocol.read_msg(reader)
            except protocol.ProtocolError as e:
                logger.warning("Hub: agent %s protokol xatosi: %s", conn.device_id, e)
                return
            if msg is None:
                return  # EOF
            kind = msg.get("kind")
            if kind == protocol.KIND_HEARTBEAT:
                conn.last_seen = time.time()
            elif kind == protocol.KIND_TOOL_RESP:
                req_id = msg.get("req_id")
                fut = self._pending.pop(req_id, None) if req_id else None
                if fut and not fut.done():
                    fut.set_result(msg)
            elif kind == protocol.KIND_ERR:
                req_id = msg.get("req_id")
                fut = self._pending.pop(req_id, None) if req_id else None
                if fut and not fut.done():
                    fut.set_exception(RuntimeError(msg.get("reason", "agent xatosi")))
            else:
                logger.debug("Hub: kutilmagan xabar %s (%s)", kind, conn.device_id)

    def _fail_all_for(self, device_id: str, reason: str) -> None:
        """Ulagan uzilganda, shu agent'ga kutayotgan barcha so'rovlarni bekor qiladi."""
        for req_id, fut in list(self._pending.items()):
            if not fut.done():
                fut.set_exception(RuntimeError(f"{device_id}: {reason}"))
            self._pending.pop(req_id, None)

    # ---- Mobil mijoz (telefon) o'qish sikli va handlerlari ----

    async def _read_loop_mobile(self, conn: AgentConn, reader: asyncio.StreamReader) -> None:
        while True:
            try:
                msg = await protocol.read_msg(reader)
            except protocol.ProtocolError as e:
                logger.warning("Hub: mobil %s protokol xatosi: %s", conn.device_id, e)
                return
            if msg is None:
                return  # EOF
            kind = msg.get("kind")
            if kind == protocol.KIND_HEARTBEAT:
                conn.last_seen = time.time()
            elif kind == protocol.KIND_CHAT_REQ:
                # Bloklovchi orchestrator'ni to thread'ida chop etamiz - loop
                # boshqa ulanishlarni xizmat qilishda davom etadi.
                asyncio.create_task(self._handle_mobile_chat(conn, msg))
            elif kind == protocol.KIND_FILE_UPLOAD:
                asyncio.create_task(self._handle_mobile_file(conn, msg))
            elif kind == protocol.KIND_CONFIRM:
                asyncio.create_task(self._handle_mobile_confirm(conn, msg))
            elif kind == protocol.KIND_LAPTOP_CMD:
                asyncio.create_task(self._handle_laptop_cmd(conn, msg))
            elif kind == protocol.KIND_MEM_PULL:
                asyncio.create_task(self._handle_mem_pull(conn, msg))
            elif kind == protocol.KIND_MEM_PUSH:
                asyncio.create_task(self._handle_mem_push(conn, msg))
            elif kind == protocol.KIND_CONV_PUSH:
                asyncio.create_task(self._handle_conv_push(conn, msg))
            elif kind == protocol.KIND_SETTINGS_PULL:
                asyncio.create_task(self._handle_settings_pull(conn, msg))
            elif kind == protocol.KIND_SETTINGS_PUSH:
                asyncio.create_task(self._handle_settings_push(conn, msg))
            else:
                logger.debug("Hub: mobildan kutilmagan xabar %s (%s)", kind, conn.device_id)

    async def _handle_mobile_chat(self, conn: AgentConn, msg: dict) -> None:
        req_id = msg.get("req_id")
        text = str(msg.get("text") or "")
        try:
            user_id = int(msg.get("user_id"))
        except (TypeError, ValueError):
            await _safe_send(conn.writer, {
                "kind": protocol.KIND_CHAT_RESP, "req_id": req_id,
                "result": "Xato: user_id ko'rsatilmadi"})
            return
        # Faqat ruxsat etilgan foydalanuvchilar (Telegram ID ro'yxati).
        if config.allowed_user_ids and user_id not in config.allowed_user_ids:
            await _safe_send(conn.writer, {
                "kind": protocol.KIND_CHAT_RESP, "req_id": req_id,
                "result": "Ruxsat etilmagan foydalanuvchi."})
            return
        # Endi bu foydalanuvchining mobil_* tool'lari shu telefoncha bajariladi.
        with self._lock:
            self._mobile_by_user[user_id] = conn.device_id

        def _run() -> tuple:
            from core.orchestrator import process_message
            r = process_message(user_id, text, origin="mobile")
            return r.text, r.needs_confirmation, list(r.files)

        try:
            result, needs_conf, files = await asyncio.to_thread(_run)
        except Exception as e:  # noqa: BLE001
            logger.exception("Hub: mobil CHAT_REQ bajarilmadi")
            result, needs_conf, files = f"Xato: {e}", None, []
        await _safe_send(conn.writer, {
            "kind": protocol.KIND_CHAT_RESP, "req_id": req_id,
            "result": result, "needs_confirmation": needs_conf, "files": files})

    async def _handle_mobile_file(self, conn: AgentConn, msg: dict) -> None:
        """Telefondan kelgan faylni laptopning incoming papkasiga saqlaymiz."""
        import base64
        req_id = msg.get("req_id")
        name = str(msg.get("name") or "mobile_upload.bin")
        try:
            data = base64.b64decode(msg.get("b64") or "")
        except Exception:  # noqa: BLE001
            data = b""
        path = None
        if data:
            def _save() -> str | None:
                from core.orchestrator import _save_remote_file
                return _save_remote_file(name, data)
            try:
                path = await asyncio.to_thread(_save)
            except Exception:  # noqa: BLE001
                logger.exception("Hub: mobil faylni saqlash xatosi")
        await _safe_send(conn.writer, {
            "kind": protocol.KIND_FILE_ACK, "req_id": req_id,
            "ok": bool(path), "path": path or "",
            "reason": "" if path else "fayl saqlanmadi"})

    async def _handle_mobile_confirm(self, conn: AgentConn, msg: dict) -> None:
        req_id = msg.get("req_id") or "confirm"
        try:
            user_id = int(msg.get("user_id"))
        except (TypeError, ValueError):
            user_id = 0
        confirmation_id = str(msg.get("confirmation_id") or "")
        approved = bool(msg.get("approved"))

        def _run() -> str:
            from core.orchestrator import confirm_action
            return confirm_action(user_id, confirmation_id, approved)

        try:
            result = await asyncio.to_thread(_run)
        except Exception as e:  # noqa: BLE001
            result = f"Xato: {e}"
        await _safe_send(conn.writer, {
            "kind": protocol.KIND_CHAT_RESP, "req_id": req_id, "result": result})

    async def _handle_laptop_cmd(self, conn: AgentConn, msg: dict) -> None:
        """Mobil'dan kelgan ODDIY laptop buyrug'ini mahalliy LLM'siz bajaradi.
        Faqat oq ro'yxatdagi tool'lar ruxsat etiladi."""
        req_id = msg.get("req_id")
        name = str(msg.get("name") or "")
        arguments = msg.get("arguments") or {}
        if isinstance(arguments, str):
            try:
                import json as _json
                arguments = _json.loads(arguments)
            except Exception:  # noqa: BLE001
                arguments = {}
        try:
            user_id = int(msg.get("user_id") or 0)
        except (TypeError, ValueError):
            user_id = 0
        # user_id'ni mobil bo'yicha bog'lab qo'yamiz (mobile_* uchun emas, lekin
        # fayl/eslatma kabilarda kelib chiqish manzilini saqlaymiz).
        if name not in LAPTOP_CMD_ALLOWED:
            await _safe_send(conn.writer, {
                "kind": protocol.KIND_LAPTOP_CMD_RESP, "req_id": req_id,
                "result": f"Rad etildi: ruxsat etilmagan laptop buyrug'i '{name}'"})
            return

        def _run() -> str:
            if name == "set_reminder":
                mins = arguments.get("minutes", 0)
                try:
                    mins = float(mins)
                except (TypeError, ValueError):
                    mins = 0.0
                return _schedule_reminder(str(arguments.get("message", "")), mins)
            from core.tools_registry import execute_tool
            return execute_tool(name, arguments, user_id)

        try:
            result = await asyncio.to_thread(_run)
        except Exception as e:  # noqa: BLE001
            logger.exception("Hub: LAPTOP_CMD '%s' bajarilmadi", name)
            result = f"Xato: {e}"
        await _safe_send(conn.writer, {
            "kind": protocol.KIND_LAPTOP_CMD_RESP, "req_id": req_id,
            "result": str(result)})

    # ---- Mobil xotira/sozlama sinxroni (P3) ----

    _SETTINGS_NS = "mset:"  # mobil sozlamalarini facts ichida saqlash prefiksi

    def _sync_uid(self, msg: dict) -> int | None:
        """Xabar user_id'sini tekshirib qaytaradi; ruxsatsiz bo'lsa None."""
        try:
            user_id = int(msg.get("user_id"))
        except (TypeError, ValueError):
            return None
        if config.allowed_user_ids and user_id not in config.allowed_user_ids:
            return None
        return user_id

    async def _handle_mem_pull(self, conn: AgentConn, msg: dict) -> None:
        """Serverdagi xotira + faktlarni mobilga beradi (pull)."""
        req_id = msg.get("req_id")
        uid = self._sync_uid(msg)
        if uid is None:
            await _safe_send(conn.writer, {
                "kind": protocol.KIND_SYNC_ACK, "req_id": req_id, "op": "MEM_PULL",
                "ok": False, "reason": "user_id ruxsat etilmagan"})
            return

        def _run() -> dict:
            from memory import db
            mems = db.list_memories(uid, limit=500)
            facts = db.get_facts(uid)
            return {
                "memories": [
                    {"content": m["content"], "category": m["category"],
                     "importance": m["importance"], "created_at": m.get("created_at")}
                    for m in mems
                ],
                "facts": [{"key": f["key"], "value": f["value"]} for f in facts],
            }

        try:
            payload = await asyncio.to_thread(_run)
        except Exception as e:  # noqa: BLE001
            logger.exception("Hub: MEM_pull xatosi")
            await _safe_send(conn.writer, {
                "kind": protocol.KIND_SYNC_ACK, "req_id": req_id, "op": "MEM_PULL",
                "ok": False, "reason": f"{e}"})
            return
        await _safe_send(conn.writer, {
            "kind": protocol.KIND_SYNC_ACK, "req_id": req_id, "op": "MEM_PULL",
            "ok": True, **payload})

    async def _handle_mem_push(self, conn: AgentConn, msg: dict) -> None:
        """Mobildan kelgan DIRTY xotira/faktlarni serverga qo'llaydi (push)."""
        req_id = msg.get("req_id")
        uid = self._sync_uid(msg)
        if uid is None:
            await _safe_send(conn.writer, {
                "kind": protocol.KIND_SYNC_ACK, "req_id": req_id, "op": "MEM_PUSH",
                "ok": False, "reason": "user_id ruxsat etilmagan"})
            return
        mems = msg.get("memories") or []
        facts = msg.get("facts") or []

        def _run() -> dict:
            from memory import db
            saved = 0
            for m in mems:
                content = str(m.get("content", ""))
                if m.get("deleted"):
                    db.delete_memory_by_content(uid, content)
                    continue
                try:
                    imp = int(m.get("importance", 3))
                except (TypeError, ValueError):
                    imp = 3
                if db.save_memory_if_new(uid, content, str(m.get("category", "other")), imp):
                    saved += 1
            fcount = 0
            for f in facts:
                key = str(f.get("key", "")).strip()
                if not key:
                    continue
                if f.get("deleted"):
                    db.forget_fact(uid, key)
                else:
                    db.remember_fact(uid, key, str(f.get("value", "")))
                fcount += 1
            return {"saved": saved, "facts": fcount}

        try:
            result = await asyncio.to_thread(_run)
        except Exception as e:  # noqa: BLE001
            logger.exception("Hub: MEM_push xatosi")
            await _safe_send(conn.writer, {
                "kind": protocol.KIND_SYNC_ACK, "req_id": req_id, "op": "MEM_PUSH",
                "ok": False, "reason": f"{e}"})
            return
        await _safe_send(conn.writer, {
            "kind": protocol.KIND_SYNC_ACK, "req_id": req_id, "op": "MEM_PUSH",
            "ok": True, **result})

    async def _handle_conv_push(self, conn: AgentConn, msg: dict) -> None:
        """Mobil suhbat xabarlarini server tarixiga qo'shadi (append)."""
        req_id = msg.get("req_id")
        uid = self._sync_uid(msg)
        if uid is None:
            await _safe_send(conn.writer, {
                "kind": protocol.KIND_SYNC_ACK, "req_id": req_id, "op": "CONV_PUSH",
                "ok": False, "reason": "user_id ruxsat etilmagan"})
            return
        messages = msg.get("messages") or []

        def _run() -> int:
            from memory import db
            n = 0
            for m in messages:
                content = str(m.get("content", ""))
                if not content:
                    continue
                db.add_message(uid, str(m.get("role", "user"))[:16], content)
                n += 1
            return n

        try:
            added = await asyncio.to_thread(_run)
        except Exception as e:  # noqa: BLE001
            logger.exception("Hub: CONV_push xatosi")
            await _safe_send(conn.writer, {
                "kind": protocol.KIND_SYNC_ACK, "req_id": req_id, "op": "CONV_PUSH",
                "ok": False, "reason": f"{e}"})
            return
        await _safe_send(conn.writer, {
            "kind": protocol.KIND_SYNC_ACK, "req_id": req_id, "op": "CONV_PUSH",
            "ok": True, "added": added})

    async def _handle_settings_push(self, conn: AgentConn, msg: dict) -> None:
        """Mobil sozlamalarni (KV) facts ichida ns'langan holda saqlaydi."""
        req_id = msg.get("req_id")
        uid = self._sync_uid(msg)
        settings = msg.get("settings") or {}
        if uid is None:
            await _safe_send(conn.writer, {
                "kind": protocol.KIND_SYNC_ACK, "req_id": req_id, "op": "SETTINGS_PUSH",
                "ok": False, "reason": "user_id ruxsat etilmagan"})
            return

        def _run() -> int:
            from memory import db
            n = 0
            for k, v in settings.items():
                db.remember_fact(uid, self._SETTINGS_NS + str(k), str(v))
                n += 1
            return n

        try:
            count = await asyncio.to_thread(_run)
            await _safe_send(conn.writer, {
                "kind": protocol.KIND_SYNC_ACK, "req_id": req_id, "op": "SETTINGS_PUSH",
                "ok": True, "saved": count})
        except Exception as e:  # noqa: BLE001
            await _safe_send(conn.writer, {
                "kind": protocol.KIND_SYNC_ACK, "req_id": req_id, "op": "SETTINGS_PUSH",
                "ok": False, "reason": f"{e}"})

    async def _handle_settings_pull(self, conn: AgentConn, msg: dict) -> None:
        """Serverda saqlangan mobil sozlamalarni qaytaradi (prefiks siyrilib)."""
        req_id = msg.get("req_id")
        uid = self._sync_uid(msg)
        if uid is None:
            await _safe_send(conn.writer, {
                "kind": protocol.KIND_SYNC_ACK, "req_id": req_id, "op": "SETTINGS_PULL",
                "ok": False, "reason": "user_id ruxsat etilmagan"})
            return

        def _run() -> dict:
            from memory import db
            out = {}
            for f in db.get_facts(uid):
                if f["key"].startswith(self._SETTINGS_NS):
                    out[f["key"][len(self._SETTINGS_NS):]] = f["value"]
            return out

        try:
            settings = await asyncio.to_thread(_run)
            await _safe_send(conn.writer, {
                "kind": protocol.KIND_SYNC_ACK, "req_id": req_id, "op": "SETTINGS_PULL",
                "ok": True, "settings": settings})
        except Exception as e:  # noqa: BLE001
            await _safe_send(conn.writer, {
                "kind": protocol.KIND_SYNC_ACK, "req_id": req_id, "op": "SETTINGS_PULL",
                "ok": False, "reason": f"{e}"})

    # ---- Public API ----

    def list_devices(self) -> list[tuple[str, str, bool, float]]:
        """[(device_id, name, online, last_seen)] - online deb oxirgi 30s ko'rilgan."""
        now = time.time()
        with self._lock:
            return [
                (c.device_id, c.name, (not c.disconnected) and (now - c.last_seen) < 30, c.last_seen)
                for c in self._agents.values()
            ]

    # ---- Xavfsizlik boshqaruvi (P7): qurilmalar ro'yxati / revoke / log ----

    def list_paired_devices(self) -> list[dict]:
        """Paired qurilmalar ro'yxati (revoked belgisi bilan)."""
        return security.list_paired()

    def security_log(self, limit: int = 100) -> list[str]:
        """Oxirgi xavfsizlik hodisalari (yangi -> eski)."""
        return security.recent_logs(limit)

    def revoke_device(self, device_id: str) -> str:
        """Qurilmani bekor qiladi va (online bo'lsa) DEVICE_REVOKED yuborib
        ulanishini yopadi. Matn natija qaytaradi (Telegram/admin uchun)."""
        changed = security.revoke_device(device_id)
        # Online bo'lsa (agent yoki mobil) - bildirib, ulanishni yopamiz.
        if self._loop is not None:
            for store in (self._agents, self._mobiles):
                with self._lock:
                    conn = store.get(device_id)
                if conn is not None and not conn.disconnected:
                    asyncio.run_coroutine_threadsafe(self._force_revoke(conn), self._loop)
        return ("Bekor qilindi" if changed else "Allaqachon bekor qilingan") + f": {device_id}"

    def approve_device(self, device_id: str) -> str:
        """Revoke'ni bekor qilib, qurilmaga qayta ulanish ruxsatini beradi."""
        changed = security.approve_device(device_id)
        return ("Qayta ruxsat berildi" if changed else "O'zgarish yo'q") + f": {device_id}"

    async def _force_revoke(self, conn: AgentConn) -> None:
        await _safe_send(conn.writer, {
            "kind": protocol.KIND_DEVICE_REVOKED,
            "device_id": conn.device_id, "reason": "ma'mur bekor qildi"})
        try:
            conn.writer.close()
        except Exception:
            pass

    def dispatch_tool(
        self, device_id: str, name: str, arguments: dict, user_id: int | None,
        timeout: int | None = None,
    ) -> tuple[str, list[tuple[str, bytes]]]:
        """Agent'da tool'ni bajaradi va (result_str, files:[(filename, bytes)]) qaytaradi.
        Worker thread'dan xavfsiz chaqiriladi (run_coroutine_threadsafe ko'prigi)."""
        if timeout is None:
            timeout = config.tool_timeout_seconds + 10
        if self._loop is None:
            raise RuntimeError("Hub ishga tushmagan")
        fut = asyncio.run_coroutine_threadsafe(
            self._dispatch(device_id, name, arguments, user_id), self._loop
        )
        resp = fut.result(timeout=timeout + 2)  # ichki timeout'ga 2s zaxira
        result = resp.get("result", "")
        files = resp.get("files", []) or []
        import base64
        decoded: list[tuple[str, bytes]] = []
        for f in files:
            try:
                decoded.append((f.get("name", "file"), base64.b64decode(f.get("b64", ""))))
            except Exception as e:
                logger.warning("Hub: fayl decode xatosi (%s): %s", f.get("name"), e)
        return result, decoded

    async def _dispatch(
        self, device_id: str, name: str, arguments: dict, user_id: int | None
    ) -> dict:
        with self._lock:
            conn = self._agents.get(device_id)
        if conn is None or conn.disconnected:
            raise RuntimeError(f"'{device_id}' offline (ulanmagan)")
        req_id = uuid.uuid4().hex
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        self._pending[req_id] = fut
        try:
            await protocol.write_msg(conn.writer, {
                "kind": protocol.KIND_TOOL_REQ,
                "req_id": req_id,
                "name": name,
                "arguments": arguments,
                "user_id": user_id,
            })
            timeout = config.tool_timeout_seconds + 10
            return await asyncio.wait_for(fut, timeout=timeout)
        except asyncio.TimeoutError:
            self._pending.pop(req_id, None)
            raise RuntimeError(f"'{device_id}' {timeout}s ichida javob bermadi")
        except Exception:
            self._pending.pop(req_id, None)
            raise


async def _safe_send(writer: asyncio.StreamWriter, obj: dict) -> None:
    try:
        await protocol.write_msg(writer, obj)
    except Exception:
        pass


# Global hub instansiyasi (hub rolida main.py tomonidan yaratiladi).
hub: Hub | None = None


def get_hub() -> Hub | None:
    return hub


def set_hub(h: Hub) -> None:
    global hub
    hub = h
