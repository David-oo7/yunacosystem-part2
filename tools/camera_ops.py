"""
Laptop kamerasidan (webcam) kadr olish va uni tahlil qilish.
"""
import time
from pathlib import Path
import cv2

from tools.cleanup_ops import cleanup_dir

CAMERA_DIR = Path(__file__).resolve().parent.parent / "memory" / "camera"
CAMERA_INDEX = 0
MAX_SAVED_FRAMES = 200
MAX_VIDEO_SECONDS = 30


def capture_camera_frame() -> str:
    """Webcam'dan bitta kadr oladi, JPEG sifatida saqlaydi va fayl yo'lini qaytaradi."""
    CAMERA_DIR.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        raise RuntimeError(
            "Kamera topilmadi yoki band (boshqa dastur ishlatayotgan bo'lishi mumkin)."
        )
    try:
        # Ba'zi kameralarda birinchi kadrlar qorong'i/eskirgan chiqadi - bir necha marta o'qib tashlaymiz
        frame = None
        for _ in range(4):
            ok, frame = cap.read()
        if not ok or frame is None:
            raise RuntimeError("Kameradan kadr o'qib bo'lmadi.")
        filename = CAMERA_DIR / f"cam_{int(time.time() * 1000)}.jpg"
        cv2.imwrite(str(filename), frame)
        cleanup_dir(CAMERA_DIR, keep_last=MAX_SAVED_FRAMES, pattern="cam_*.jpg")
        return str(filename)
    finally:
        cap.release()


def record_camera_video(duration: int = 5, fps: int = 20) -> str:
    """Webcam'dan `duration` soniyalik video yozib oladi, MP4 fayl sifatida
    saqlaydi va yo'lini qaytaradi (Telegram'ga yuboriladi)."""
    duration = max(1, min(int(duration or 5), MAX_VIDEO_SECONDS))
    fps = max(5, min(int(fps or 20), 30))
    CAMERA_DIR.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        raise RuntimeError(
            "Kamera topilmadi yoki band (boshqa dastur ishlatayotgan bo'lishi mumkin)."
        )
    filename = CAMERA_DIR / f"camvid_{int(time.time() * 1000)}.mp4"
    try:
        # Kamera kadr o'lchamini so'raymiz (muvaffaqiyatsiz 640x480)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 640
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 480
        writer = cv2.VideoWriter(
            str(filename), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height)
        )
        if not writer.isOpened():
            raise RuntimeError("Video fayl yozishga ochilmadi.")
        try:
            deadline = time.time() + duration
            while time.time() < deadline:
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                writer.write(frame)
        finally:
            writer.release()
        if not filename.exists() or filename.stat().st_size == 0:
            raise RuntimeError("Kameradan video yozib olinmadi.")
        cleanup_dir(CAMERA_DIR, keep_last=30, pattern="camvid_*.mp4")
        return str(filename)
    finally:
        cap.release()


def analyze_camera(prompt: str = "Kamerada hozir nima ko'rinyapti? Batafsil tushuntir.") -> str:
    from providers.factory import get_vision_provider

    path = capture_camera_frame()
    provider = get_vision_provider()
    return provider.describe_image(path, prompt)
