"""Cloud tomoni: laptop agent bilan bitta WebSocket ulanishi.

Bir vaqtda faqat BITTA agent ulanadi. Cloud tool so'raganda so'rov imzolanadi,
javob `asyncio.Future` orqali kutayotgan thread'ga qaytadi (bot tool'larni
thread'da bajaradi, shuning uchun `call_sync` ham bor).
"""
from __future__ import annotations

import asyncio
import logging
import time

from laptop_agent import protocol

logger = logging.getLogger(__name__)

CLOSE_ALREADY_CONNECTED = 1013


class AgentOffline(RuntimeError):
    """Agent ulanmagan - vosita bajarilmaydi."""


class AgentTimeout(RuntimeError):
    """Agent javob bermadi."""


class AgentHub:
    def __init__(self, secret: str, tool_timeout: float = 90.0) -> None:
        self.secret = secret
        self.tool_timeout = tool_timeout
        self._websocket = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._pending: dict[str, asyncio.Future] = {}
        self._connected_at = 0.0
        self._last_seen = 0.0
        self._name = ""
        self._platform = ""
        self._lock = asyncio.Lock()

    # ---- holat ----

    @property
    def online(self) -> bool:
        return self._websocket is not None

    def status(self) -> dict:
        return {
            "online": self.online,
            "name": self._name,
            "platform": self._platform,
            "connected_seconds": int(time.time() - self._connected_at) if self.online else 0,
            "last_seen_seconds": int(time.time() - self._last_seen) if self._last_seen else None,
            "pending": len(self._pending),
        }

    # ---- ulanish ----

    async def handle(self, websocket) -> None:
        """Bitta agent sessiyasini boshqaradi (FastAPI WebSocket)."""
        await websocket.accept()
        async with self._lock:
            if self._websocket is not None:
                logger.warning("Agent: ikkinchi ulanish rad etildi")
                await websocket.close(
                    code=CLOSE_ALREADY_CONNECTED, reason="agent allaqachon ulangan"
                )
                return
            self._websocket = websocket
            self._loop = asyncio.get_running_loop()
            self._connected_at = time.time()
            self._last_seen = self._connected_at

        logger.info("Agent ulandi")
        try:
            async for raw in websocket.iter_json():
                await self._on_message(raw)
        except Exception as exc:  # noqa: BLE001 - uzilish normal holat
            logger.info("Agent aloqasi yopildi: %s", exc)
        finally:
            async with self._lock:
                if self._websocket is websocket:
                    self._websocket = None
                    self._name = ""
                    self._platform = ""
            for future in list(self._pending.values()):
                if not future.done():
                    future.set_exception(AgentOffline("agent uzildi"))
            self._pending.clear()
            logger.warning("Agent oflayn")

    async def _on_message(self, message: dict) -> None:
        self._last_seen = time.time()
        kind = message.get("type")
        if kind == "hello":
            self._name = str(message.get("name") or "")
            self._platform = str(message.get("platform") or "")
            logger.info(
                "Agent tanishdi: %s (%s), %s ta vosita",
                self._name or "?",
                self._platform or "?",
                message.get("tools", "?"),
            )
            return
        if kind == "ping":
            await self._send({"v": protocol.PROTOCOL_VERSION, "type": "pong"})
            return
        if kind != "result":
            return

        request_id = str(message.get("id") or "")
        future = self._pending.pop(request_id, None)
        if future is None or future.done():
            return
        try:
            body = protocol.verify_response(message, self.secret, expected_id=request_id)
        except protocol.ProtocolError as exc:
            future.set_exception(AgentOffline(f"agent javobi rad etildi: {exc}"))
            return
        future.set_result(
            (bool(body.get("ok")), str(body.get("result") or ""))
        )

    async def _send(self, payload: dict) -> None:
        websocket = self._websocket
        if websocket is None:
            raise AgentOffline("agent ulanmagan")
        await websocket.send_json(payload)

    # ---- vosita so'rovi ----

    async def call(self, tool: str, arguments: dict, user_id: int | None = None) -> str:
        if self._websocket is None:
            raise AgentOffline("Kompyuter oflayn")
        request_id = protocol.new_request_id()
        request = protocol.sign_request(tool, arguments or {}, self.secret, request_id)
        future: asyncio.Future = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        try:
            await self._send(request)
            ok, result = await asyncio.wait_for(future, timeout=self.tool_timeout)
        except asyncio.TimeoutError as exc:
            raise AgentTimeout(
                f"Kompyuter {int(self.tool_timeout)} soniyada javob bermadi"
            ) from exc
        finally:
            self._pending.pop(request_id, None)
        if not ok:
            return result if result.startswith("Xato") else f"Xato ({tool}): {result}"
        return result

    def call_sync(self, tool: str, arguments: dict, user_id: int | None = None) -> str:
        """Thread'dan chaqirish uchun (bot tool'larni thread'da bajaradi)."""
        loop = self._loop
        if loop is None or self._websocket is None:
            raise AgentOffline("Kompyuter oflayn")
        future = asyncio.run_coroutine_threadsafe(
            self.call(tool, arguments, user_id), loop
        )
        try:
            return future.result(timeout=self.tool_timeout + 10)
        except AgentOffline:
            raise
        except Exception as exc:  # noqa: BLE001
            raise AgentTimeout(str(exc)) from exc
