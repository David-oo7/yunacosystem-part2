"""
Ovozni tanib olish (voiceprint) — qulfni ovoz bilan ochish uchun OFFLINE tekshiruv.

Model: resemblyzer (d-vector, 256 o'lchamli embedding). Og'ir torch/tensorflow
KERAK EMAS - model soflar paketi ichida keladi, shuning uchun qulf ekrani
internet bo'lmaganda ham ishlaydi (Groq Whisper'dan farqli o'laroq bu yerda
matnga aylantirish umuman ishlatilmaydi: faqat ovozning "bosmasi" (embedding)
solishtiriladi.

Xavfsizlik modeli (yuz qulfi bilan bir xil tamoyil):
  * `memory/voice_login/owner_spk.npy` — eganing 3-5 namunasi (k, 256);
  * tekshiruv — barcha namunalarga kosinus o'xshashlikning ENG YUQORISI olinadi;
  * bo'saga (.env: VOICE_LOCK_THRESHOLD) ro'yxatdan o'tishda avtomatik
    taklif qilinadi va qo'lda o'zgartirilishi mumkin;
  * urinishlar chegarasi: bir necha xato javobdan so'ng qisqa kutish (cooldown);
  * kamera (intruder rasmi) FAQAT parol xato kiritilganda ishlaydi - ovoz
    tanilmasa rasmga olinmaydi.

DIQQAT: bu usul ovozni yozib olib qayta eshitish (replay) hujumini
to'xtatmaydi - shuning uchun parol kiritish doim yonida ishlayveradi.
"""
from __future__ import annotations

import os
import time
from collections import deque
from pathlib import Path

import numpy as np

try:
    from resemblyzer import VoiceEncoder, preprocess_wav
    _HAS_RESEMB = True
except Exception:  # noqa: BLE001 - resemblyzer bo'lmasa qulf parolga qaytadi
    VoiceEncoder = None
    preprocess_wav = None
    _HAS_RESEMB = False

# .env qiymatlari o'qilishi uchun core.config'ni bir marta import qilamiz
# (u load_dotenv'ni chaqiradi). Bo'lmasa ham ishlaymiz - faqat sozlamalar
# standart qiymatga tushadi.
try:
    from core.config import config as _cfg  # noqa: F401
except Exception:  # noqa: BLE001
    _cfg = None

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"
LOGIN_DIR = BASE_DIR / "memory" / "voice_login"
OWNER_SPK = LOGIN_DIR / "owner_spk.npy"     # saqlangan namunalar (k, 256)
SAMPLE_DIR = LOGIN_DIR / "samples"           # xom WAVlar (qayta hisoblash uchun)

MAX_TEMPLATES = 5        # ko'pi bilan 5 namuna saqlanadi
MIN_VOICED_SECONDS = 1.2  # bundan qisqa bo'lak ishonchsiz - rad etiladi
DEFAULT_THRESHOLD = 0.72
FLOOR_THRESHOLD = 0.60   # bundan pasaytirsak haddan tashqari ko'p kirishga ruxsat
CEIL_THRESHOLD = 0.85    # bundan yuqori bo'saga eganing o'zini ham qoldiradi
THRESHOLD_MARGIN = 0.05  # ro'yxatdan o'tishda intra-minimumdan shuncha chetlanamiz

_encoder = None
_encoder_failed = False


def _env(name: str, default: str = "") -> str:
    """.env / muhit o'zgaruvchisi qiymati (testlarda monkeypatch bilan almashtiriladi)."""
    return os.getenv(name, default)


def _enc_instance():
    """VoiceEncoder'ni kech (lazy) yaratadi va cache'laydi (~1-2 s birinchi chaqiruv)."""
    global _encoder, _encoder_failed
    if _encoder is not None or _encoder_failed or not _HAS_RESEMB:
        return _encoder
    try:
        _encoder = VoiceEncoder(verbose=False)
    except Exception:  # noqa: BLE001
        _encoder_failed = True
        _encoder = None
    return _encoder


def available() -> bool:
    """Ovoz qulfi uchun zarur kutubxonalar bormi?"""
    return _HAS_RESEMB and _enc_instance() is not None


def enabled() -> bool:
    """VOICE_LOCK_ENABLED=0 bo'lsa ovozli ochish butunlay o'chadi."""
    val = _env("VOICE_LOCK_ENABLED", "1").strip().lower()
    return val not in ("0", "false", "no", "off")


def threshold() -> float:
    """Kosinus o'xshashlik bo'sag'asi (0..1)."""
    raw = _env("VOICE_LOCK_THRESHOLD", "").strip()
    try:
        val = float(raw) if raw else DEFAULT_THRESHOLD
    except ValueError:
        val = DEFAULT_THRESHOLD
    return min(max(val, 0.0), 1.0)


def start_rms() -> float:
    """VAD: shu RMS'dan yuqori blok 'gap boshlandi' hisoblanadi."""
    try:
        return max(0.002, float(_env("VOICE_LOCK_START_RMS", "0.020")))
    except ValueError:
        return 0.020


def stop_rms() -> float:
    """VAD: shundan past RMS 'jimlik' (gap tugadi) hisoblanadi."""
    try:
        return max(0.001, float(_env("VOICE_LOCK_STOP_RMS", "0.007")))
    except ValueError:
        return 0.007


# ------------------------------------------------------------------- saf math
def _norm(v) -> np.ndarray:
    v = np.asarray(v, dtype=np.float32).ravel()
    n = float(np.linalg.norm(v))
    return v / n if n else v


def score_against(templates, query) -> float:
    """query'ni har bir namunasi bilan solishtirib ENG YUQORI kosinusni qaytaradi.

    `templates` - (k, d) massiv, 1D massiv yoki xilma-xil shakldagi ro'yxat
    (shakli mos kelmaydigan namuna e'tiborsiz qoldiriladi)."""
    q = _norm(query)
    if not q.size:
        return 0.0
    if isinstance(templates, (list, tuple)):
        rows = list(templates)
    else:
        t = np.asarray(templates, dtype=np.float32)
        if t.ndim == 0 or t.size == 0:
            return 0.0
        rows = [t] if t.ndim == 1 else [t[i] for i in range(t.shape[0])]
    best = 0.0
    for row in rows:
        r = _norm(row)
        if r.shape != q.shape or not r.size:
            continue
        best = max(best, float(np.dot(q, r)))
    return best


def suggest_threshold(intra_scores) -> float:
    """Ro'yxatdan o'tish natijalaridan bo'sag'a taklifi: eganing o'z
    namunalari orasidagi eng past o'xshashlikdan margin bilan pasaymiz, lekin
    FLOOR/CEIL oraliqdan chiqmaymiz."""
    vals = [float(v) for v in (intra_scores or []) if np.isfinite(v)]
    if not vals:
        return DEFAULT_THRESHOLD
    cand = min(vals) - THRESHOLD_MARGIN
    return round(min(max(cand, FLOOR_THRESHOLD), CEIL_THRESHOLD), 3)


# ------------------------------------------------------------------ xotira
def has_enrollment() -> bool:
    return OWNER_SPK.exists()


def load_templates():
    """(k, 256) massiv yoki None."""
    try:
        arr = np.load(str(OWNER_SPK))
    except (OSError, ValueError):
        return None
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    return arr if arr.size else None


def save_templates(embs) -> str:
    arr = np.stack([_norm(e) for e in embs[:MAX_TEMPLATES]])
    LOGIN_DIR.mkdir(parents=True, exist_ok=True)
    np.save(str(OWNER_SPK), arr.astype(np.float32))
    return str(OWNER_SPK)


def remove_enrollment() -> bool:
    """Ovoz namunasini o'chiradi (qulf faqat parolga qaytadi)."""
    deleted = False
    for p in (OWNER_SPK,):
        try:
            p.unlink()
            deleted = True
        except OSError:
            pass
    return deleted


# ---------------------------------------------------------------- embedding
def embed_pcm(samples, rate: int = 16000):
    """Xotiradagi audio bo'lagidan embedding oladi (faylga yozmasdan)."""
    if not available():
        return None
    arr = np.asarray(samples, dtype=np.float32).ravel()
    if arr.size < int(rate * MIN_VOICED_SECONDS):
        return None
    try:
        wav = preprocess_wav(arr) if rate == 16000 else preprocess_wav(
            _resample(arr, rate, 16000))
        return _norm(_encoder.embed_utterance(wav))
    except Exception:  # noqa: BLE001
        return None


def embed_wav(path) -> np.ndarray | None:
    """WAV fayldan embedding oladi; juda qisqa/buzilgan bo'lsa None."""
    if not available():
        return None
    try:
        wav = preprocess_wav(str(path))
        if wav.size / 16000.0 < MIN_VOICED_SECONDS:
            return None
        return _norm(_encoder.embed_utterance(wav))
    except Exception:  # noqa: BLE001
        return None


def _resample(arr: np.ndarray, src: int, dst: int) -> np.ndarray:
    """Sodda chiziqli qayta namuna olish (mikrofon 44.1/48 kHz bo'lishi mumkin)."""
    if src == dst or arr.size == 0:
        return arr
    n_out = int(round(arr.size * dst / float(src)))
    x_old = np.linspace(0.0, 1.0, arr.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, max(n_out, 1), endpoint=False)
    return np.interp(x_new, x_old, arr).astype(np.float32)


# --------------------------------------------------------- ro'yxatdan o'tish
def enroll_from_samples(paths, keep_samples: bool = True, append: bool = False):
    """Bir nechta WAV namunasidan ovoz qulfini o'rnatadi.

    (ok, namunalarda, batafsil, taklif_bo'saga) qaytaradi. Har bir namuna
    alohida saqlanadi (yuz qulfidagi kabi) - xilma-xil ohang/burchak
    o'zgarishlariga bardosh beradi.

    append=True -> mavjud namunalarga QO'SHADI (ro'yxatni tozalab tashlamaydi).
    Ko'pi bilan MAX_TEMPLATES namuna saqlanadi: chegaradan oshsa ENG ESKI
    namunalar chiqarib tashlanadi. samples/ papkasi arxiv - unda barcha
    yozib olingan WAVlar qoladi, qulf esa .npy dan tekshiriladi.
    """
    if not available():
        return (False, 0, "resemblyzer o'rnatilmagani uchun ovoz qulfi ishlamaydi.", 0.0)
    embs = []
    for p in paths:
        e = embed_wav(p)
        if e is not None:
            embs.append(e)
    need = 1 if append else 2
    if len(embs) < need:
        if append:
            return (False, len(embs),
                    "Qo'shish uchun kamida 1 ta yaroqli (>="
                    f"{MIN_VOICED_SECONDS:.1f} s) ovoz bo'lagi kerak.", 0.0)
        return (False, len(embs),
                f"Yetarli namuna olinmadi ({len(embs)}/2). Har biri kamida "
                f"{MIN_VOICED_SECONDS:.1f} s bo'lgan 3 ta yozib olish kerak.", 0.0)

    old_count = 0
    combined = embs
    if append:
        existing = load_templates()
        if existing is not None:
            old_count = int(existing.shape[0])
            combined = [existing[i] for i in range(old_count)] + embs
    dropped = max(0, len(combined) - MAX_TEMPLATES)
    combined = combined[dropped:]

    if keep_samples:
        try:
            import shutil
            SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
            start = _next_sample_index()
            for i, p in enumerate(paths):
                src = Path(p)
                if src.exists():
                    shutil.copy2(src, SAMPLE_DIR / f"sample_{start + i}{src.suffix or '.wav'}")
        except OSError:
            pass
    save_templates(combined)
    # O'zaro o'xshashliklar (intra) -> bo'saga taklifi
    intra = [float(np.dot(a, b)) for i, a in enumerate(combined) for b in combined[i + 1:]]
    thr = suggest_threshold(intra)
    if append:
        detail = (f"{len(combined)} namuna ({old_count} ta eski + {len(embs)} ta yangi)"
                  + (f", {dropped} ta eng eski chiqarildi"
                     if dropped else "") + ". Ega o'zaro o'xshashligi: "
                  f"min={min(intra):.2f} max={max(intra):.2f}. "
                  f"Taklif bo'saga: {thr:.2f}")
    else:
        detail = (f"{len(combined)} namuna saqlandi. Ega o'zaro o'xshashligi: "
                  f"min={min(intra):.2f} max={max(intra):.2f}. "
                  f"Taklif bo'saga: {thr:.2f}")
    return (True, len(combined), detail, thr)


def _next_sample_index() -> int:
    """samples/ papkasidagi mavjud sample_N.wav'lardan keyingi raqamni topadi."""
    last = 0
    try:
        for f in SAMPLE_DIR.glob("sample_*.wav"):
            digits = f.stem.replace("sample_", "")
            if digits.isdigit():
                last = max(last, int(digits))
    except OSError:
        pass
    return last + 1


# ------------------------------------------------------------------ tekshiruv
def verify_pcm(samples, rate: int = 16000):
    """Xotiradagi bo'lakni tekshiradi (qulf ekrandagi doimiy quloq shundan foydalanadi)."""
    if not available():
        return (False, "model yo'q", "resemblyzer o'rnatilmagan.")
    templates = load_templates()
    if templates is None:
        return (False, "ro'yxat yo'q", "Avval ovozni ro'yxatga olish kerak.")
    emb = embed_pcm(samples, rate)
    if emb is None:
        return (False, "qisqa", "Bo'lak juda qisqa yoki ovoz eshitilmadi.")
    return _score_result(emb, templates)


def _score_result(emb, templates):
    best = score_against(templates, emb)
    thr = threshold()
    matched = best >= thr
    pct = f"{best * 100:.0f}%"
    detail = f"O'xshashlik {pct} (bosaga {int(thr * 100)}%)."
    return (matched, pct, detail)


# ----------------------------------------------------------- urinish hisobi
class AttemptLedger:
    """Xato javoblardan keyin qisqa pauza (cooldown) va jami urinishlar do'ppi.

    Sof mantiq - mikrofonsiz ham test qilinadi; `now` funksiyasi orqali vaqt
    bilan boshqariladi."""

    def __init__(self, max_fails: int = 3, cooldown_seconds: float = 60.0,
                 max_attempts: int = 40):
        self.max_fails = max(1, int(max_fails))
        self.cooldown_seconds = max(0.0, float(cooldown_seconds))
        self.max_attempts = max(1, int(max_attempts))
        self.fails = 0
        self.attempts = 0
        self._paused_until = 0.0

    def allow(self, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        return self.attempts < self.max_attempts and now >= self._paused_until

    def seconds_left(self, now: float | None = None) -> float:
        now = time.monotonic() if now is None else now
        return max(0.0, self._paused_until - now)

    def register_attempt(self, now: float | None = None) -> None:
        self.attempts += 1

    def register_fail(self, now: float | None = None) -> bool:
        """Xato javob. cooldown BOSHLANGAN bo'lsa True qaytaradi."""
        now = time.monotonic() if now is None else now
        self.fails += 1
        if self.fails >= self.max_fails:
            self._paused_until = now + self.cooldown_seconds
            self.fails = 0
            return True
        return False

    def register_success(self) -> None:
        self.fails = 0
        self._paused_until = 0.0

    @property
    def exhausted(self) -> bool:
        return self.attempts >= self.max_attempts


# ----------------------------------------------------------- VAD bo'lagichi
class VadSegmenter:
    """Energiya (RMS) asosidagi gap bo'lagichi.

    `push(block)` har bir mikrofon blokini beradi; gap tugaganda (uzoq
    jimlik) yoki maksimal uzunlikka yetganda bo'lakni (np.ndarray, float32,
    16 kHz mono) qaytaradi, aks holda None. Boshlanishdan oldingi
    'pre-roll' ham bo'lakka kiritiladi - birinchi tovushlar kesilmasin.

    Xona shovqini o'zgaruvchan bo'lgani uchun bo'saga o'z-o'zidan moslashadi:
    oxirgi ~1.8 s'dagi bloklar RMS'ining 10-chi kvartili (p10) "shovqin tubi"
    olinadi:
      start = max(base_start, floor * 4),  stop = max(base_stop, floor * 1.5)
    p10 tanlanadi, chunki bitta qisqa tovush (eshik, yo'tal) bo'sagani asossiz
    ko'tarib yubormasin, DOIMIY fon shovqini (ventilyator, TV) esa ko'tarsin -
    shunda u "gap" hisoblanmaydi.

    Chegara: agar tarixning ~90% i baland bo'lsa (ya'ni qulf ko'rsatilishidan
    OLDIN ham gapirilayotgan bo'lsa) bo'saga ko'tarilib, birinchi bo'lak
    o'tkazib yuborilishi mumkin - bu xavfsiz tomonga xato (qulf o'chmaydi),
    keyingi gap esa taniladi."""

    HIST_LEN = 60           # ~1.8 s shovqin tarixi (30 ms bloklar bilan)

    def __init__(self, rate: int = 16000, block_ms: int = 30,
                 start_rms: float = 0.020, stop_rms: float = 0.007,
                 start_blocks: int = 3, silence_blocks: int = 25,
                 min_speech_s: float = 1.2, max_speech_s: float = 8.0,
                 preroll_blocks: int = 5):
        self.rate = int(rate)
        self.block_ms = int(block_ms)
        self.base_start = float(start_rms)
        self.base_stop = float(stop_rms)
        self.start_blocks = int(start_blocks)
        self.silence_blocks = int(silence_blocks)
        self.min_speech_s = float(min_speech_s)
        self.max_speech_s = float(max_speech_s)
        self.preroll_blocks = int(preroll_blocks)
        self._hist = deque(maxlen=self.HIST_LEN)   # shovqin baholashi
        self.reset()

    def reset(self) -> None:
        """Hozirgi yig'ilayotgan bo'lakni unutadi (shovqin tarixi SAQLANADI)."""
        self._pre: list[np.ndarray] = []
        self._cur: list[np.ndarray] = []
        self._in_speech = False
        self._runup = 0
        self._silence = 0

    @staticmethod
    def rms(block) -> float:
        a = np.asarray(block, dtype=np.float32).ravel()
        if a.size == 0:
            return 0.0
        return float(np.sqrt(np.mean(a * a)))

    def _noise_floor(self) -> float:
        """Shovqin tubi: oxirgi bloklar RMS'ining 10-chi kvartili."""
        if not self._hist:
            return 0.0
        return float(np.percentile(np.asarray(self._hist, dtype=np.float32), 10))

    @property
    def start_threshold(self) -> float:
        return max(self.base_start, self._noise_floor() * 4.0)

    @property
    def stop_threshold(self) -> float:
        return max(self.base_stop, self._noise_floor() * 1.5)

    def voiced_seconds(self) -> float:
        """Hozirgi yig'ilayotgan bo'lakning uzunligi (sekundda)."""
        n = sum(len(b) for b in self._cur)
        return n / float(self.rate)

    def push(self, block):
        """Blokni beradi; tayyor bo'lak (ndarray) yoki None qaytaradi."""
        a = np.asarray(block, dtype=np.float32).ravel()
        if a.size == 0:
            return None
        r = self.rms(a)
        if not self._in_speech:
            self._hist.append(r)                  # shovqin baholashi
            self._pre.append(a)
            if len(self._pre) > self.preroll_blocks:
                self._pre.pop(0)
            if r >= self.start_threshold:
                self._runup += 1
            else:
                self._runup = 0
            if self._runup >= self.start_blocks:
                self._in_speech = True
                self._cur = list(self._pre)       # pre-roll bilan davom etamiz
                self._pre = []
                self._silence = 0
                self._runup = 0
            return None

        self._cur.append(a)
        if r < self.stop_threshold:
            self._silence += 1
        else:
            self._silence = 0
        ended_by_silence = self._silence >= self.silence_blocks
        hit_max_len = self.voiced_seconds() >= self.max_speech_s
        if not (ended_by_silence or hit_max_len):
            return None
        # Oxiridagi jimlik bloklarini bo'lakka kiritmaymiz (modelga keraksiz
        # tovush borib, o'xshashlikni pasaytirmasin).
        keep = self._cur[:-self._silence] if ended_by_silence else list(self._cur)
        piece = np.concatenate(keep) if keep else None
        self.reset()
        if piece is None or len(piece) / float(self.rate) < self.min_speech_s:
            return None                # juda qisqa - e'tibor bermaymiz
        return piece                   # uzilgan (hit_max_len) bo'lag ham tekshiriladi


# --------------------------------------------------------------- boshqaruv
# Agent vositasi (manage_voice_lock) va menyu/CLI shu funksiyalarga tayanadi.

def write_env(key: str, value: str) -> bool:
    """.env faylida bitta kalitni yangilaydi (topilmasa oxiriga qo'shadi) va
    shu jarayonning muhitiga ham yozadi - aks holda keyingi chaqiruv eski
    qiymatni ko'radi."""
    value = str(value).strip()
    try:
        lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    out, found = [], False
    for line in lines:
        if line.strip().startswith(key + "="):
            out.append(f"{key}={value}")
            found = True
        else:
            out.append(line)
    if not found:
        out.append(f"{key}={value}")
    try:
        ENV_FILE.write_text("\n".join(out) + "\n", encoding="utf-8")
    except OSError:
        return False
    os.environ[key] = value
    return True


def set_enabled(on: bool) -> str:
    write_env("VOICE_LOCK_ENABLED", "1" if on else "0")
    return ("Ovoz bilan ochish YOQILDI. " if on
            else "Ovoz bilan ochish O'CHIRILDI (endi faqat parol). ") + \
        "O'zgarish qulf ekrani qayta ochilganda kuchga kiradi."


def set_threshold(value: float) -> str:
    thr = min(max(float(value), FLOOR_THRESHOLD), CEIL_THRESHOLD)
    write_env("VOICE_LOCK_THRESHOLD", f"{thr:.3f}")
    return f"Bo'saga {thr:.2f} ga qo'yildi (ruxsat etilgan oraliq " \
           f"{FLOOR_THRESHOLD:.2f}-{CEIL_THRESHOLD:.2f})."


def status_text() -> str:
    parts = [
        "Model (resemblyzer): " + ("bor" if available() else "YOQ - ovozli ochish ishlamaydi"),
        "Sozlama (VOICE_LOCK_ENABLED): " + ("yoqilgan" if enabled() else "o'chiq"),
        f"Bo'saga: {threshold():.2f}",
    ]
    templates = load_templates()
    if templates is None:
        parts.append("Ro'yxat: HATO - hech qanday ovoz namunasi yo'q. "
                     "Kampanion menyusidan 'Ovoz qulfiga yozilish'ni bosing "
                     "yoki `python companion_desktop\\companion.py --enroll-voice`.")
    else:
        parts.append(f"Ro'yxat: {templates.shape[0]} ta namuna saqlangan "
                     f"({OWNER_SPK.name}).")
        if templates.shape[0] < MAX_TEMPLATES:
            parts.append(
                f"Maslahat: {MAX_TEMPLATES} tagacha ko'tarilsa tanib olish "
                "ishonchliligi oshadi - kampanion menyusidan 'Ovoz qulfiga "
                "qo'shimcha yozilish'ni bosing."
            )
    parts.append("Eslatma: parol kiritish doim ishlaydi; ovozli ochish "
                 "qo'shimcha yo'l. Ushbu usul ovozni yozib olib qayta "
                 "eshitish (replay) hujumini to'xtatmaydi.")
    return "\n".join(parts)


def manage(action: str = "status", threshold_value=None) -> str:
    """Agent vositasi uchun yagona kirish nuqtasi.

    action: status | enable | disable | set_threshold | remove | explain |
    add_samples (mavjud ro'yxatga qo'shimcha namuna yozish yo'riqnomasi).
    Ro'yxatdan o'tish doim mahalliy qilinadi (dialog/CLI) - chunki
    namunalarni aynan eganing o'zi, qulf oldida turib yozishi kerak."""
    act = (action or "status").strip().lower()
    if act == "status":
        return status_text()
    if act == "enable":
        return set_enabled(True)
    if act == "disable":
        return set_enabled(False)
    if act == "set_threshold":
        try:
            val = float(threshold_value)
        except (TypeError, ValueError):
            return "set_threshold uchun 0.60-0.85 oralig'ida son kerak."
        return set_threshold(val)
    if act == "remove":
        gone = remove_enrollment()
        return ("Ovoz namunalari o'chirildi - qulf endi faqat parol bilan ochiladi."
                if gone else "Ovoz namunasi topilmadi (allaqachon o'chirilgan).")
    if act in ("enroll", "enroll_help", "explain"):
        return ("Ro'yxatdan o'tish faqat mahalliy: kampanion menyusi "
                "'🎙 Ovoz qulfiga yozilish' yoki buyruq satri: "
                "`python companion_desktop\\companion.py --enroll-voice`. "
                "3 ta namunani mikrofon oldida gapirib berasiz, bo'saga "
                "avtomatik taklif qilinadi.")
    if act in ("add_samples", "append", "qoshish"):
        if not has_enrollment():
            return ("Avval asosiy ro'yxatdan o'tish kerak (namunalar yo'q): "
                    "'🎙 Ovoz qulfiga yozilish'.")
        _t = load_templates()
        have = int(_t.shape[0]) if _t is not None else 0
        if have >= MAX_TEMPLATES:
            return (f"Ro'yxat to'lgan: {have}/{MAX_TEMPLATES} namuna. Qo'shish "
                    "mumkin emas - avval 'remove' bilan tozalab, qaytadan yoziling.")
        return (f"Hozir {have}/{MAX_TEMPLATES} namuna bor. Qo'shimcha yozilish "
                "faqat mahalliy: kampanion menyusi '🎙 Ovoz qulfiga qo'shimcha "
                "yozilish' yoki `python companion_desktop\\companion.py "
                "--enroll-voice --append`. Mavjud namunalar O'CHIRILMAYDI, "
                "yangilari qo'shiladi.")
    return ("Noma'lum action. Ishlatiladi: status, enable, disable, "
            "set_threshold, remove, enroll, add_samples.")
