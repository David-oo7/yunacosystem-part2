"""
Laptop agent mijozi: cloud'ga O'ZI ulanadi (chiqish tomonga), shuning uchun
router, port ochish yoki ngrok kerak emas.

Ishlash tartibi:
  1. `YUNA_AGENT_URL` ga WebSocket bilan ulanadi (`?token=...`).
  2. Cloud imzolangan so'rov yuboradi: {id, tool, args, ts, sig}.
  3. Agent vositani alohida thread'da bajaradi (event loop bloklanmaydi).
  4. Natijani imzolab qaytaradi.
  5. Uzilsa 5 soniyadan boshlab qayta ulanadi (30 soniyagacha kutish).
"""
from __future__ import annotations

import asyncio
import json
import logging
import platform
import socket
import time
from urllib.parse import quote

from laptop_agent import protocol

logger = logging.getLogger(__name__)

RECONNECT_MIN = 5.0
RECONNECT_MAX = 30.0


def normalize_url(raw: str) -> str:
    """`https://host` -> `wss://host/agent/ws`."""
    url = (raw or "").strip()
    if not url:
        return ""
    if url.startswith("http://"):
        url = "ws://" + url[len("http://"):]
    elif url.startswith("https://"):
        url = "wss://" + url[len("https://"):]
    if not url.startswith(("ws://", "wss://")):
        url = "wss://" + url
    if "/agent/ws" not in url:
        url = url.rstrip("/") + "/agent/ws"
    return url


def allowed_tools() -> set[str]:
    """Ruxsat ro'yxati: `AGENT_ALLOWED_TOOLS` yoki barcha ma'lum vositalar."""
    import os

    raw = os.getenv("AGENT_ALLOWED_TOOLS", "").strip()
    if raw:
        return {item.strip() for item in raw.split(",") if item.strip()}
    from core.tools_schema import TOOLS_SCHEMA

    return {item["function"]["name"] for item in TOOLS_SCHEMA}


def _run_tool(tool: str, args: dict, user_id: int | None) -> str:
    """Vositani bajaradi (to'liq registry, Windows tool'lari bilan)."""
    from core.tools_registry import execute_tool

    return execute_tool(tool, args, user_id)


class LaptopAgent:
    def __init__(
        self,
        url: str,
        token: str,
        secret: str,
        tool_timeout: float = 120.0,
        name: str | None = None,
    ) -> None:
        self.url = normalize_url(url)
        self.token = token
        self.secret = secret
        self.tool_timeout = tool_timeout
        self.name = name or socket.gethostname()
        self.allowed = allowed_tools()

    @property
    def connect_url(self) -> str:
        joiner = "&" if "?" in self.url else "?"
        return f"{self.url}{joiner}token={quote(self.token)}&name={quote(self.name)}"

    async def _handle(self, websocket, raw: str) -> None:
        try:
            message = json.loads(raw)
        except ValueError:
            logger.warning("Agent: noto'g'ri JSON keldi")
            return
        if message.get("type") != "tool":
            return  # hello/ping kabi xizmat xabarlari
        request_id = str(message.get("id") or "")
        try:
            body = protocol.verify_request(message, self.secret)
        except protocol.ProtocolError as exc:
            logger.warning("Agent: so'rov rad etildi (%s)", exc)
            await self._send(
                websocket,
                protocol.sign_response(request_id, False, f"So'rov rad etildi: {exc}", self.secret),
            )
            return

        tool = str(body["tool"])
        args = dict(body.get("args") or {})
        if tool not in self.allowed:
            await self._send(
                websocket,
                protocol.sign_response(request_id, False, f"Ruxsat yo'q: {tool}", self.secret),
            )
            return

        user_id = args.pop("_user_id", None)
        started = time.time()
        try:
            result = await asyncio.to_thread(_run_tool, tool, args, user_id)
            ok = True
        except Exception as exc:  # noqa: BLE001 - agent yiqilmasin
            logger.exception("Agent: %s bajarilmadi", tool)
            result = f"Xato ({tool}): {exc}"
            ok = False
        logger.info(
            "Agent: %s %.1fs (%s)", tool, time.time() - started, "ok" if ok else "xato"
        )
        await self._send(websocket, protocol.sign_response(request_id, ok, result, self.secret))

    async def _send(self, websocket, payload: dict) -> None:
        try:
            await websocket.send(json.dumps(payload, ensure_ascii=False))
        except Exception as exc:  # noqa: BLE001
            logger.warning("Agent: javob yuborilmadi (%s)", exc)

    async def _session(self, websocket) -> None:
        logger.info("Agent: cloud'ga ulandi (%s)", self.url)
        hello = {
            "v": protocol.PROTOCOL_VERSION,
            "type": "hello",
            "name": self.name,
            "platform": platform.platform(),
            "tools": len(self.allowed),
        }
        await self._send(websocket, hello)
        async for raw in websocket:
            await self._handle(websocket, raw if isinstance(raw, str) else raw.decode("utf-8"))

    async def run_forever(self) -> None:
        import websockets

        delay = RECONNECT_MIN
        while True:
            try:
                async with websockets.connect(
                    self.connect_url,
                    ping_interval=20,
                    ping_timeout=20,
                    max_size=8 * 1024 * 1024,
                    open_timeout=20,
                ) as websocket:
                    delay = RECONNECT_MIN
                    await self._session(websocket)
                    logger.warning("Agent: cloud aloqasi uzildi, qayta ulanaman")
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - tarmoq xatosi
                logger.warning("Agent: ulanib bo'lmadi (%s): %s", self.url, exc)
            await asyncio.sleep(delay)
            delay = min(delay * 2, RECONNECT_MAX)
