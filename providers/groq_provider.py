"""
Groq provider - OpenAI-compatible API orqali (https://api.groq.com/openai/v1).
Groq - juda tez inference (Llama, Qwen, gpt-oss modellari).

Tool calling (function calling) qo'llab-quvvatlanadi (masalan
llama-3.3-70b-versatile). Ovoz transkripsiya Whisper orqali.
Vision ham mavjud (llama-4-scout-17b-16e-instruct).

API key olish: https://console.groq.com/keys
"""
import base64
import json
import os

from openai import OpenAI

from providers.base import LLMProvider, LLMResponse, ToolCall

GROQ_BASE_URL = "https://api.groq.com/openai/v1"


class GroqProvider(LLMProvider):
    name = "groq"

    def __init__(self, api_key: str, model_name: str):
        # timeout/max_retries: Groq 429 (rate-limit)da `retry-after` boyicha
        # 40+ soniya kutib qo'ymasligi uchun. Mobil (telefon) so'rov tezkor
        # javob yoki halol xato qaytishi kerak - uzoq kutish timeout'ga olib
        # keladi. Shuning uchun 1 marta qayta urinish va 30s cheklovi.
        self.client = OpenAI(
            api_key=api_key, base_url=GROQ_BASE_URL, timeout=30.0, max_retries=1
        )
        self.model_name = model_name

    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        kwargs = {"model": self.model_name, "messages": messages}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens

        completion = self.client.chat.completions.create(**kwargs)
        choice = completion.choices[0].message

        result = LLMResponse(text=choice.content or "")
        if choice.tool_calls:
            for tc in choice.tool_calls:
                try:
                    args = json.loads(tc.function.arguments)
                except (json.JSONDecodeError, TypeError):
                    args = {}
                result.tool_calls.append(
                    ToolCall(name=tc.function.name, arguments=args, call_id=tc.id)
                )
        return result

    def _prepare_image_b64(self, image: str | bytes, max_side: int, quality: int) -> str:
        """Rasmni kichraytirib JPEG'ga aylantiradi - Groq vision token limitini
        (TPM) buzmasligi uchun. To'liq o'lchamli skrinshot juda ko'p token oladi."""
        import io
        from PIL import Image

        source = io.BytesIO(image) if isinstance(image, (bytes, bytearray)) else image
        with Image.open(source) as im:
            if im.mode not in ("RGB", "L"):
                im = im.convert("RGB")
            im.thumbnail((max_side, max_side), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=quality, optimize=True)
            return base64.b64encode(buf.getvalue()).decode("utf-8")

    def describe_image(self, image_path: str | bytes, prompt: str) -> str:
        # Groq'da vision uchun sinalgan model: qwen
        vision_model = "qwen/qwen3.8-27b"
        # 1-urinish: 1024px; agar limit yana ketsa 768px bilan qayta urinamiz
        for max_side, quality in ((1024, 65), (768, 55)):
            b64 = self._prepare_image_b64(image_path, max_side, quality)
            try:
                completion = self.client.chat.completions.create(
                    model=vision_model,
                    max_tokens=800,
                    messages=[
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt},
                                {
                                    "type": "image_url",
                                    "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
                                },
                            ],
                        }
                    ],
                )
                return completion.choices[0].message.content or ""
            except Exception as e:
                # 413 / "request too large" / TPM limiti - kichikroq rasm bilan qayta urinish
                text = str(e).lower()
                if ("413" in text or "too large" in text or "token" in text
                        or "rate limit" in text or "429" in text):
                    last_err = e
                    continue
                raise
        raise RuntimeError(
            f"Rasm tahlili uchun token limiti yetarli emasdi ({last_err}). "
            "Bir daqiqadan so'ng qayta urinib ko'ring."
        )

    def transcribe_audio(self, audio_path: str, language: str = "uz") -> str:
        # Fayl nomini haqiqiy nomdan olamiz: Telegram og'ini .ogg, tizim
        # audio yozuvi .wav — server content-type'ni shundan aniqlaydi.
        with open(audio_path, "rb") as f:
            kwargs = {
                "file": (os.path.basename(audio_path), f.read(),
                         "application/octet-stream"),
                "model": "whisper-large-v3",
                "response_format": "text",
            }
            if language:                      # None -> tilni o'zi aniqlasin
                kwargs["language"] = language
            result = self.client.audio.transcriptions.create(**kwargs)
        if isinstance(result, str):
            return result.strip()
        return getattr(result, "text", str(result)).strip()
