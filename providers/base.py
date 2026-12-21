"""
Barcha LLM providerlar uchun umumiy interfeys.
Har bir provider shu klassdan meros oladi va bir xil metodlarni beradi -
shu tufayli Gemini <-> Grok o'rtasida kod o'zgartirmasdan almashish mumkin.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ToolCall:
    name: str
    arguments: dict
    call_id: str = ""


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    # Monitoring uchun ixtiyoriy maydonlar (eski providerlar ularni to'ldirmasa
    # ham hech narsa buzilmaydi).
    model: str = ""
    usage: dict | None = None


_ERROR_REPLY_MARKERS = (
    "cloud model bilan aloqada muammo",
    "ai model bilan aloqada muammo",
    "backend xatosi:",
    "provider returned error",
)


def looks_like_error_reply(text: str) -> bool:
    """Provider javobi texnik xato matnimi (foydalanuvchiga yuborilmaydi)."""
    value = (text or "").strip()
    if not value.startswith("⚠"):
        return False
    lowered = value.lower()
    return any(marker in lowered for marker in _ERROR_REPLY_MARKERS)


def image_data_url(image: str | bytes, mime: str | None = None) -> str:
    """Rasmni modelga yuboriladigan data-URL ga aylantiradi.

    `image` yo'l (str) yoki xotiradagi baytlar bo'lishi mumkin - baytlar
    diskka yozilmaydi (rasm tushuntirish rejasi, 2.2 va 7.1).
    """
    import base64
    import mimetypes

    if isinstance(image, (bytes, bytearray)):
        data = bytes(image)
        kind = mime or "image/jpeg"
    else:
        with open(image, "rb") as handle:
            data = handle.read()
        kind = mime or mimetypes.guess_type(str(image))[0] or "image/jpeg"
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:{kind};base64,{encoded}"


class LLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        """
        messages: [{"role": "user"/"assistant"/"tool", "content": "...", ...}]
        tools: OpenAI-uslubidagi function schema ro'yxati
        """
        raise NotImplementedError

    @abstractmethod
    def describe_image(self, image_path: str | bytes, prompt: str) -> str:
        """Rasm/skrinshotni tahlil qilib, matn qaytaradi.

        `image_path` fayl yo'li yoki xotiradagi rasm baytlari bo'lishi mumkin.
        """
        raise NotImplementedError

    @abstractmethod
    def transcribe_audio(self, audio_path: str) -> str:
        """Ovozli xabarni matnga aylantiradi."""
        raise NotImplementedError
