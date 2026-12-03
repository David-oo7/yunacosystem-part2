"""Agent mijozi: hub'ga chiquvchi TCP ulanish ochadi va buyruqlarni bajaradi.

Agent - boshqa laptoplarda ishlaydigan yengil jarayon: Telegram yo'q, LLM
kalitlari yo'q. Faqat hub'dan TOOL_REQ oladi, `execute_tool(...)`ni MAHALLIY
 bajaradi, natijani (va fayl bo'lsa uning baytlarini base64) TOOL_RESP qilib
qaytaradi. Uzoqlashuvda avtomatik qayta ulanadi (chekli exponential backoff).

Telegram yoki provider modullari bu yerga HECH QACHON import qilinmaydi.
"""
import asyncio
import base64
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from core.config import config
from core.tools_registry import FILE_SEND_TOOLS, execute_tool
from net import protocol

logger = logging.getLogger(__name__)

_HEARTBEAT_INTERVAL = 10.0
_MAX_BACKOFF = 60.0

# Tool'larni bloklamaslik uchun alohida thread pool.
_exec_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="agent-tool")


def _read_file_b64(path: str) -> list[dict]:
    """Agar path mavjud fayl bo'lsa, baytlarini base64 qilib bitta element ro'yxatini qaytaradi."""
    try:
        if path and os.path.isfile(path):
            with open(path, "rb") as f:
                data = f.read()
            name = os.path.basename(path)
            return [{"name": name, "b64": base64.b64encode(data).decode("ascii")}]
    except Exception as e:
        logger.warning("Agent: fayl o'qish xatosi (%s): %s", path, e)
    return []


async def _handle_tool_req(writer: asyncio.StreamWriter, msg: dict) -> None:
    req_id = msg.get("req_id")
    name = msg.get("name", "")
    arguments = msg.get("arguments") or {}
    user_id = msg.get("user_id")
    loop = asyncio.get_running_loop()
    try:
        result = await loop.run_in_executor(
            _exec_pool, lambda: execute_tool(name, arguments, user_id)
        )
    except Exception as e:  # execute_tool odatda o'zi xato matn qaytaradi
        logger.exception("Agent: tool bajarilmadi: %s", name)
        await _safe_send(writer, {
            "kind": protocol.KIND_TOOL_RESP,
            "req_id": req_id,
            "result": f"Xato ({name}): {e}",
            "files": [],
        })
        return

    files: list[dict] = []
    # Fayl yuboradigan tool'larda natija - mahalliy fayl yo'li. Uni o'qib beramiz.
    if name in FILE_SEND_TOOLS and not str(result).startswith("Xato"):
        files = _read_file_b64(str(result))

    await _safe_send(writer, {
        "kind": protocol.KIND_TOOL_RESP,
        "req_id": req_id,
        "result": str(result),
        "files": files,
    })


async def _safe_send(writer: asyncio.StreamWriter, obj: dict) -> None:
    try:
        await protocol.write_msg(writer, obj)
    except Exception as e:
        logger.warning("Agent: yuborib bo'lmadi: %s", e)


async def _heartbeat(writer: asyncio.StreamWriter, stop: threading.Event) -> None:
    while not stop.is_set():
        await asyncio.sleep(_HEARTBEAT_INTERVAL)
        if stop.is_set():
            break
        await _safe_send(writer, {"kind": protocol.KIND_HEARTBEAT})


async def _session(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> bool:
    """Bitta ulanish seansini yuritadi. True - normallik uzildi (tez qayta ulanish),
    False - token rad etildi (kutilish kerak)."""
    await protocol.write_msg(writer, {
        "kind": protocol.KIND_HELLO,
        "token": config.agent_token,
        "device_id": config.device_id,
        "name": config.device_name,
    })
    ack = await protocol.read_msg(reader)
    if not ack or ack.get("kind") != protocol.KIND_HELLO_ACK or not ack.get("ok"):
        reason = (ack or {}).get("reason", "yaroqsiz HELLO_ACK")
        logger.error("Agent: hub rad etdi: %s", reason)
        if "token" in str(reason).lower():
            # Token xato - qayta urinish foydasiz, seansni to'xtatamiz.
            return False
        return True

    logger.info("Agent: hub'ga ulandi (%s:%s)", config.hub_host, config.hub_port)
    stop = threading.Event()
    hb = asyncio.create_task(_heartbeat(writer, stop))
    try:
        while True:
            try:
                msg = await protocol.read_msg(reader)
            except protocol.ProtocolError as e:
                logger.warning("Agent: protokol xatosi: %s", e)
                break
            if msg is None:
                logger.info("Agent: hub uzildi (EOF)")
                break
            kind = msg.get("kind")
            if kind == protocol.KIND_TOOL_REQ:
                # Tool'ni parallel bajarish uchun task ochamiz (heartbeat to'xtamasligi uchun).
                asyncio.create_task(_handle_tool_req(writer, msg))
            else:
                logger.debug("Agent: kutilmagan xabar: %s", kind)
    finally:
        stop.set()
        hb.cancel()
    return True


async def _run_once() -> None:
    if not config.hub_host:
        raise RuntimeError("Agent uchun HUB_HOST to'ldirilmagan (.env)")
    if not config.agent_token:
        raise RuntimeError("Agent uchun AGENT_TOKEN to'ldirilmagan (.env)")
    reader, writer = await asyncio.open_connection(config.hub_host, config.hub_port)
    try:
        keep_retrying = await _session(reader, writer)
        if not keep_retrying:
            # Token rad etildi: tez qayta ulanib server'ni bombard qilmaslik uchun kutamiz.
            logger.error("Agent: token rad etildi. AGENT_TOKEN'ni tekshiring. Qayta urilmaydi.")
            while True:
                await asyncio.sleep(_MAX_BACKOFF)
    finally:
        try:
            writer.close()
        except Exception:
            pass


def run_forever() -> None:
    """Agent'ni bloklovchi rejimda doim ishga tushiradi (main.py'dan chaqiriladi)."""
    if not config.hub_host or not config.agent_token:
        raise RuntimeError(
            "Agent roli uchun HUB_HOST va AGENT_TOKEN .env'da to'ldirilishi shart."
        )
    backoff = 2.0
    logger.info("Agent ishga tushdi. Hub: %s:%s", config.hub_host, config.hub_port)
    while True:
        try:
            asyncio.run(_run_once())
            backoff = 2.0  # muvaffaqiyatli seansdan keyin qayta tiklash
        except KeyboardInterrupt:
            logger.info("Agent to'xtatildi (Ctrl+C)")
            return
        except Exception as e:
            logger.warning("Agent seansida xato: %s - qayta ulanilmoqda", e)
        logger.info("Agent %0.1fs dan keyin qayta ulanadi", backoff)
        time.sleep(backoff)
        backoff = min(backoff * 2, _MAX_BACKOFF)
