"""yuna_skydive screen (skrinshot va koordinata) testlari."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from PIL import Image

from yuna_skydive import screen


def test_scale_info_and_to_screen_coords():
    info = screen.ScaleInfo(1920, 1080, 1280, 720)
    assert info.scale_x == pytest.approx(1280 / 1920)
    assert info.scale_y == pytest.approx(720 / 1080)
    assert screen.to_screen_coords(640, 360, info) == (960, 540)
    assert screen.to_screen_coords(0, 0, info) == (0, 0)
    assert screen.to_screen_coords(1280, 720, info) == (1919, 1079)


def test_to_screen_coords_clamps_outside_screen():
    info = screen.ScaleInfo(1920, 1080, 1280, 720)
    assert screen.to_screen_coords(-100, -100, info) == (0, 0)
    assert screen.to_screen_coords(99999, 99999, info) == (1919, 1079)


def test_to_screen_coords_with_monitor_offset():
    info = screen.ScaleInfo(1000, 500, 500, 250, left=100, top=50)
    assert screen.to_screen_coords(250, 125, info) == (600, 300)
    assert screen.to_image_coords(600, 300, info) == (250, 125)


def test_scale_info_rejects_bad_dimensions():
    with pytest.raises(screen.ScreenError):
        screen.ScaleInfo(0, 100, 10, 10)
    with pytest.raises(screen.ScreenError):
        screen.ScaleInfo(100, 100, 0, 10)


def test_prepare_image_downscales_and_encodes_jpeg():
    img = Image.new("RGB", (1920, 1080), (30, 60, 90))
    data, info = screen.prepare_image(img, max_side=1280)
    assert data[:2] == b"\xff\xd8"  # JPEG boshi
    assert info.orig_width == 1920 and info.orig_height == 1080
    assert info.img_width == 1280 and info.img_height == 720
    assert info.scale_x == pytest.approx(1280 / 1920)


def test_prepare_image_does_not_upscale_small_image():
    img = Image.new("RGB", (400, 300), (10, 10, 10))
    data, info = screen.prepare_image(img, max_side=1280)
    assert info.img_width == 400 and info.img_height == 300
    assert data[:2] == b"\xff\xd8"


def test_draw_cursor_marker_only_inside_image():
    img = Image.new("RGB", (100, 100), (0, 0, 0))
    same = screen.draw_cursor_marker(img, None)
    assert same is img
    screen.draw_cursor_marker(img, (500, 500))
    assert img.getpixel((50, 50)) == (0, 0, 0)
    screen.draw_cursor_marker(img, (50, 50), radius=10)
    # Halqa chizilgan - markazdan boshqa joyda qizil piksel bor
    reds = sum(
        1
        for x in range(100)
        for y in range(100)
        if img.getpixel((x, y)) == (255, 0, 0)
    )
    assert reds > 0


def test_capture_uses_max_side_and_never_writes_disk(monkeypatch, tmp_path):
    img = Image.new("RGB", (1000, 500), (5, 5, 5))
    monkeypatch.setattr(screen, "_grab_with_rect", lambda idx, with_cursor=True: (img, 0, 0))
    cfg = SimpleNamespace(max_image_side=500, monitor=1)
    data, info = screen.capture(cfg)
    assert info.img_width == 500 and info.img_height == 250
    assert data[:2] == b"\xff\xd8"
    assert not list(tmp_path.iterdir())


def test_capture_passes_monitor_offset(monkeypatch):
    img = Image.new("RGB", (200, 100), (1, 2, 3))
    monkeypatch.setattr(screen, "_grab_with_rect", lambda idx, with_cursor=True: (img, 100, 50))
    data, info = screen.capture(None, monitor_index=2)
    assert info.left == 100 and info.top == 50
    assert screen.to_screen_coords(10, 10, info) == (110, 60)


def test_grab_monitor_uses_mss(monkeypatch):
    class FakeShot:
        size = (200, 100)
        bgra = bytes([10, 20, 30, 255]) * (200 * 100)

    class FakeSct:
        monitors = [
            {"left": 0, "top": 0, "width": 300, "height": 200},
            {"left": 0, "top": 0, "width": 200, "height": 100},
        ]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def grab(self, monitor):
            return FakeShot()

    fake_mss = SimpleNamespace(mss=lambda: FakeSct())
    monkeypatch.setitem(__import__("sys").modules, "mss", fake_mss)
    monkeypatch.setattr(screen, "_cursor_position", lambda: None)
    img = screen.grab_monitor(1, with_cursor=False)
    assert img.size == (200, 100)


def test_screen_size_uses_mss(monkeypatch):
    class FakeSct:
        monitors = [
            {"left": 0, "top": 0, "width": 300, "height": 200},
            {"left": 0, "top": 0, "width": 1920, "height": 1080},
        ]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setitem(__import__("sys").modules, "mss", SimpleNamespace(mss=lambda: FakeSct()))
    assert screen.screen_size() == (1920, 1080)
