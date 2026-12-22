"""
Yuna backend (Render) providerga ulanish.

Bu provider lokal Windows ilovasini (va kompanionni) bulutdagi yagona
Yuna backend'iga ulaydi. Backend OpenAI-mos `/v1/chat/completions`
uchi beradi, shuning uchun bu yerda ham xuddi shu kontrakt ishlatiladi.

Yoqish (lokal `.env` da, config.yaml'ni o'zgartirmasdan):

    YUNA_ACTIVE_PROVIDER=yuna_backend
    YUNA_BACKEND_URL=https://yuna-backend-suc3.onrender.com
    BACKEND_API_KEY=<backend API kaliti>

`YUNA_ACTIVE_PROVIDER` env orqali berilgani muhim: bulutdagi backend
`config.yaml` ni ham o'qiydi. Agar u yerda `yuna_backend` yozilsa, backend
o'z-o'ziga so'rov yuborib qolishi mumkin (cheksiz aylanma); cloud/server
rejimda kod buni to'sadi (core/config.py).
"""
from __future__ import annotations

import json
import logging
import os

import httpx

from providers.base import LLMProvider, LLMResponse, ToolCall, looks_like_error_reply

DEFAULT_BASE_URL = "https://yuna-backend-suc3.onrender.com"
DEFAULT_MODEL = "yuna"

logger = logging.getLogger(__name__)


class YunaBackendProvider(LLMProvider):
    """Bulutdagi Yuna backend'i bilan ishlaydigan LLM provider."""

    name = "yuna_backend"

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        api_key: str = "",
        model: str = DEFAULT_MODEL,
        timeout: float = 55.0,
        transport: httpx.BaseTransport | None = None,
    ):
        self.base_url = (base_url or DEFAULT_BASE_URL).strip().rstrip("/")
        self.api_key = (api_key or "").strip()
        self.model = (model or DEFAULT_MODEL).strip() or DEFAULT_MODEL
        self.timeout = timeout
        self._transport = transport
        self.origin = os.getenv("YUNA_BACKEND_ORIGIN", "").strip()

    # -- yordamchilar -------------------------------------------------------

    def set_origin(self, origin: str) -> None:
        """So'rov manbasini belgilaydi (masalan, 'userbot')."""
        self.origin = (origin or "").strip()

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if self.origin:
            headers["X-Yuna-Origin"] = self.origin
        return headers

    def _client(self) -> httpx.Client:
        kwargs: dict = {"timeout": self.timeout}
        if self._transport is not None:
            kwargs["transport"] = self._transport
        return httpx.Client(**kwargs)

    # -- LLMProvider --------------------------------------------------------

    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        payload: dict = {
            "model": self.model,
            "messages": messages,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        try:
            with self._client() as client:
                response = client.post(
                    self._url("/v1/chat/completions"),
                    json=payload,
                    headers=self._headers(),
                )
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code if exc.response is not None else 0
            detail = exc.response.text[:300] if exc.response is not None else ""
            # 503 - AI javob bera olmadi; xato sifatida ko'rsatamiz, shunda
            # userbot/kompanion lokal javobga o'tadi.
            raise RuntimeError(
                f"Yuna backend xatosi ({status}): {detail}"
            ) from exc
        except httpx.HTTPError as exc:
            raise RuntimeError(f"Yuna backendga ulanib bo'lmadi: {exc}") from exc

        choice = (data.get("choices") or [{}])[0] or {}
        message = choice.get("message") or {}
        content = (message.get("content") or "").strip()
        if looks_like_error_reply(content):
            logger.warning("Yuna backend AI xato javobi qaytardi (yuborilmaydi)")
            raise RuntimeError("Yuna backend: AI xato javobi qaytardi")
        result = LLMResponse(
            text=content,
            model=data.get("model") or self.model,
        )

        for index, call in enumerate(message.get("tool_calls") or []):
            function = call.get("function") or {}
            try:
                arguments = json.loads(function.get("arguments") or "{}")
            except (json.JSONDecodeError, TypeError):
                arguments = {}
            result.tool_calls.append(
                ToolCall(
                    name=function.get("name") or "",
                    arguments=arguments,
                    call_id=call.get("id") or f"call_{index}",
                )
            )

        usage = data.get("usage") or {}
        if usage:
            result.usage = {
                "prompt_tokens": usage.get("prompt_tokens", 0) or 0,
                "completion_tokens": usage.get("completion_tokens", 0) or 0,
                "total_tokens": usage.get("total_tokens", 0) or 0,
            }
        return result

    def describe_image(self, image_path: str | bytes, prompt: str) -> str:
        """Rasmni backend'ning `/api/v1/vision` yo'li orqali tahlil qiladi.

        Eski deploy'da bu yo'l yo'q (404) - u holda NotImplementedError
        ko'tariladi va vision zanjiri keyingi modelga o'tadi, shunda bot
        rasmga aloqasiz matnni "javob" deb qabul qilib qolmaydi.
        """
        from providers.base import image_data_url

        payload = {"image": image_data_url(image_path), "prompt": prompt}
        try:
            with self._client() as client:
                response = client.post(
                    self._url("/api/v1/vision"),
                    json=payload,
                    headers=self._headers(),
                )
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code if exc.response is not None else 0
            if status == 404:
                raise NotImplementedError(
                    "Yuna backendda rasm tahlili yo'q (backend qayta deploy qilinishi kerak)"
                ) from exc
            detail = exc.response.text[:300] if exc.response is not None else ""
            raise RuntimeError(
                f"Yuna backend vision xatosi ({status}): {detail}"
            ) from exc
        except httpx.HTTPError as exc:
            raise RuntimeError(f"Yuna backendga ulanib bo'lmadi: {exc}") from exc
        return (data.get("text") or "").strip()

    def transcribe_audio(self, audio_path: str) -> str:
        raise NotImplementedError(
            "Yuna backend audio transkripsiyani qo'llab-quvvatlamaydi. "
            "Ovozli xabarlar uchun GROQ_API_KEY ishlating."
        )
