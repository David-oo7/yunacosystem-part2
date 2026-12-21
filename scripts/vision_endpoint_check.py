"""Bulutdagi /api/v1/vision ni haqiqiy rasm bilan sinash."""
import base64
import io
import json
import os
import sys
import time
import urllib.request

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV = os.path.join(ROOT, ".env")


def read_key() -> str:
    with open(ENV, "r", encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            if line.startswith("BACKEND_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def make_image() -> bytes:
    img = Image.new("RGB", (640, 480), (250, 250, 245))
    d = ImageDraw.Draw(img)
    d.rectangle([60, 60, 300, 260], fill=(220, 70, 60))          # qizil to'rtburchak
    d.ellipse([330, 90, 560, 320], fill=(60, 130, 220))           # ko'k doira
    d.ellipse([120, 300, 200, 380], fill=(240, 200, 40))          # sariq kichik doira
    d.polygon([(300, 430), (360, 340), (420, 430)], fill=(40, 160, 90))
    d.ellipse([330, 90, 560, 320], outline=(10, 10, 10), width=6)  # belgi: qalin doira
    d.line([(300, 200), (420, 200)], fill=(10, 10, 10), width=6)   # strelka chizig'i
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    return buf.getvalue()


def post(url: str, payload: dict, key: str, timeout: float = 120) -> tuple[int, str]:
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except Exception as exc:
        return 0, f"{type(exc).__name__}: {exc}"


def main() -> int:
    key = read_key()
    if not key:
        print("BACKEND_API_KEY topilmadi")
        return 1
    raw = make_image()
    b64 = base64.b64encode(raw).decode()
    data_url = f"data:image/jpeg;base64,{b64}"
    print(f"rasm: {len(raw)} bayt, data-url: {len(data_url)} belgi")

    started = time.time()
    status, body = post(
        "https://yuna-backend-suc3.onrender.com/api/v1/vision",
        {"image": data_url, "prompt": "Bu rasmda nima bor? Qisqa va aniq tushuntir."},
        key,
    )
    print(f"HTTP {status} in {time.time() - started:.1f}s")
    print(body[:1200])
    return 0 if status == 200 else 2


if __name__ == "__main__":
    sys.exit(main())
