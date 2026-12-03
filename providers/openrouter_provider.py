"""
OpenRouter provider - OpenAI-compatible endpoint orqali (https://openrouter.ai).
OpenRouter orqali bitta API key bilan ko'plab modellarga (GPT, Claude, Llama,
Gemini va h.k.) kirish mumkin. Model nomi config.yaml dagi `openrouter_model`
orqali tanlanadi (masalan "openai/gpt-4o-mini", "anthropic/claude-sonnet-4.5",
"google/gemini-2.0-flash-001" va hokazo - to'liq ro'yxat https://openrouter.ai/models).
"""
import json
from openai import OpenAI
from providers.base import LLMProvider, LLMResponse, ToolCall

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


class OpenRouterProvider(LLMProvider):
    name = "openrouter"

    def __init__(self, api_key: str, model_name: str, timeout: float | None = None,
                 max_retries: int | None = None):
        # OpenRouter tavsiyasiga ko'ra HTTP-Referer va X-Title header'lari
        # ixtiyoriy, lekin so'rovlarni to'g'ri identifikatsiya qilishga yordam beradi.
        # timeout/max_retries - router uchun: SDK o'zi uzoq qayta urinmasin,
        # model almashtirishni router boshqarsin.
        client_kwargs = {
            "api_key": api_key,
            "base_url": OPENROUTER_BASE_URL,
            "default_headers": {
                "HTTP-Referer": "https://github.com/David-oo7",
                "X-Title": "Doston Personal AI Agent",
            },
        }
        if timeout is not None:
            client_kwargs["timeout"] = timeout
        if max_retries is not None:
            client_kwargs["max_retries"] = max_retries
        self.client = OpenAI(**client_kwargs)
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

        result = LLMResponse(
            text=choice.content or "",
            model=getattr(completion, "model", "") or self.model_name,
        )
        usage = getattr(completion, "usage", None)
        if usage is not None:
            result.usage = {
                "prompt_tokens": getattr(usage, "prompt_tokens", 0) or 0,
                "completion_tokens": getattr(usage, "completion_tokens", 0) or 0,
                "total_tokens": getattr(usage, "total_tokens", 0) or 0,
            }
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
        from providers.base import image_data_url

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
            "OpenRouter orqali audio transkripsiya qo'llab-quvvatlanmaydi. "
            "Ovozli xabarlar uchun GROQ_API_KEY ishlating."
        )
