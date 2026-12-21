"""Ekran ko'rinishi: skrinshot olish va koordinata moslash.

Model kichraytirilgan (JPEG) rasm koordinatalarida javob beradi. Bu modul
ularni haqiqiy ekran piksel koordinatalariga aylantiradi.
Skrinshotlar diskka SAQLANMAYDI - faqat xotirada bo'ladi.
"""
from __future__ import annotations

import ctypes
import io
import logging
import sys
from dataclasses import dataclass

from PIL import Image, ImageDraw

logger = logging.getLogger("yuna_skydive")

JPEG_QUALITY = 80
_DPI_ENABLED = False


class ScreenError(Exception):
    """Ekran bilan bog'liq xato."""


@dataclass(frozen=True)
class ScaleInfo:
    """Skrinshot o'lchamlari va ekran siljishi."""

    orig_width: int
    orig_height: int
    img_width: int
    img_height: int
    left: int = 0
    top: int = 0

    @property
    def scale_x(self) -> float:
        return self.img_width / self.orig_width if self.orig_width else 1.0

    @property
    def scale_y(self) -> float:
        return self.img_height / self.orig_height if self.orig_height else 1.0

    @property
    def scale(self) -> float:
        return self.scale_x

    def __post_init__(self) -> None:
        if self.orig_width <= 0 or self.orig_height <= 0:
            raise ScreenError("Rasm o'lchami noto'g'ri (musbat bo'lishi kerak).")
        if self.img_width <= 0 or self.img_height <= 0:
            raise ScreenError("Kichraytirilgan rasm o'lchami noto'g'ri.")


def enable_dpi_awareness() -> None:
    """Windows DPI muammosini hal qiladi (bosish joyi siljib ketmasin)."""
    global _DPI_ENABLED
    if _DPI_ENABLED:
        return
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PER_MONITOR_AWARE
        except Exception:  # noqa: BLE001
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:  # noqa: BLE001
                logger.warning("DPI-aware rejimini yoqib bo'lmadi")
    _DPI_ENABLED = True


def clamp(value: float, low: int, high: int) -> int:
    """Qiymatni [low, high] oralig'iga qisadi."""
    return max(low, min(high, int(round(value))))


def to_screen_coords(x: float, y: float, info: ScaleInfo) -> tuple[int, int]:
    """Modeldagi (rasm) koordinatasini haqiqiy ekran koordinatasiga aylantiradi."""
    sx = x / info.scale_x if info.scale_x else x
    sy = y / info.scale_y if info.scale_y else y
    sx += info.left
    sy += info.top
    return clamp(sx, info.left, info.left + info.orig_width - 1), clamp(
        sy, info.top, info.top + info.orig_height - 1
    )


def to_image_coords(x: float, y: float, info: ScaleInfo) -> tuple[int, int]:
    """Ekran koordinatasini kichraytirilgan rasm koordinatasiga aylantiradi."""
    ix = (x - info.left) * info.scale_x
    iy = (y - info.top) * info.scale_y
    return clamp(ix, 0, info.img_width - 1), clamp(iy, 0, info.img_height - 1)


def _cursor_position() -> tuple[int, int] | None:
    """Sichqoncha kursori joyi (xato bo'lsa None)."""
    try:
        import win32gui

        return win32gui.GetCursorPos()
    except Exception:  # noqa: BLE001
        try:
            import pyautogui

            pos = pyautogui.position()
            return int(pos.x), int(pos.y)
        except Exception:  # noqa: BLE001
            return None


def draw_cursor_marker(
    img: Image.Image, pos: tuple[int, int] | None, radius: int = 10
) -> Image.Image:
    """Skrinshotga kursor joyini kichik halqa bilan chizadi."""
    if pos is None:
        return img
    x, y = pos
    if not (0 <= x < img.width and 0 <= y < img.height):
        return img
    try:
        draw = ImageDraw.Draw(img)
        draw.ellipse(
            [x - radius, y - radius, x + radius, y + radius],
            outline=(255, 0, 0),
            width=2,
        )
        draw.line([x - radius - 3, y, x + radius + 3, y], fill=(255, 0, 0), width=1)
        draw.line([x, y - radius - 3, x, y + radius + 3], fill=(255, 0, 0), width=1)
    except Exception:  # noqa: BLE001
        pass
    return img


def prepare_image(
    img: Image.Image,
    max_side: int = 1280,
    left: int = 0,
    top: int = 0,
) -> tuple[bytes, ScaleInfo]:
    """Pillow rasmini kichraytirib JPEG baytga o'giradi va ScaleInfo qaytaradi."""
    orig_width, orig_height = img.size
    if orig_width <= 0 or orig_height <= 0:
        raise ScreenError("Rasm bo'sh.")
    if max_side < 1:
        max_side = 1
    longest = max(orig_width, orig_height)
    if longest > max_side:
        ratio = max_side / float(longest)
        new_size = (
            max(1, int(round(orig_width * ratio))),
            max(1, int(round(orig_height * ratio))),
        )
        work = img.resize(new_size, Image.Resampling.LANCZOS)
    else:
        work = img
    buffer = io.BytesIO()
    if work.mode not in ("RGB", "L"):
        work = work.convert("RGB")
    work.save(buffer, format="JPEG", quality=JPEG_QUALITY)
    data = buffer.getvalue()
    info = ScaleInfo(
        orig_width=orig_width,
        orig_height=orig_height,
        img_width=work.width,
        img_height=work.height,
        left=left,
        top=top,
    )
    return data, info


def _grab_with_rect(
    monitor_index: int = 1, with_cursor: bool = True
) -> tuple[Image.Image, int, int]:
    """mss orqali monitorni oladi: (rasm, left, top)."""
    enable_dpi_awareness()
    try:
        import mss
    except Exception as exc:  # noqa: BLE001
        raise ScreenError(f"mss kutubxonasi topilmadi: {exc}") from exc
    try:
        with mss.mss() as sct:
            monitors = sct.monitors
            if not monitors:
                raise ScreenError("Monitor topilmadi.")
            index = monitor_index
            if index < 0 or index >= len(monitors):
                index = 1 if len(monitors) > 1 else 0
            monitor = monitors[index]
            shot = sct.grab(monitor)
            img = Image.frombytes(
                "RGB", shot.size, shot.bgra, "raw", "BGRX"
            )
    except ScreenError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ScreenError(f"Skrinshot olib bo'lmadi: {exc}") from exc
    left = int(monitor.get("left", 0))
    top = int(monitor.get("top", 0))
    if with_cursor:
        pos = _cursor_position()
        if pos is not None:
            draw_cursor_marker(img, (pos[0] - left, pos[1] - top))
    return img, left, top


def grab_monitor(monitor_index: int = 1, with_cursor: bool = True) -> Image.Image:
    """mss orqali monitorni oladi (monitor_index: mss.monitors indeksi)."""
    img, _left, _top = _grab_with_rect(monitor_index, with_cursor=with_cursor)
    return img


def capture(
    config=None,
    monitor_index: int | None = None,
    with_cursor: bool = True,
) -> tuple[bytes, ScaleInfo]:
    """Skrinshot oladi: (jpeg_bytes, ScaleInfo)."""
    max_side = (
        getattr(config, "max_image_side", 1280) if config is not None else 1280
    )
    index = (
        monitor_index
        if monitor_index is not None
        else getattr(config, "monitor", 1)
        if config is not None
        else 1
    )
    img, left, top = _grab_with_rect(index, with_cursor=with_cursor)
    return prepare_image(img, max_side=max_side, left=left, top=top)


def screen_size(config=None) -> tuple[int, int]:
    """Asosiy monitor o'lchami (kenglik, balandlik)."""
    enable_dpi_awareness()
    try:
        import mss
    except Exception as exc:  # noqa: BLE001
        raise ScreenError(f"mss kutubxonasi topilmadi: {exc}") from exc
    try:
        with mss.mss() as sct:
            monitors = sct.monitors
            if not monitors:
                raise ScreenError("Monitor topilmadi.")
            index = getattr(config, "monitor", 1) if config is not None else 1
            if index < 0 or index >= len(monitors):
                index = 1 if len(monitors) > 1 else 0
            rect = monitors[index]
            return int(rect["width"]), int(rect["height"])
    except ScreenError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ScreenError(f"Ekran o'lchamini olib bo'lmadi: {exc}") from exc
