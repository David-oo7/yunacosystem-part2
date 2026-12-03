"""
Yuzni aniqlash, tavsiflash va qulf uchun tanib olish.

Model: insightface (buffalo_l / ArcFace) - butunlay OFFLINE, 512 o'lchamli yuz
embeddingi va kosinus o'xshashlik asosida ishlaydi. Bu eski "Haar bilan qirqib,
vision-AIga ikki rasmni solishtirish" yondashuvidan ancha ishonchli va tez.

Eslatma: `buffalo_l` modeli birinchi ishlatishda avtomatik yuklab olinadi
(~280MB, internet kerak), so'ngra `~/.insightface` cache papkasidan ishlaydi.
"""
from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np

from tools.camera_ops import capture_camera_frame
from providers.factory import get_vision_provider

try:
    from insightface.app import FaceAnalysis
    _HAS_INSIGHT = True
except Exception:  # pragma: no cover - insightface bo'lmasa fallback
    FaceAnalysis = None
    _HAS_INSIGHT = False

BASE_DIR = Path(__file__).resolve().parent.parent
LOGIN_DIR = BASE_DIR / "memory" / "face_login"
OWNER_EMB = LOGIN_DIR / "owner_emb.npy"   # saqlangan namunalar (k,512)
OWNER_IMG = LOGIN_DIR / "owner.jpg"        # eng yaxshi namuna (ko'zdan kechirish uchun)

MIN_DET_SCORE = 0.70   # detektor ishonchi bundan past bo'lsa - rad etiladi
MIN_FACE_W = 80        # kadr kengligi (px) bundan kichik "yuz" soxta hisoblanadi
MATCH_THRESHOLD = 0.40  # kosinus o'xshashlik bo'sag'asi (0..1)

_app = None
_app_failed = False


def _vision_provider():
    """Yuz tavsifi uchun ko'rishga qodir provider tanlaydi.

    Groq rasmlarni qo'llab-quvvatmagani uchun faol providerga taylanmaymiz;
    gemini > openrouter tartibida kaliti bor ko'rish provider'ni
    olamiz. Bu chat uchun tez (matn) provider tanlangan bo'lsa ham yuz
    tahlili ishlashini ta'minlaydi."""
    from core.config import config
    from providers.factory import get_provider
    for name in ("gemini", "openrouter"):
        if getattr(config, f"{name}_api_key", ""):
            try:
                return get_provider(name)
            except Exception:
                continue
    return get_vision_provider()


def _app_instance():
    """FaceAnalysis obyektini kech (lazy) yaratadi va cache'laydi."""
    global _app, _app_failed
    if _app is not None or _app_failed or not _HAS_INSIGHT:
        return _app
    try:
        app = FaceAnalysis(name="buffalo_l")
        app.prepare(ctx_id=-1, det_size=(640, 640))
        _app = app
    except Exception:  # noqa: BLE001
        _app_failed = True
        _app = None
    return _app


def _faces(img):
    """Kadrdan ishonchli, yetarli kattalikdagi yuzlarni qaytaradi."""
    app = _app_instance()
    if app is None or img is None:
        return []
    try:
        found = app.get(img)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for f in found:
        x1, y1, x2, y2 = (int(v) for v in f.bbox)
        if float(f.det_score) >= MIN_DET_SCORE and (x2 - x1) >= MIN_FACE_W:
            out.append(f)
    return out


def _best_face(img):
    fs = _faces(img)
    if not fs:
        return None
    return max(fs, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))


def _norm(emb):
    emb = np.asarray(emb, dtype=np.float32).ravel()
    n = float(np.linalg.norm(emb)) or 1.0
    return emb / n


def available() -> bool:
    """Yuz qulfi uchun zarur model bormi?"""
    return _HAS_INSIGHT


# ------------------------------------------------------------- tahlil/sanash
def detect_faces(image_path: str, annotate: bool = True):
    """Rasmdagi ishonchli yuzlarni sanaydi. (son, [boxlar], yo'l) qaytaradi."""
    img = cv2.imread(image_path)
    if img is None:
        return 0, [], image_path
    fs = _faces(img)
    boxes = [[int(v) for v in f.bbox] for f in fs]
    result_path = image_path
    if annotate and fs:
        out = img.copy()
        for (x1, y1, x2, y2) in boxes:
            cv2.rectangle(out, (x1, y1), (x2, y2), (0, 255, 255), 2)
        result_path = str(Path(image_path).with_name(Path(image_path).stem + "_faces.jpg"))
        cv2.imwrite(result_path, out)
    return len(fs), boxes, result_path


def analyze_faces(prompt: str | None = None) -> str:
    """Kameradan kadr olib, yuzlarni sanaydi va vision AI tavsiflaydi."""
    if not _HAS_INSIGHT:
        return "Yuz modeli (insightface) o'rnatilmagan - yuzni sanab bo'lmaydi."
    path = capture_camera_frame()
    count, _boxes, annotated = detect_faces(path)
    if count == 0:
        return (
            "Kamerada yuz aniqlanmadi. Yorug'lik yetarli emasmi yoki kameraga "
            "biroz yaqinroq, tekisroq turing."
        )
    base_prompt = prompt or (
        "Ushbu rasmdagi yuzlarni tavsifla: nechta inson, har birining taxminiy "
        "yosh guruhi, jinsi, ifodasi va kayfiyati. Faqat tashqi belgilarni ayt - "
        "hech qanday ism yoki aniq shaxsni da'vo qilma."
    )
    try:
        desc = _vision_provider().describe_image(annotated, base_prompt)
    except Exception as exc:  # noqa: BLE001
        return f"Aniqlangan yuzlar: {count} ta.\n(Vision AI tavsifda xato: {exc})"
    return f"Aniqlangan yuzlar: {count} ta.\n{desc}"


# --------------------------------------------------------------------- qulf
def has_enrollment() -> bool:
    return OWNER_EMB.exists()


def _save_reference_crop(img, face):
    x1, y1, x2, y2 = (int(v) for v in face.bbox)
    pad = int(0.2 * (x2 - x1))
    x0, y0 = max(0, x1 - pad), max(0, y1 - pad)
    x9, y9 = min(img.shape[1], x2 + pad), min(img.shape[0], y2 + pad)
    try:
        cv2.imwrite(str(OWNER_IMG), img[y0:y9, x0:x9])
    except Exception:  # noqa: BLE001
        pass


def enroll_owner() -> str | None:
    """Ega yuzidan bir nechta (to 3ta) namuna yig'ib, embedding'larni saqlaydi.

    Xilma-xil namunalar yorug'lik/burchak o'zgarsa ham tanishni ishonchli qiladi."""
    if not _HAS_INSIGHT:
        return None
    LOGIN_DIR.mkdir(parents=True, exist_ok=True)
    embs = []
    saved_crop = False
    for _ in range(4):
        try:
            path = capture_camera_frame()
        except Exception:  # noqa: BLE001
            time.sleep(0.3)
            continue
        img = cv2.imread(path)
        face = _best_face(img) if img is not None else None
        if face is None:
            time.sleep(0.4)
            continue
        embs.append(_norm(face.embedding))
        if not saved_crop:
            _save_reference_crop(img, face)
            saved_crop = True
        if len(embs) >= 3:
            break
        time.sleep(0.3)
    if not embs:
        return None
    np.save(str(OWNER_EMB), np.stack(embs))
    return str(OWNER_EMB)


def verify_owner():
    """Hozirgi yuzni saqlangan namunalar bilan solishtiradi.

    (mos_mi, qisqa_holat, batafsil) qaytaradi. O'xshashlik - embedding
    kosinusidir; yuqoriroq bo'sag'a xato tanib olishlarni kamaytiradi."""
    if not _HAS_INSIGHT:
        return (False, "model yo'q",
                "insightface o'rnatilmagan - yuz qulfi ishlamaydi, parol bilan kiring.")
    if not has_enrollment():
        return (False, "ro'yxat yo'q", "Avval yuzni ro'yxatga olish kerak.")
    try:
        path = capture_camera_frame()
    except Exception as exc:  # noqa: BLE001
        return (False, "kamera xatosi", str(exc))
    img = cv2.imread(path)
    face = _best_face(img) if img is not None else None
    if face is None:
        return (False, "yuz ko'rinmadi",
                "Kamerada aniq yuz topilmadi (yorug'lik yoki burchakni to'g'rilang).")
    try:
        templates = np.load(str(OWNER_EMB))
    except Exception as exc:  # noqa: BLE001
        return (False, "xotira xatosi", str(exc))
    if templates.ndim == 1:
        templates = templates.reshape(1, -1)
    q = _norm(face.embedding)
    best = max(float(np.dot(q, _norm(t))) for t in templates)
    matched = best >= MATCH_THRESHOLD
    pct = f"{best * 100:.0f}%"
    detail = f"O'xshashlik {pct} (bosiq {int(MATCH_THRESHOLD * 100)}%)."
    return (matched, pct, detail)
