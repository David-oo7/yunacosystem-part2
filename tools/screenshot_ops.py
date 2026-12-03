"""
Skrinshot olish va uni vision-model orqali tahlil qilish.
"""
import time
from pathlib import Path
import mss
import mss.tools

from tools.cleanup_ops import cleanup_dir

SCREENSHOT_DIR = Path(__file__).resolve().parent.parent / "memory" / "screenshots"
MAX_SAVED_SCREENSHOTS = 200


def capture_screenshot() -> str:
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    filename = SCREENSHOT_DIR / f"shot_{int(time.time())}.png"
    with mss.mss() as sct:
        monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
        img = sct.grab(monitor)
        mss.tools.to_png(img.rgb, img.size, output=str(filename))
    cleanup_dir(SCREENSHOT_DIR, keep_last=MAX_SAVED_SCREENSHOTS, pattern="shot_*.png")
    return str(filename)


def analyze_screenshot(prompt: str = "Ushbu skrinshotda nima ko'rinyapti? Batafsil tushuntir.") -> str:
    from providers.factory import get_vision_provider

    path = capture_screenshot()
    provider = get_vision_provider()
    description = provider.describe_image(path, prompt)
    return description
