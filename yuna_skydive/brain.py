"""Aql qismi: Gemini vision modeliga skrinshot yuborib bitta JSON harakat oladi.

- Javob JSON ekanligi tekshiriladi (```json kod bloklari ham tozalanadi).
- Harakat sxemasi bo'yicha validatsiya qilinadi.
- JSON buzuq bo'lsa 2 marta qayta so'raladi, keyin "fail" harakati qaytadi.
- API xatosida 1s, 3s, 7s kutib qayta uriniladi, keyin `BrainError`.
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass

from . import prompts

logger = logging.getLogger("yuna_skydive")

ALLOWED_ACTIONS = set(prompts.ACTION_NAMES)
MAX_TEXT_LEN = 2000
MAX_THOUGHT_LEN = 1000
MAX_HISTORY = 8
JSON_RETRIES = 2
API_RETRY_WAITS = (1.0, 3.0, 7.0)


class BrainError(Exception):
    """AI model bilan aloqa xatosi (agent xavfsiz to'xtaydi)."""


class ActionValidationError(Exception):
    """Model harakati sxemaga mos emas."""


@dataclass
class Action:
    """Model qaytargan bitta harakat (JSON sxemasiga mos)."""

    thought: str = ""
    action: str = ""
    x: int | None = None
    y: int | None = None
    x2: int | None = None
    y2: int | None = None
    text: str = ""
    keys: list[str] | None = None
    amount: int | None = None
    seconds: float | None = None
    window_title: str = ""
    label: str = ""
    radius: int | None = None
    needs_confirm: bool = False
    reason: str = ""

    def signature(self) -> tuple:
        """Takror aniqlash uchun qisqa kalit."""
        return (
            self.action,
            self.x,
            self.y,
            self.x2,
            self.y2,
            (self.text or "").strip(),
            tuple(self.keys or []),
            self.amount,
            self.seconds,
            (self.window_title or "").strip().lower(),
        )

    def summary(self) -> str:
        """Tasdiq matni uchun qisqa tavsif."""
        parts = [self.action]
        if self.x is not None and self.y is not None:
            parts.append(f"({self.x},{self.y})")
        if self.x2 is not None and self.y2 is not None:
            parts.append(f"-> ({self.x2},{self.y2})")
        if self.text:
            preview = self.text if len(self.text) <= 80 else self.text[:80] + "..."
            parts.append(f"matn: «{preview}»")
        if self.keys:
            parts.append("tugmalar: " + "+".join(self.keys))
        if self.amount is not None:
            parts.append(f"miqdor: {self.amount}")
        if self.window_title:
            parts.append(f"oyna: «{self.window_title}»")
        return " ".join(parts)


def _require_int(data: dict, name: str, *, required: bool = False) -> int | None:
    if name not in data or data[name] is None:
        if required:
            raise ActionValidationError(f"«{name}» maydoni kerak.")
        return None
    value = data[name]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ActionValidationError(f"«{name}» butun son bo'lishi kerak.")
    if isinstance(value, float):
        value = round(value)
    if abs(value) > 100000:
        raise ActionValidationError(f"«{name}» juda katta.")
    return int(value)


def _require_number(data: dict, name: str, *, required: bool = False) -> float | None:
    if name not in data or data[name] is None:
        if required:
            raise ActionValidationError(f"«{name}» maydoni kerak.")
        return None
    value = data[name]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ActionValidationError(f"«{name}» son bo'lishi kerak.")
    return float(value)


def _require_str(
    data: dict, name: str, *, required: bool = False, max_len: int = 2000
) -> str:
    if name not in data or data[name] is None:
        if required:
            raise ActionValidationError(f"«{name}» maydoni kerak.")
        return ""
    value = data[name]
    if not isinstance(value, str):
        raise ActionValidationError(f"«{name}» matn bo'lishi kerak.")
    if len(value) > max_len:
        raise ActionValidationError(f"«{name}» juda uzun (ko'pi bilan {max_len} belgi).")
    return value


def validate_action(data: object) -> Action:
    """Modeldan kelgan lug'atni Action obyektiga aylantiradi va tekshiradi."""
    if not isinstance(data, dict):
        raise ActionValidationError("Harakat JSON obyekt bo'lishi kerak.")
    name = data.get("action")
    if not isinstance(name, str) or name.strip().lower() not in ALLOWED_ACTIONS:
        raise ActionValidationError(f"Ruxsat etilmagan harakat: «{name}».")
    name = name.strip().lower()

    thought = _require_str(data, "thought", max_len=MAX_THOUGHT_LEN)
    needs_confirm = data.get("needs_confirm", False)
    if not isinstance(needs_confirm, bool):
        if isinstance(needs_confirm, (int, str)) and str(needs_confirm).lower() in (
            "true",
            "1",
            "false",
            "0",
        ):
            needs_confirm = str(needs_confirm).lower() in ("true", "1")
        else:
            raise ActionValidationError("«needs_confirm» true yoki false bo'lsin.")

    action = Action(thought=thought, action=name, needs_confirm=bool(needs_confirm))

    if name in ("click", "double_click", "right_click", "move", "scroll", "annotate"):
        action.x = _require_int(data, "x", required=True)
        action.y = _require_int(data, "y", required=True)
    if name == "drag":
        action.x = _require_int(data, "x", required=True)
        action.y = _require_int(data, "y", required=True)
        action.x2 = _require_int(data, "x2", required=True)
        action.y2 = _require_int(data, "y2", required=True)

    if name == "type":
        action.text = _require_str(data, "text", required=True, max_len=MAX_TEXT_LEN)
        if not action.text:
            raise ActionValidationError("«text» bo'sh bo'lmasligi kerak.")

    if name in ("key", "hotkey"):
        keys = data.get("keys")
        if not isinstance(keys, list) or not keys:
            raise ActionValidationError("«keys» bo'sh bo'lmagan ro'yxat bo'lsin.")
        if len(keys) > 5:
            raise ActionValidationError("«keys» juda ko'p (ko'pi bilan 5 ta).")
        clean: list[str] = []
        for key in keys:
            if not isinstance(key, str) or not key.strip():
                raise ActionValidationError("Har bir tugma nomi matn bo'lsin.")
            clean.append(key.strip().lower())
        if name == "key" and len(clean) != 1:
            raise ActionValidationError("key uchun bitta tugma bering: keys=[\"enter\"].")
        action.keys = clean

    if name == "scroll":
        amount = _require_int(data, "amount", required=True)
        if amount == 0:
            raise ActionValidationError("«amount» nol bo'lmasligi kerak.")
        action.amount = amount

    if name == "wait":
        seconds = _require_number(data, "seconds", required=True)
        if seconds is None or seconds <= 0 or seconds > 5:
            raise ActionValidationError("«seconds» 0 dan katta va 5 dan kichik bo'lsin.")
        action.seconds = seconds

    if name == "focus_window":
        action.window_title = _require_str(data, "window_title", required=True)
        if not action.window_title.strip():
            raise ActionValidationError("«window_title» bo'sh bo'lmasin.")

    if name == "annotate":
        action.label = _require_str(data, "label", required=True)
        if not action.label.strip():
            raise ActionValidationError("«label» bo'sh bo'lmasin.")
        radius = _require_int(data, "radius")
        if radius is None:
            radius = 60
        if radius <= 0 or radius > 2000:
            raise ActionValidationError("«radius» 1..2000 oralig'ida bo'lsin.")
        action.radius = radius

    if name in ("done", "fail"):
        action.reason = _require_str(data, "reason", max_len=1000)

    return action


def extract_json(raw: str) -> dict:
    """Model javobidan JSON obyektni ajratib oladi (kod bloklarini tozalaydi)."""
    if not isinstance(raw, str) or not raw.strip():
        raise ActionValidationError("Model bo'sh javob qaytardi.")
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S | re.I)
    if fence:
        text = fence.group(1).strip()
    try:
        obj = json.loads(text)
    except Exception:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            raise ActionValidationError("Javobda JSON topilmadi.")
        try:
            obj = json.loads(text[start : end + 1])
        except Exception as exc:  # noqa: BLE001
            raise ActionValidationError(f"JSON buzuq: {exc}") from exc
    if not isinstance(obj, dict):
        raise ActionValidationError("JSON obyekt bo'lishi kerak.")
    return obj


class Brain:
    """Gemini vision modeli bilan aloqa qiluvchi miya."""

    def __init__(self, config, client=None, sleep_fn=None):
        self.config = config
        self._client = client
        self._sleep = sleep_fn or time.sleep

    @property
    def _model(self) -> str:
        return getattr(self.config, "model", None) or "gemini-3.5-flash-lite"

    def _get_client(self):
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self.config.gemini_api_key)
        return self._client

    def _generate(self, prompt_text: str, screenshot: bytes):
        """Bitta model chaqiruvi (testlarda mock qilinadi)."""
        from google.genai import types

        client = self._get_client()
        image_part = types.Part.from_bytes(data=screenshot, mime_type="image/jpeg")
        return client.models.generate_content(
            model=self._model,
            contents=[prompt_text, image_part],
            config=types.GenerateContentConfig(
                system_instruction=prompts.SYSTEM_PROMPT,
                response_mime_type="application/json",
            ),
        )

    def _call_model(self, prompt_text: str, screenshot: bytes):
        """API xatosida 1s, 3s, 7s kutib qayta urinadi."""
        last_error: Exception | None = None
        total_attempts = len(API_RETRY_WAITS) + 1
        for attempt in range(total_attempts):
            try:
                return self._generate(prompt_text, screenshot)
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                if attempt < len(API_RETRY_WAITS):
                    wait = API_RETRY_WAITS[attempt]
                    logger.warning(
                        "Gemini API xatosi (urinish %s/%s): %s - %s soniya kutamiz",
                        attempt + 1,
                        total_attempts,
                        exc,
                        wait,
                    )
                    self._sleep(wait)
        raise BrainError(
            f"Gemini API bilan aloqa o'rnatilmadi: {last_error}"
        )

    def next_action(
        self,
        task: str,
        screenshot: bytes,
        history: list[str] | None = None,
        *,
        step: int | None = None,
        max_steps: int | None = None,
        user_note: str | None = None,
    ) -> Action:
        """Keyingi bitta harakatni oladi. Xato bo'lsa ham agent yiqilmaydi."""
        history = list(history or [])[-MAX_HISTORY:]
        note = getattr(self.config, "user_note", "") if user_note is None else user_note
        base_prompt = prompts.build_step_prompt(
            task, step=step, max_steps=max_steps, history=history, user_note=note
        )
        prompt = base_prompt
        attempts = 1 + JSON_RETRIES
        last_error = ""
        for attempt in range(attempts):
            response = self._call_model(prompt, screenshot)
            raw_text = getattr(response, "text", None) or ""
            try:
                data = extract_json(raw_text)
                return validate_action(data)
            except ActionValidationError as exc:
                last_error = str(exc)
                logger.warning(
                    "Model javobi noto'g'ri (urinish %s/%s): %s",
                    attempt + 1,
                    attempts,
                    last_error,
                )
                if attempt < attempts - 1:
                    prompt = (
                        base_prompt
                        + "\n\nYour previous answer was invalid: "
                        + last_error
                        + "\nReturn ONLY one valid JSON action object matching the schema. No other text."
                    )
        return Action(
            action="fail",
            thought="Model noto'g'ri javob qaytardi",
            reason=f"Model noto'g'ri JSON qaytardi: {last_error}",
        )
