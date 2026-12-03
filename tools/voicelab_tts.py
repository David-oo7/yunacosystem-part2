"""
VoiceLab (voicelab.uz) — o'zbek ovozi bilan matnni ovozga aylantirish.

Rasmiy hujjat: https://docs.voicelab.uz/api/tts

  POST https://api.voicelab.uz/v1/tts
  Authorization: Bearer <VOICELAB_API_KEY>
  {text, language, voice_id, model_id?, speed?}

  200 -> audio/wav (24 kHz, mono, 16-bit PCM)
  202 -> {"status_url": ...} — fon rejimi; status_url so'raladi, tugagach
         `audio_url` (imzolangan, kalitsiz) yuklab olinadi.

Muhim cheklovlar (hujjatdan):
  - text: 1..5000 belgi (biz 4500 bilan bo'laklaymiz);
  - speed: 0.5..2.0, standart 1; `0`, `null` va satr yuborilmaydi;
  - har bir yangi so'rovga noyob `Idempotency-Key` (8..128 belgi).

Nega urllib: loyihaga yangi kutubxona qo'shmaslik uchun — `requests`
requirements'da yo'q. Barcha chaqiruvlar timeout bilan, tarmoq/5xx/429 da
cheklangan qayta urinish bor (bir xil idempotency key bilan).
"""
from __future__ import annotations

import io
import json
import re
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import wave
from pathlib import Path
from urllib.parse import quote, urljoin

API_BASE = "https://api.voicelab.uz"
TTS_PATH = "/v1/tts"
LANGUAGES_PATH = "/v1/tts/languages"
VOICES_PATH = "/v1/voices"

# Hujjatdagi 5000 chegarasidan kichikroq — so'z chegarasida bo'laklaymiz.
MAX_CHARS = 4500
# Bitta javob uchun maksimal bo'laklar soni (cheksiz so'rov/credit ketmasin).
MAX_CHUNKS = 8

MIN_SPEED = 0.5
MAX_SPEED = 2.0
DEFAULT_SPEED = 1.0
DEFAULT_LANGUAGE = "uz"
DEFAULT_VOICE_ID = "voice_7b350d91-4e56-4bc3-869c-8cd6ba646c3c"

_TIMEOUT_SECONDS = 60
_ATTEMPTS = 3
_RETRYABLE = {429, 500, 502, 503, 504}


class VoiceLabError(RuntimeError):
    """VoiceLab chaqiruvi muvaffaqiyatsiz bo'lganda ko'tariladi."""


def clamp_speed(value) -> float:
    """0.5..2.0 oralig'iga qisqartiradi. Noto'g'ri qiymat -> 1.0."""
    try:
        speed = float(value)
    except (TypeError, ValueError):
        return DEFAULT_SPEED
    if speed != speed:  # NaN
        return DEFAULT_SPEED
    return max(MIN_SPEED, min(MAX_SPEED, speed))


def is_configured() -> bool:
    """Kalit ham, voice_id ham bo'lsa True (provider tanlovi tts_ops'da)."""
    try:
        from core.config import config

        return bool(config.voicelab_api_key and config.voicelab_voice_id)
    except Exception:  # noqa: BLE001 - sozlama o'qilmasa VoiceLab o'chiq
        return False


# ---------------------------------------------------------------------------
# Matnni bo'laklash va WAV birlashtirish
# ---------------------------------------------------------------------------

def split_text(text: str, limit: int = MAX_CHARS) -> list[str]:
    """Matnni gap chegaralarida `limit` dan oshmaydigan bo'laklarga ajratadi.

    Hujjat 5000 belgidan uzun matnni rad etadi; uzun javobni bir so'rovda
    yuborish esa butun javobni yo'qotadi. Shuning uchun bo'laklaymiz.
    """
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= limit:
        return [text]

    sentences = re.split(r"(?<=[.!?])\s+", text)
    chunks: list[str] = []
    current = ""

    def flush():
        nonlocal current
        if current.strip():
            chunks.append(current.strip())
        current = ""

    for sentence in sentences:
        # Bitta gapning o'zi limitdan uzun bo'lsa — so'z chegarasida bo'lamiz.
        while len(sentence) > limit:
            cut = sentence.rfind(" ", 0, limit)
            if cut < limit // 2:
                cut = limit
            piece, sentence = sentence[:cut], sentence[cut:].lstrip()
            flush()
            chunks.append(piece.strip())
        candidate = f"{current} {sentence}".strip() if current else sentence
        if len(candidate) > limit:
            flush()
            current = sentence
        else:
            current = candidate
    flush()
    return chunks


def _merge_wav(parts: list[bytes]) -> bytes:
    """Bir xil formatdagi WAV bo'laklarini bitta WAV ga birlashtiradi."""
    if not parts:
        raise VoiceLabError("VoiceLab bo'sh audio qaytardi")
    if len(parts) == 1:
        return parts[0]

    frames: list[bytes] = []
    params = None
    for part in parts:
        try:
            with wave.open(io.BytesIO(part), "rb") as wav:
                fmt = (wav.getnchannels(), wav.getsampwidth(), wav.getframerate())
                if params is None:
                    params = wav.getparams()
                elif fmt != (params.nchannels, params.sampwidth, params.framerate):
                    raise VoiceLabError("VoiceLab bo'laklari turli formatda")
                frames.append(wav.readframes(wav.getnframes()))
        except wave.Error as exc:
            raise VoiceLabError(f"VoiceLab WAV o'qilmadi: {exc}") from exc

    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams(params)
        for chunk in frames:
            wav.writeframes(chunk)
    return out.getvalue()


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

def _error_message(body: bytes) -> str:
    """VoiceLab xato javobidan o'qiladigan matn ajratadi."""
    raw = (body or b"").decode("utf-8", "replace").strip()
    if not raw:
        return "javob bo'sh"
    try:
        data = json.loads(raw)
    except ValueError:
        return raw[:300]
    error = data.get("error")
    if isinstance(error, dict):
        code = error.get("code") or error.get("type") or ""
        message = error.get("message") or ""
        fields = error.get("fields")
        text = f"{code}: {message}".strip(": ").strip()
        if fields:
            text += f" ({fields})"
        return text or raw[:300]
    if isinstance(error, str):
        return error
    return data.get("message") or raw[:300]


def _request(
    method: str,
    url: str,
    *,
    api_key: str | None = None,
    payload: dict | None = None,
    idempotency_key: str | None = None,
    timeout: float = _TIMEOUT_SECONDS,
) -> tuple[int, dict, bytes]:
    headers = {"Accept": "application/json, audio/wav"}
    data = None
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key

    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read()
    except Exception as exc:  # noqa: BLE001 - tarmoq, DNS, timeout
        raise VoiceLabError(f"VoiceLab bilan aloqa yo'q: {exc}") from exc


def _retry_delay(headers: dict, attempt: int) -> float:
    raw = (headers or {}).get("Retry-After") or (headers or {}).get("retry-after")
    try:
        delay = float(raw)
    except (TypeError, ValueError):
        delay = 0.6 * attempt
    return max(0.0, min(10.0, delay))


def _request_with_retry(method: str, url: str, **kwargs) -> tuple[int, dict, bytes]:
    """429/5xx va tarmoq xatosida qayta uradi (bir xil idempotency key)."""
    last_error: VoiceLabError | None = None
    for attempt in range(1, _ATTEMPTS + 1):
        try:
            status, headers, body = _request(method, url, **kwargs)
        except VoiceLabError as exc:
            last_error = exc
            if attempt < _ATTEMPTS:
                time.sleep(0.6 * attempt)
                continue
            raise
        if status in _RETRYABLE and attempt < _ATTEMPTS:
            time.sleep(_retry_delay(headers, attempt))
            continue
        return status, headers, body
    raise last_error or VoiceLabError("VoiceLab: noma'lum xato")


def _poll(status_url: str, api_key: str, timeout: float) -> bytes:
    """202 javobidan keyin generation tugashini kutadi va audio yuklaydi."""
    if not status_url:
        raise VoiceLabError("VoiceLab 202 qaytardi, lekin status_url yo'q")
    url = urljoin(API_BASE + "/", status_url.lstrip("/"))
    deadline = time.time() + max(120.0, timeout * 2)
    while time.time() < deadline:
        status, _headers, body = _request_with_retry(
            "GET", url, api_key=api_key, timeout=timeout
        )
        if status != 200:
            raise VoiceLabError(f"VoiceLab holat so'rovi ({status}): {_error_message(body)}")
        try:
            data = json.loads(body.decode("utf-8", "replace"))
        except ValueError as exc:
            raise VoiceLabError(f"VoiceLab holat javobi o'qilmadi: {exc}") from exc

        state = str(data.get("status", "")).lower()
        if state == "completed":
            audio_url = data.get("audio_url")
            if not audio_url:
                raise VoiceLabError("VoiceLab tugadi, lekin audio_url yo'q")
            # Imzolangan URL — kalit yuborilmaydi (hujjat talabi).
            dl_status, _dl_headers, audio = _request_with_retry(
                "GET", audio_url, timeout=timeout
            )
            if dl_status != 200 or not audio:
                raise VoiceLabError(f"VoiceLab audio yuklanmadi ({dl_status})")
            return audio
        if state == "failed":
            raise VoiceLabError(f"VoiceLab generatsiyasi muvaffaqiyatsiz: {_error_message(body)}")
        time.sleep(1.0)
    raise VoiceLabError("VoiceLab: audio tayyor bo'lmadi (timeout)")


# ---------------------------------------------------------------------------
# Ommaviy API
# ---------------------------------------------------------------------------

def synthesize_bytes(
    text: str,
    *,
    api_key: str,
    voice_id: str,
    language: str = DEFAULT_LANGUAGE,
    model_id: str = "",
    speed: float = DEFAULT_SPEED,
    timeout: float = _TIMEOUT_SECONDS,
) -> bytes:
    """Bitta bo'lak matnni WAV baytlariga aylantiradi."""
    if not text.strip():
        raise VoiceLabError("VoiceLab: matn bo'sh")
    if not api_key:
        raise VoiceLabError("VoiceLab: API kalit yo'q")
    if not voice_id:
        raise VoiceLabError("VoiceLab: voice_id yo'q")

    payload = {
        "text": text,
        "language": language or DEFAULT_LANGUAGE,
        "voice_id": voice_id,
        "speed": clamp_speed(speed),
    }
    if model_id:
        payload["model_id"] = model_id

    status, headers, body = _request_with_retry(
        "POST",
        API_BASE + TTS_PATH,
        api_key=api_key,
        payload=payload,
        idempotency_key=uuid.uuid4().hex,
        timeout=timeout,
    )

    if status == 200:
        if len(body) < 64:
            raise VoiceLabError("VoiceLab bo'sh audio qaytardi")
        return body
    if status == 202:
        try:
            data = json.loads(body.decode("utf-8", "replace"))
        except ValueError as exc:
            raise VoiceLabError(f"VoiceLab 202 javobi o'qilmadi: {exc}") from exc
        return _poll(str(data.get("status_url") or ""), api_key, timeout)
    raise VoiceLabError(f"VoiceLab xatosi ({status}): {_error_message(body)}")


def synthesize_to_file(
    text: str,
    output_path: str | None = None,
    *,
    api_key: str | None = None,
    voice_id: str | None = None,
    language: str | None = None,
    model_id: str | None = None,
    speed: float | None = None,
    timeout: float = _TIMEOUT_SECONDS,
) -> str:
    """Matnni WAV faylga yozadi va yo'lni qaytaradi.

    Sozlamalar berilmasa `core.config` dan olinadi (.env -> config.yaml).
    """
    from core.config import config

    key = (api_key if api_key is not None else config.voicelab_api_key).strip()
    voice = (voice_id if voice_id is not None else config.voicelab_voice_id).strip()
    lang = language if language is not None else config.voicelab_language
    model = model_id if model_id is not None else config.voicelab_model_id
    rate = config.tts_speed if speed is None else speed

    if not key:
        raise VoiceLabError("VOICELAB_API_KEY .env faylida to'ldirilmagan")
    if not voice:
        raise VoiceLabError("VOICELAB_VOICE_ID .env faylida to'ldirilmagan")

    chunks = split_text(text, MAX_CHARS)
    if not chunks:
        raise VoiceLabError("VoiceLab: matn bo'sh")
    truncated = len(chunks) > MAX_CHUNKS
    chunks = chunks[:MAX_CHUNKS]

    parts = [
        synthesize_bytes(
            chunk,
            api_key=key,
            voice_id=voice,
            language=lang,
            model_id=model,
            speed=rate,
            timeout=timeout,
        )
        for chunk in chunks
    ]
    if truncated:
        # Juda uzun javob: qolgani o'qilmaydi, lekin ovoz uzilib qolmaydi.
        parts.append(synthesize_bytes(
            "Javobning qolgan qismi qisqartirildi.",
            api_key=key,
            voice_id=voice,
            language=lang,
            model_id=model,
            speed=rate,
            timeout=timeout,
        ))

    audio = _merge_wav(parts)
    if output_path is None:
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        output_path = tmp.name
        tmp.close()
    path = Path(output_path)
    # VoiceLab har doim WAV qaytaradi - kengaytma ham shunga mos bo'lsin
    # (MCI/pleyer fayl turini kengaytmadan ham aniqlaydi, lekin chalkashmasin).
    if path.suffix.lower() != ".wav":
        path = path.with_suffix(".wav")
    path.write_bytes(audio)
    return str(path)


def list_languages(api_key: str, timeout: float = 30.0) -> dict:
    """GET /v1/tts/languages — model va til kataloglari."""
    status, _headers, body = _request_with_retry(
        "GET", API_BASE + LANGUAGES_PATH, api_key=api_key, timeout=timeout
    )
    if status != 200:
        raise VoiceLabError(f"VoiceLab languages ({status}): {_error_message(body)}")
    return json.loads(body.decode("utf-8", "replace"))


def list_voices(api_key: str, language: str = DEFAULT_LANGUAGE,
                model_id: str = "", timeout: float = 30.0) -> dict:
    """GET /v1/voices — tanlangan til/model uchun ovozlar."""
    query = [f"language={quote(language)}"]
    if model_id:
        query.append(f"model_id={quote(model_id)}")
    status, _headers, body = _request_with_retry(
        "GET", f"{API_BASE}{VOICES_PATH}?{'&'.join(query)}",
        api_key=api_key, timeout=timeout,
    )
    if status != 200:
        raise VoiceLabError(f"VoiceLab voices ({status}): {_error_message(body)}")
    return json.loads(body.decode("utf-8", "replace"))
