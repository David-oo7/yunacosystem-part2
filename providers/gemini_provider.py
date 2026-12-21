"""
Gemini (Google) provider - OpenAI-compatible endpoint orqali.
Google rasmiy mosligi: https://generativelanguage.googleapis.com/v1beta/openai/

Tool calling (function calling), vision (skrinshot tahlili) va ko'p bosqichli
agentic sikl to'liq qo'llab-quvvatlanadi. Model nomi config.yaml dagi
`gemini_model` orqali tanlanadi (masalan "gemini-3.5-flash-lite").

API key olish: https://aistudio.google.com/apikey
"""
import json

from openai import OpenAI

from providers.base import LLMProvider, LLMResponse, ToolCall, image_data_url

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model_name: str, base_url: str | None = None):
        self.client = OpenAI(api_key=api_key, base_url=base_url or GEMINI_BASE_URL)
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

    def describe_image(self, image_path: str | bytes, prompt: str) -> str:
        url = image_data_url(image_path)

        completion = self.client.chat.completions.create(
            model=self.model_name,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": url}},
                    ],
                }
            ],
        )
        return completion.choices[0].message.content or ""

    def transcribe_audio(self, audio_path: str) -> str:
        raise NotImplementedError(
            "Ovoz transkripsiya uchun GROQ_API_KEY'ni .env'ga qo'ying "
            "(Groq Whisper tezkor va aniqroq)."
        )
