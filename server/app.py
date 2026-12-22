"""
Yuna — Windows va Telegram uchun backend server (FastAPI).

Bir jarayonda:
  - REST API (`/api/v1/...`) — Windows kompanion va tashqi mijozlar uchun.
  - WebSocket (`/ws/chat`) — real-time suhbat.
  - Telegram bot — server ishga tushganda avtomatik (polling yoki webhook).

Ishga tushirish:
    python -m server
    # yoki
    AELIRA_ROLE=server python main.py
"""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from core.config import config
from server import service

# Root logger: konsol (Render logi) + memory/bot.log. Busiz handler ichidagi
# xato traceback'i Render logida ko'rinmay qoladi.
from core.logging_setup import setup_logging

setup_logging()

logger = logging.getLogger(__name__)


class ChatRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=8000)
    user_id: int | None = None
    origin: str = "api"


class ChatResponse(BaseModel):
    text: str
    user_id: int
    source: str = "llm"
    needs_confirmation: dict | None = None
    files: list[str] = Field(default_factory=list)
    unsupported_action: str | None = None


class ConfirmRequest(BaseModel):
    confirmation_id: str
    approved: bool
    user_id: int | None = None


class OpenAIChatRequest(BaseModel):
    """OpenAI-mos `/v1/chat/completions` so'rovi (Windows mijozlar/userbot)."""

    model: str = "yuna"
    messages: list[dict] = Field(default_factory=list)
    temperature: float | None = None
    stream: bool = False
    tools: list[dict] | None = None
    tool_choice: str | dict | None = None
    user: str | None = None


class VisionRequest(BaseModel):
    """Rasm tahlili so'rovi: data-URL rasm + savol."""

    image: str = Field(..., min_length=32, max_length=12_000_000)
    prompt: str = Field(default="", max_length=8000)


def _extract_token(authorization: str | None, x_api_key: str | None) -> str:
    if x_api_key:
        return x_api_key.strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return ""


def require_api_key(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> None:
    expected = config.backend_api_key
    if not expected:
        return  # kalit sozlanmagan - faqat lokal ishlatish uchun
    supplied = _extract_token(authorization, x_api_key)
    if not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="API kaliti noto'g'ri")


def require_cron_or_api_key(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> None:
    """Cron (`CRON_SECRET`) yoki `BACKEND_API_KEY` orqali himoya."""
    cron_secret = os.getenv("CRON_SECRET", "").strip()
    api_key = config.backend_api_key
    if not cron_secret and not api_key:
        return
    supplied = _extract_token(authorization, x_api_key)
    if cron_secret and supplied and hmac.compare_digest(supplied, cron_secret):
        return
    if api_key and supplied and hmac.compare_digest(supplied, api_key):
        return
    raise HTTPException(status_code=401, detail="Cron autentifikatsiyasi rad etildi")


def _resolve_user(user_id: int | None) -> int:
    uid = config.backend_default_user_id if user_id is None else int(user_id)
    allowed = config.allowed_user_ids
    if allowed and uid not in allowed:
        raise HTTPException(status_code=403, detail="Ruxsat etilmagan foydalanuvchi")
    return uid


def _openai_completion(
    text: str,
    tool_calls: list[dict] | None,
    model: str,
    completion_id: str,
    created: int,
) -> dict:
    message: dict = {"role": "assistant", "content": text}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return {
        "id": completion_id,
        "object": "chat.completion",
        "created": created,
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": message,
                "finish_reason": "tool_calls" if tool_calls else "stop",
            }
        ],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


def _openai_stream(text: str, model: str, completion_id: str, created: int):
    """Oddiy (bitta bo'lakli) SSE oqim — OpenAI-mos mijozlar uchun."""
    chunk = {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model,
        "choices": [
            {
                "index": 0,
                "delta": {"role": "assistant", "content": text},
                "finish_reason": "stop",
            }
        ],
    }
    yield "data: " + json.dumps(chunk, ensure_ascii=False) + "\n\n"
    yield "data: [DONE]\n\n"


@asynccontextmanager
async def lifespan(app: FastAPI):
    if config.cloud_mode and not config.backend_api_key:
        raise RuntimeError(
            "BACKEND_API_KEY bo'sh - cloud server API kalitsiz ishga tushmaydi"
        )
    # Cloud (Render) rejimida SQLite faqat /tmp da yoziladi.
    if config.cloud_mode and not config.supabase_configured:
        config._data = {**config._data, "db_path": "/tmp/yuna-agent.db"}
    try:
        from memory import db, layered_memory

        db.init_db()
        layered_memory.ensure_schema()
    except Exception:
        logger.exception("Ma'lumotlar bazasini tayyorlab bo'lmadi")

    bot_runner = None
    if config.bot_in_process:
        # Telegram bot — server bilan birga (cloud'da BOT_IN_CLOUD=1 bilan).
        from server.bot_runner import BotRunner

        bot_runner = BotRunner()
        await bot_runner.start()

    # Cloud rejim: vositalar laptop agent orqali bajariladi (agent ulanmasa
    # "Kompyuter oflayn" javobi qaytadi).
    hub = getattr(app.state, "agent_hub", None)
    if hub is not None and config.agent_bridge:
        from core import tool_bridge

        tool_bridge.set_remote(hub.call_sync)

    app.state.bot_runner = bot_runner

    # Kuzatuv: backend userbot'ni kuzatadi (o'zini restart qilmaydi).
    try:
        from cloud import watchdog as watchdog_module

        watchdog_module.start_watchdog()
    except Exception:  # noqa: BLE001 - kuzatuv API'ni yiqitmasin
        logger.exception("Watchdog'ni ishga tushirib bo'lmadi")
    try:
        yield
    finally:
        from core import tool_bridge

        try:
            from cloud import watchdog as watchdog_module

            watchdog_module.stop_watchdog()
        except Exception:  # noqa: BLE001
            pass
        tool_bridge.set_remote(None)
        if bot_runner is not None:
            await bot_runner.stop()


def create_app() -> FastAPI:
    application = FastAPI(
        title="Yuna Backend",
        description="Windows ilovalari va userbot uchun API + Telegram bot.",
        version="1.0.0",
        lifespan=lifespan,
    )
    # Agent shlyuzi: token bo'lmasa o'chirilgan (xavfsiz sukut).
    if config.agent_token:
        from cloud.agent_hub import AgentHub

        application.state.agent_hub = AgentHub(
            config.agent_secret, tool_timeout=config.agent_tool_timeout
        )
    else:
        application.state.agent_hub = None

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/")
    def root():
        return {
            "service": "yuna-backend",
            "mode": "cloud" if config.cloud_mode else "full",
            "docs": "/docs",
            "health": "/health",
            "chat": "/api/v1/chat",
            "openai_chat": "/v1/chat/completions",
            "openai_models": "/v1/models",
            "websocket": "/ws/chat",
        }

    @application.get("/health")
    def health(request: Request):
        payload = service.health()
        payload["provider_guard"] = config.provider_guard_active
        runner = getattr(request.app.state, "bot_runner", None)
        payload["bot"] = runner.status() if runner is not None else {
            "running": False,
            "mode": "webhook" if config.cloud_mode and config.telegram_token else "off",
        }
        hub = getattr(request.app.state, "agent_hub", None)
        if hub is not None:
            payload["agent"] = hub.status()
            payload["agent_bridge"] = config.agent_bridge
        try:
            from cloud import watchdog

            payload["watchdog"] = watchdog.status_snapshot()
        except Exception:  # noqa: BLE001 - health javobi yiqilmasin
            payload["watchdog"] = {"enabled": False}
        return payload

    @application.post(
        "/api/v1/chat",
        response_model=ChatResponse,
        dependencies=[Depends(require_api_key)],
    )
    async def chat(payload: ChatRequest):
        user_id = _resolve_user(payload.user_id)
        result = await asyncio.to_thread(
            service.chat, user_id, payload.text, payload.origin
        )
        return ChatResponse(**result)

    # --- OpenAI-mos ko'prik: Windows mijoz + userbot provayderi ----
    @application.get("/v1/models")
    def openai_models():
        return {
            "object": "list",
            "data": [
                {
                    "id": "yuna",
                    "object": "model",
                    "created": 0,
                    "owned_by": "yuna",
                }
            ],
        }

    @application.post(
        "/v1/chat/completions",
        dependencies=[Depends(require_api_key)],
    )
    async def openai_chat(
        payload: OpenAIChatRequest,
        x_yuna_origin: str = Header(default="", alias="X-Yuna-Origin"),
    ):
        user_id = _resolve_user(None)
        origin = (x_yuna_origin or "api").strip().lower()[:32] or "api"
        try:
            result = await asyncio.to_thread(
                service.openai_chat,
                payload.messages,
                user_id,
                payload.tools,
                payload.model or "yuna",
                origin,
            )
        except service.LLMUnavailableError as exc:
            logger.warning("AI javob bera olmadi (503): %s", str(exc)[:200])
            raise HTTPException(
                status_code=503, detail="AI xizmati vaqtincha ishlamayapti"
            ) from exc
        completion_id = "chatcmpl-" + uuid.uuid4().hex
        created = int(time.time())
        model = result.get("model") or payload.model or "yuna"
        text = result.get("text") or ""
        tool_calls = result.get("tool_calls") or []

        if payload.stream:
            return StreamingResponse(
                _openai_stream(text, model, completion_id, created),
                media_type="text/event-stream",
            )
        return _openai_completion(text, tool_calls, model, completion_id, created)

    @application.post(
        "/api/v1/vision",
        dependencies=[Depends(require_api_key)],
    )
    async def vision_describe(payload: VisionRequest):
        """Rasmni backend'dagi vision model bilan tahlil qiladi.

        Windows mijozlari rasmni shu yo'l orqali yuboradi; backenda
        rasm ko'riladi, mijozda vision API kaliti kerak bo'lmaydi.
        """
        try:
            text = await asyncio.to_thread(
                service.describe_image, payload.image, payload.prompt
            )
        except Exception as exc:  # noqa: BLE001 - mijozga umumiy xabar
            logger.warning("Rasm tahlili bajarilmadi: %s", str(exc)[:200])
            raise HTTPException(status_code=502, detail="Rasm tahlil qilinmadi") from exc
        return {"text": text, "source": "vision"}

    @application.post(
        "/api/v1/confirm",
        dependencies=[Depends(require_api_key)],
    )
    async def confirm(payload: ConfirmRequest):
        user_id = _resolve_user(payload.user_id)
        text = await asyncio.to_thread(
            service.confirm, user_id, payload.confirmation_id, payload.approved
        )
        return {"text": text, "user_id": user_id}

    @application.get(
        "/api/v1/history",
        dependencies=[Depends(require_api_key)],
    )
    async def history(user_id: int, limit: int = 20):
        uid = _resolve_user(user_id)
        messages = await asyncio.to_thread(service.history, uid, limit)
        return {"user_id": uid, "messages": messages}

    @application.api_route(
        "/api/v1/cron/memory-rollup",
        methods=["GET", "POST"],
        dependencies=[Depends(require_cron_or_api_key)],
    )
    async def cron_memory_rollup(batch_size: int = 15, date: str | None = None):
        return await asyncio.to_thread(service.memory_rollup, batch_size, date)

    @application.get(
        "/api/v1/memory/daily",
        dependencies=[Depends(require_api_key)],
    )
    async def get_daily_memory(user_id: int | None = None, date: str | None = None):
        uid = _resolve_user(user_id)
        item = await asyncio.to_thread(service.get_daily_memory, uid, date)
        return {"user_id": uid, "daily_memory": item}

    @application.delete(
        "/api/v1/memory/daily",
        dependencies=[Depends(require_api_key)],
    )
    async def delete_daily_memory(date: str, user_id: int | None = None):
        uid = _resolve_user(user_id)
        deleted = await asyncio.to_thread(service.delete_daily_memory, uid, date)
        return {"user_id": uid, "date": date, "deleted": deleted}

    @application.get(
        "/api/v1/memory/monthly",
        dependencies=[Depends(require_api_key)],
    )
    async def get_monthly_memories(user_id: int | None = None, limit: int = 12):
        uid = _resolve_user(user_id)
        items = await asyncio.to_thread(service.list_monthly_memories, uid, limit)
        return {"user_id": uid, "monthly_memories": items}

    @application.delete(
        "/api/v1/memory/monthly",
        dependencies=[Depends(require_api_key)],
    )
    async def delete_monthly_memory(year: int, month: int, user_id: int | None = None):
        uid = _resolve_user(user_id)
        deleted = await asyncio.to_thread(service.delete_monthly_memory, uid, year, month)
        return {"user_id": uid, "year": year, "month": month, "deleted": deleted}

    @application.post("/api/v1/telegram/webhook/{secret}")
    async def telegram_webhook(secret: str, request: Request):
        if not hmac.compare_digest(secret, config.telegram_webhook_secret):
            raise HTTPException(status_code=404, detail="Not found")
        payload = await request.json()
        runner = getattr(request.app.state, "bot_runner", None)
        if runner is not None and runner.running:
            try:
                await runner.process_update(payload)
            except Exception:
                logger.exception("Telegram update'ini qayta ishlash xatosi")
            return {"ok": True}
        # Cloud rejim: minimal webhook bot.
        from server import cloud_telegram

        return cloud_telegram.handle_update(payload)

    @application.websocket("/agent/ws")
    async def agent_socket(websocket: WebSocket):
        """Laptop agent ulanishi. Token bilan himoyalangan, bitta agent."""
        hub = getattr(application.state, "agent_hub", None)
        expected = config.agent_token
        supplied = (
            websocket.query_params.get("token")
            or websocket.headers.get("x-agent-token")
            or ""
        )
        if hub is None or not expected:
            await websocket.close(code=1011, reason="agent sozlanmagan")
            return
        if not supplied or not hmac.compare_digest(supplied, expected):
            await websocket.close(code=1008, reason="token noto'g'ri")
            return
        await hub.handle(websocket)

    @application.websocket("/ws/chat")
    async def websocket_chat(websocket: WebSocket):
        expected = config.backend_api_key
        supplied = (
            websocket.query_params.get("token")
            or websocket.headers.get("x-api-key")
            or ""
        )
        if expected and not hmac.compare_digest(supplied, expected):
            await websocket.close(code=1008)
            return
        try:
            user_id = int(websocket.query_params.get("user_id") or config.backend_default_user_id)
        except ValueError:
            await websocket.close(code=1008)
            return
        if config.allowed_user_ids and user_id not in config.allowed_user_ids:
            await websocket.close(code=1008)
            return

        await websocket.accept()
        try:
            while True:
                data = await websocket.receive_json()
                if data.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})
                    continue
                text = str(data.get("text") or "").strip()
                if not text:
                    await websocket.send_json({"type": "error", "text": "Xabar bo'sh."})
                    continue
                result = await asyncio.to_thread(
                    service.chat, user_id, text, data.get("origin") or "websocket"
                )
                await websocket.send_json({"type": "chat", **result})
        except WebSocketDisconnect:
            return
        except Exception:
            logger.exception("WebSocket suhbati xatosi")
            try:
                await websocket.close(code=1011)
            except Exception:
                pass

    return application


app = create_app()


def run() -> None:
    if config.cloud_mode and not config.backend_api_key:
        raise SystemExit(
            "BACKEND_API_KEY bo'sh - cloud server API kalitsiz ishga tushmaydi"
        )
    import uvicorn

    uvicorn.run(
        "server.app:app",
        host=config.backend_host,
        port=config.backend_port,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    run()
