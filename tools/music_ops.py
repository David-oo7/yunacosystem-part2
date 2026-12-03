"""
MUSIQA BO'LIMI: YouTube'dan qo'shiq TOPIB, LAPTOPDA ijro etish va lokal
kutubxonani boshqarish.

Ikkita manba:
1) YOUTUBE - `yt-dlp` orqali qidiriladi va audio yuklab olinadi (laptopning
   o'zida chalinadi, ya'ni bot haqiqatan "qo'yib beradi"). yt-dlp bo'lmasa
   YouTube HTML'ini o'qib, baribir natija ro'yxatini qaytaradi (keyin
   faqat brauzer orqali ochish tavsiya etiladi).
2) LOKAL KUTUBXONA - config.music_dir (standart: loyiha ildizidagi `music/`)
   papkasidagi audio fayllar. Alohida indeks fayl YOK: papkadagi narsa -
   kutubxona. Shunda foydalanuvchi qo'lda mp3 tashlab qo'ysa ham darhol
   ko'rinadi.

IJRO (playback) muhandisligi:
- Windows'ning MCI (winmm.dll) interfeysi ishlatiladi: `open/play/pause/
  resume/stop/close` - qo'shimcha pleyer o'rnatish shart emas va bot to'xtatib
  yoki davom ettira oladi.
- Barcha MCI chaqiruvlari BITTA thread orqali ketadi (mciSendStringW thread-local
  holat saqlaydi - xilma-xil thread'dan chaqirsak "device not registered" xatosi
  chiqishi mumkin).
- MCI ochisa (masalan .m4a/.opus) -> `os.startfile` (Windows standart pleyeri)
  bilan fallback; bunda to'xtatish media-tugmalari orqali yuboriladi.
- Kesh: memory/music_cache - bir marta yuklangan qo'shiq keyingi safar OFFLINE
  ijro etiladi (video_id bo'yicha topiladi).

Xavfsizlik: bu modul HICH QACHON fayl o'chirmaydi (`library_remove` yo'q) -
ochirish kerak bo'lsa, tasdiq so'raydigan `delete_file` tool'i ishlatiladi.
"""
from __future__ import annotations

import concurrent.futures
import ctypes
import html
import os
import re
import shutil
import subprocess
import time
import urllib.parse
from pathlib import Path

from core.config import config
from tools import system_ops

AUDIO_EXTS = {".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".wma", ".aac"}
_MCI_ALIAS = "aeliraMusic"
_MAX_RESULTS = 10

# ---- Holat (process ichida, vaqtinchalik) ----------------------------------
# user_id -> oxirgi qidiruv natijalari (indeks orqali "play" qilish uchun)
_last_results: dict[str, list[dict]] = {}
# hozirgi trek: {"title", "path", "engine", "started", "source"}
_now_playing: dict | None = None

_mci_pool = concurrent.futures.ThreadPoolExecutor(
    max_workers=1, thread_name_prefix="aelira-mci"
)


# ------------------------------- Papkalar -----------------------------------


def music_dir() -> Path:
    """Lokal kutubxona papkasi (yo'q bo'lsa yaratiladi)."""
    d = Path(config.music_dir)
    d.mkdir(parents=True, exist_ok=True)
    return d


def cache_dir() -> Path:
    """Yuklab olingan qo'shiqlar keshi (offline ijro uchun)."""
    d = Path(config.db_path).with_name("music_cache")
    d.mkdir(parents=True, exist_ok=True)
    return d


# --------------------------- MCI ijro etuvchi -------------------------------


def _mci(command: str, timeout: float = 8.0) -> tuple[int, str]:
    """mciSendStringW - bitta doimiy thread orqali (holat bir joyda qolsin)."""

    def _call() -> tuple[int, str]:
        buf = ctypes.create_unicode_buffer(512)
        err = ctypes.windll.winmm.mciSendStringW(str(command), buf, 512, 0)
        if err:
            desc = ctypes.create_unicode_buffer(256)
            ctypes.windll.winmm.mciGetErrorStringW(err, desc, 256)
            return err, desc.value
        return 0, buf.value

    try:
        return _mci_pool.submit(_call).result(timeout=timeout)
    except concurrent.futures.TimeoutError:
        return -1, "MCI javob bermadi (timeout)"
    except Exception as e:  # noqa: BLE001
        return -1, str(e)


def _mci_play(path: str) -> bool:
    """MCI orqali ochib ijro etish. Muvaffaqiyatli bo'lsa True."""
    _mci(f"close {_MCI_ALIAS}")  # eski/qolgan qulfni bo'shatamiz
    quoted = '"' + path.replace('"', "\\\"") + '"'
    opened = False
    for dtype in ("mpegvideo", "waveaudio", ""):
        cmd = f"open {quoted}"
        if dtype:
            cmd += f" type {dtype}"
        cmd += f" alias {_MCI_ALIAS}"
        err, _msg = _mci(cmd)
        if not err:
            opened = True
            break
    if not opened:
        return False
    err, msg = _mci(f"play {_MCI_ALIAS}")
    if err:
        _mci(f"close {_MCI_ALIAS}")
        raise RuntimeError(msg or "play xatosi")
    return True


def _mci_mode() -> str:
    err, mode = _mci(f"status {_MCI_ALIAS} mode")
    return "" if err else (mode or "").lower()


def play_file(path: str, title: str = "", source: str = "local") -> str:
    """Faylni laptopda ijro etadi (MCI, bo'lmasa standart pleyer)."""
    global _now_playing
    p = Path(path)
    if not p.exists():
        return f"Xato: fayl topilmadi: {path}"

    engine = "mci"
    try:
        ok = _mci_play(str(p.resolve()))
    except Exception:
        ok = False
    if not ok:
        engine = "shell"
        try:
            os.startfile(str(p))  # noqa: S606 - Windows standart amali
        except Exception as e:  # noqa: BLE001
            return f"Xato: ijro etib bo'lmadi ({e}): {p.name}"

    _now_playing = {
        "title": title or p.stem,
        "path": str(p),
        "engine": engine,
        "source": source,
        "started": time.time(),
    }
    return f"▶ Ijro etilmoqda: {title or p.name}"


def pause_resume() -> str:
    """Ijroni to'xtatib turish / davom ettirish."""
    if _now_playing is None:
        return "Hozir hech narsa ijro etilmayapti."
    if _now_playing.get("engine") == "shell":
        system_ops.media_control("playpause")
        return "⏯ Media-tugmasi yuborildi (pleyerning o'zida ko'rinadi)."
    mode = _mci_mode()
    if mode == "playing":
        _mci(f"pause {_MCI_ALIAS}")
        return f"⏸ To'xtatib turildi: {_now_playing['title']}"
    if mode == "paused":
        _mci(f"resume {_MCI_ALIAS}")
        return f"▶ Davom etmoqda: {_now_playing['title']}"
    return "⚠️ Ijro holatini aniqlab bo'lmadi - ⏹ to'xtatib, qayta qo'yib bering."


def stop() -> str:
    """Ijroni to'liq to'xtatadi va qulfni bo'shatadi."""
    global _now_playing
    if _now_playing is None:
        return "To'xtatadigan narsa yo'q - ijro faol emas."
    title = _now_playing.get("title", "")
    if _now_playing.get("engine") == "shell":
        system_ops.media_control("stop")
    else:
        _mci(f"stop {_MCI_ALIAS}")
        _mci(f"close {_MCI_ALIAS}")
    _now_playing = None
    return f"⏹ To'xtatildi: {title}"


def status_text() -> str:
    if _now_playing is None:
        return "⏹ Ijro faol emas."
    mode = _mci_mode() if _now_playing.get("engine") == "mci" else "shell"
    elapsed = int(time.time() - _now_playing.get("started", time.time()))
    return (
        f"🎧 {mode or 'ijroda'}: {_now_playing['title']}\n"
        f"Manba: {_now_playing['source']} · {elapsed} soniya o'tdi\n"
        f"Fayl: {_now_playing['path']}"
    )


# ---------------------------- YouTube qismi --------------------------------


def _ffmpeg_location() -> str:
    """ffmpeg yo'li: PATH'da yoki imageio-ffmpeg paketida (mp3 uchun kerak)."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return ""


def _cookie_opts() -> dict:
    """YouTube cookie sozlamalari (.env: MUSIC_COOKIE_BROWSER / MUSIC_COOKIES_FILE).

    Kerak: YouTube yuklab olishni "Sign in to confirm you're not a bot"
    bilan to'sadi. YouTube'ga kirgan brauzerning cookie'si buni yechadi.
    """
    cookies_file = getattr(config, "music_cookies_file", "")
    if cookies_file and Path(cookies_file).is_file():
        return {"cookiefile": cookies_file}
    browser = getattr(config, "music_cookie_browser", "")
    if browser:
        return {"cookiesfrombrowser": (browser,)}
    return {}


def _ydl(extra: dict | None = None):
    """YoutubeDL ob'ektini yasaydi (yt-dlp bo'lmasa None)."""
    try:
        import yt_dlp  # type: ignore
    except Exception:
        return None
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
        "socket_timeout": 20,
    }
    loc = _ffmpeg_location()
    if loc:
        opts["ffmpeg_location"] = loc
    opts.update(_cookie_opts())
    opts.update(extra or {})
    return yt_dlp.YoutubeDL(opts)


def _html_yt_search(query: str, max_results: int) -> list[dict]:
    """YouTube qidiruv sahifasini (HTML) o'qib videolarni ajratadi.

    yt-dlp'ning `ytsearch` extractor'i ba'zan bo'sh ro'yxat qaytaradi
    (huquqiy/blok sahifalari), shuning uchun bu asosiy yo'llardan biri.
    Sahifadagi ma'lumot JSON ko'rinishida - har bir "videoRenderer":{
    bloki o'z ichidagi videoId/title/ownerText/lengthText bilan olinadi.
    """
    from tools import web_search

    url = (
        "https://www.youtube.com/results?search_query="
        + urllib.parse.quote_plus(query)
    )
    try:
        page = web_search._http_get(url, timeout=25)
    except RuntimeError as e:
        raise RuntimeError(f"YouTube sahifasi o'qilmadi: {e}") from e

    out: list[dict] = []
    seen: set[str] = set()
    for block in page.split('"videoRenderer":{')[1:]:
        block = block[:8000]
        vid_m = re.search(r'"videoId":"([\w\-]{11})"', block)
        title_m = re.search(r'"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"', block)
        if not vid_m or not title_m:
            continue
        vid = vid_m.group(1)
        if vid in seen:
            continue
        seen.add(vid)
        chan_m = re.search(
            r'"ownerText":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"', block
        )
        dur_m = re.search(r'"lengthText":\{"accessibility":.*?"simpleText":"([^"]+)"', block) \
            or re.search(r'"lengthText":\{"simpleText":"([^"]+)"', block)
        out.append({
            "id": vid,
            "title": _json_string(title_m.group(1)),
            "url": f"https://www.youtube.com/watch?v={vid}",
            "channel": _json_string(chan_m.group(1)) if chan_m else "",
            "duration": (dur_m.group(1) if dur_m else ""),
        })
        if len(out) >= max_results:
            break
    return out


def _json_string(raw: str) -> str:
    """JSON ichidagi qatorni (&amp;, \\u0026, \\\" kabi) toza matnga yozadi."""
    import json

    try:
        value = json.loads('"' + raw + '"')
    except Exception:  # noqa: BLE001 - yaroqsiz escape'da qo'pol matn qoladi
        value = raw
    return html.unescape(value).strip()


_YT_WATCH_RE = re.compile(r"(?:youtube\.com/watch\?v=|youtu\.be/)([\w\-]{11})")


def _web_yt_search(query: str, max_results: int) -> list[dict]:
    """Oxirgi zaxira yo'l: oddiy onlayn qidiruvdan YouTube havolalari.

    YouTube sahifasi bloklanganda yoki bo'sh qaytganda ham ishlaydi -
    DuckDuckGo/Bing 'watch?v=' havolalarini qaytaradi.
    """
    from tools import web_search

    try:
        hits = web_search.search_items(
            f"{query} youtube", max_results=max(6, max_results * 2)
        )
    except RuntimeError as e:
        # Bu yerdagi xato matnini yt_search o'zi "YouTube qidiruvi
        # ishlamadi: ..." bilan boshlaydi - ikki marta takrorlanmasin.
        raise RuntimeError(f"onlayn qidiruv: {e}") from e

    out: list[dict] = []
    seen: set[str] = set()
    for hit in hits:
        m = _YT_WATCH_RE.search(hit.get("url") or "")
        if not m:
            continue
        vid = m.group(1)
        if vid in seen:
            continue
        seen.add(vid)
        title = re.sub(r"\s*[-\u2013|]\s*YouTube\s*$", "", (hit.get("title") or "").strip())
        out.append({
            "id": vid,
            "title": title or vid,
            "url": f"https://www.youtube.com/watch?v={vid}",
            "channel": "",
            "duration": "",
        })
        if len(out) >= max_results:
            break
    return out


def yt_search(query: str, max_results: int = 8) -> list[dict]:
    """YouTube'dan qo'shiqlarni qidiradi -> [{id,title,url,channel,duration}]."""
    primary_error: Exception | None = None
    out: list[dict] = []
    ydl = _ydl({"extract_flat": "in_playlist"})
    if ydl is not None:
        try:
            info = ydl.extract_info(f"ytsearch{max_results}:{query}", download=False)
        except Exception as e:  # noqa: BLE001
            primary_error = e
            info = None
        for entry in (info or {}).get("entries") or []:
            vid = (entry or {}).get("id") or ""
            if not vid:
                continue
            out.append({
                "id": vid,
                "title": entry.get("title") or vid,
                "url": entry.get("url") or f"https://www.youtube.com/watch?v={vid}",
                "channel": entry.get("channel") or entry.get("uploader") or "",
                "duration": _fmt_seconds(entry.get("duration") or 0),
            })
            if len(out) >= max_results:
                break
    if out:
        return out

    # Zaxira yo'llar: avval YouTube sahifasi (JSON bloklari), bo'lmasa
    # oddiy onlayn qidiruv. yt-dlp'ning `ytsearch` extractor'i bu muhitda
    # ba'zan BO'SH ro'yxat qaytaradi (video'ni ochish esa ishlaydi).
    errors: list[str] = []
    if primary_error is not None:
        errors.append(f"yt-dlp: {primary_error}")
    for fallback in (_html_yt_search, _web_yt_search):
        try:
            items = fallback(query, max_results)
        except Exception as e:  # noqa: BLE001
            errors.append(str(e))
            continue
        if items:
            return items
    if errors:
        raise RuntimeError("YouTube qidiruvi ishlamadi: " + "; ".join(errors))
    return out


def _fmt_seconds(value) -> str:
    try:
        sec = int(value)
    except (TypeError, ValueError):
        return ""
    if sec <= 0:
        return ""
    return f"{sec // 60}:{sec % 60:02d}"


def _safe_name(title: str, video_id: str) -> str:
    base = re.sub(r"[^\w\s\-.'()\[\]\u0080-\uFFFF]", " ", title or "").strip()
    base = re.sub(r"\s+", " ", base)[:80]
    if not base:
        # Nom bo'sh qolsa video_id'ni ikki marta yozmaymiz.
        return video_id
    return f"{base} [{video_id}]"


def _find_cached(video_id: str) -> Path | None:
    """Keshda bu video'ning audio fayli bormi? (offline ijro uchun).

    Eslatma: glob'da [ ] belgisi "karakter sinfi" hisoblanadi - video_id ichida
    - va _ bo'lgani uchun ularni kvadrat qavsga OLMAYMIZ (bog'lab qo'yish xato
    natija berardi).
    """
    if not video_id:
        return None
    for folder in (cache_dir(), music_dir()):
        for f in folder.glob(f"*{video_id}*"):
            if f.suffix.lower() in AUDIO_EXTS:
                return f
    return None


def yt_download(target_url: str, dest: Path, as_mp3: bool = True) -> Path:
    """Bitta videoni audio sifatida yuklab olib, fayl yo'lini qaytaradi."""
    opts = {
        "skip_download": False,
        # "max_downloads": 1 BU YERDA BO'LMASTI: bitta URL berilganda ham
        # yt-dlp yuklash tugagach "Maximum number of downloads reached" bilan
        # xato ko'tarib, tayyor faylni qaytarmas edi.
        "outtmpl": str(dest / "%(title).80B [%(id)s].%(ext)s"),
        "format": "bestaudio[ext=m4a]/bestaudio/best",
    }
    if as_mp3 and _ffmpeg_location():
        # yt-dlp'da sozlamalar konstruktorda beriladi (ob'ekt ichida
        # o'zgartirib bo'lmaydi) - shuning uchun postprocessor shu yerda.
        opts["postprocessors"] = [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }]
        opts["format"] = "bestaudio/best"
    # ffmpeg yo'q bo'lsa - mp3'ga aylantirib bo'lmaydi, m4a bilan qoleylik.
    ydl = _ydl(opts)
    if ydl is None:
        raise RuntimeError(
            "yt-dlp o'rnatilmagan. Yucing:  pip install yt-dlp"
        )

    try:
        info = ydl.extract_info(target_url, download=True)
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"Yuklab bo'lmadi (yt-dlp): {e}") from e
    except Exception as e:  # noqa: BLE001
        text = str(e)
        if "not a bot" in text or "Sign in to confirm" in text:
            raise RuntimeError(
                "Yuklab bo'lmadi: YouTube 'bot emassizmi?' deb tekshirdi. "
                "Yechim - YouTube'ga kirgan brauzer cookie'sini ulash:\n"
                "• .env fayliga MUSIC_COOKIE_BROWSER=chrome (yoki edge/firefox) "
                "yozing, so'ng botni qayta ishga tushiring;\n"
                "• yoki MUSIC_COOKIES_FILE=cookies.txt (brauzer qo'shimchasi "
                "bilan eksport qilingan fayl).\n"
                "Shu bilan birga qo'shiqni brauzerda ochish ham ishlaydi."
            ) from e
        raise RuntimeError(f"Yuklab bo'lmadi: {text[:300]}") from e

    # Qaysi fayl tushdi? (yt-dlp requested_downloads'da aniq yo'l beradi)
    for d in (info or {}).get("requested_downloads") or []:
        fp = d.get("filepath")
        if fp and Path(fp).exists():
            return Path(fp)
    vid = (info or {}).get("id", "")
    stem = _safe_name((info or {}).get("title", ""), vid)
    # glob'da [ ] sinf hisoblanadi (nom shu belgilar bilan tuzilgan) - shuning
    # uchun iterdir + startswith ishlatamiz, eng yangi fayl oldin.
    candidates = sorted(
        dest.iterdir(), key=lambda f: f.stat().st_mtime, reverse=True
    )
    for f in candidates:
        if not f.is_file() or f.suffix.lower() not in AUDIO_EXTS:
            continue
        if (vid and vid in f.name) or f.name.startswith(stem[:40]):
            return f
    raise RuntimeError("Yuklangan fayl topilmadi (nom/shablon mos kelmadi)")


# --------------------------- Natijalar/objekt --------------------------------


def _index_for(target: str, user_id: int | None) -> dict | None:
    """"3", "q:sepida", "https://..." kabi nishonni natija ob'ektiga yozadi."""
    target = str(target or "").strip()
    if not target:
        return None
    results = _last_results.get(str(user_id), [])
    if target.isdigit():
        idx = int(target)
        if 1 <= idx <= len(results):
            return results[idx - 1]
        return None
    if target.lower().startswith(("http://", "https://", "youtube.com", "youtu.be", "yt:")):
        url = target[3:] if target.lower().startswith("yt:") else target
        if not url.lower().startswith("http"):
            url = "https://www.youtube.com/watch?v=" + url.split("=")[-1]
        return {"id": url, "title": url, "url": url, "channel": "", "duration": ""}
    if target.lower().startswith("q:"):
        query = target[2:].strip()
        found = yt_search(query, 3)
        return found[0] if found else None
    # oddiy matn - avval kutubxonadan, bo'lmasa YouTube'ndan qidiriladi
    return None


def format_results(items: list[dict], heading: str) -> str:
    lines = [heading, ""]
    for i, it in enumerate(items, 1):
        dur = f" ({it['duration']})" if it.get("duration") else ""
        chan = f" — {it['channel']}" if it.get("channel") else ""
        lines.append(f"{i}. {it['title']}{dur}{chan}")
    lines.append("")
    lines.append("Raqamni yozing (masalan «2») yoki tugmani bosing.")
    return "\n".join(lines)


def results_for(user_id: int | None) -> list[dict]:
    """Telegram qatlami uchun: oxirgi qidiruv natijalari."""
    return list(_last_results.get(str(user_id), []))


# --------------------------- LOCAL kutubxona --------------------------------


def library_files(query: str = "") -> list[Path]:
    d = music_dir()
    items = [
        f for f in d.rglob("*")
        if f.is_file() and f.suffix.lower() in AUDIO_EXTS
    ]
    if query:
        q = query.lower()
        items = [f for f in items if q in f.stem.lower()]
    return sorted(items, key=lambda f: f.stat().st_mtime, reverse=True)


def _library_listing(query: str = "") -> str:
    files = library_files(query)
    if not files:
        return (
            f"📂 Kutubxona bo'sh: {music_dir()}\n\n"
            "Qanday to'ldiriladi:\n"
            "• YouTube'dan: «qo'shiqni kutubxonaga saqla» (💾 tugmasi ham bor)\n"
            f"• Qo'lda: {config.music_dir} papkasiga mp3 tashlasangiz, darhol ko'rinadi"
        )
    total = sum(f.stat().st_size for f in files)
    lines = [
        f"📂 Lokal kutubxona ({len(files)} ta trek, {total / 1048576:.1f} MB)",
        f"Papka: {music_dir()}",
        "",
    ]
    for i, f in enumerate(files[:40], 1):
        rel = f.relative_to(music_dir())
        lines.append(f"{i}. {f.stem} [{f.suffix.lstrip('.')}]  {_fmt_size(f.stat().st_size)}")
        lines.append(f"   {rel}")
    if len(files) > 40:
        lines.append(f"... va yana {len(files) - 40} ta")
    lines.append("")
    lines.append("Raqamni yozing (masalan «1») yoki «kutubxonada X ni qo'yib ber».")
    return "\n".join(lines)


def _fmt_size(num: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024:
            return f"{num:.1f}{unit}"
        num /= 1024
    return f"{num:.1f}TB"


def open_library_folder() -> str:
    d = music_dir()
    try:
        os.startfile(str(d))  # noqa: S606
        return f"📁 Papka ochildi: {d}"
    except Exception as e:  # noqa: BLE001
        return f"Xato: papkani ochib bo'lmadi ({e}): {d}"


# ------------------------------ Asosiy API ----------------------------------


def music_ops(
    action: str,
    query: str = "",
    target: str = "",
    source: str = "youtube",
    max_results: int = 8,
    user_id: int | None = None,
) -> str:
    """Bitta kirish nuqtasi - registry shu funksiyani chaqiradi.

    action:
      search        - qidirish (source: youtube | local)
      play          - topilganni ijro etish (target: raqam | URL | "q:so'z")
      save          - kutubxonaga yuklab olish (shu bilan ijro ham)
      pause         - to'xtatib turish / davom ettirish
      stop          - ijroni to'xtatish
      status        - hozir nima chalyapti
      library_list  - lokal kutubxona ro'yxati
      library_play  - kutubxonadan ijro etish (raqam yoki nom bo'lak)
      library_add   - berilgan fayl/papkadan kutubxonaga nusxa olish
      open_folder   - kutubxona papkasini Explorer'da ochish
    """
    action = (action or "").strip().lower()
    try:
        max_results = max(1, min(int(max_results or 8), _MAX_RESULTS))
    except (TypeError, ValueError):
        max_results = 8

    if action == "search":
        return _action_search(query, source, max_results, user_id)
    if action == "play":
        return _action_play(query, target, user_id, save=False)
    if action == "save":
        return _action_play(query, target, user_id, save=True)
    if action == "pause":
        return pause_resume()
    if action == "stop":
        return stop()
    if action == "status":
        return status_text()
    if action == "library_list":
        return _library_listing(query)
    if action == "library_play":
        return _action_library_play(target or query)
    if action == "library_add":
        return _action_library_add(target or query)
    if action == "open_folder":
        return open_library_folder()
    return (
        f"Xato: noma'lum action '{action}'. Mumkin bo'lganlar: search, play, save, "
        "pause, stop, status, library_list, library_play, library_add, open_folder."
    )


def _action_search(query: str, source: str, max_results: int, user_id) -> str:
    query = (query or "").strip()
    if not query:
        return (
            "Xato: qidiruv so'zi berilmadi. Masalan: «Sevara - Yuregimni qo'yib ket» "
            "yoki «musiqa qo'yib ber sevgi haqida»."
        )
    if (source or "youtube").lower() in ("local", "lokal", "kutubxona", "library"):
        _last_results[str(user_id)] = []
        return _library_listing(query)

    try:
        items = yt_search(query, max_results)
    except Exception as e:  # noqa: BLE001
        return f"⚠️ {e}\n\nMaslahat: pip install yt-dlp (bir marta) va qayta urinib ko'ring."
    if not items:
        return f"🔎 YouTube'dan «{query}» bo'yicha hech narsa topilmadi."
    _last_results[str(user_id)] = items
    return format_results(items, f"🎵 YouTube natijalari: «{query}» ({len(items)} ta)")


def _action_play(query: str, target: str, user_id, save: bool = False) -> str:
    """Tanlangan trekkni yuklab olib, laptopda ijro etadi.

    save=True bo'lsa fayl kutubxona papkasiga tushadi (offline saqlanadi).
    """
    item = _index_for(target, user_id)
    if item is None and (query or "").strip():
        # target berilmagan - so'rov bo'yicha birinchi natijani olamiz
        found = _index_for("q:" + query.strip(), user_id)
        if found:
            item = found
    if item is None:
        if not target:
            return (
                "Xato: qaysi qo'shiqni aytishni tushunmadim - raqamni yozing "
                "(masalan «1») yoki nomini ayting."
            )
        return (
            f"Xato: «{target}» bo'yicha natija topilmadi - avval qidiruvni "
            "yuboring («YouTube'dan X ni qidirib top»)."
        )

    vid = str(item.get("id") or "")
    title = item.get("title") or vid
    dest = music_dir() if save else cache_dir()

    cached = _find_cached(vid) if vid and len(vid) == 11 else None
    if cached is not None:
        path = cached
        note = "Keshdan olindi (qayta yuklash kerak emas edi)."
    else:
        try:
            path = yt_download(item["url"], dest, as_mp3=True)
        except Exception as e:  # noqa: BLE001
            return (
                f"⚠️ Yuklab olib bo'lmadi: {e}\n"
                f"Title: {title}\nURL: {item.get('url', '')}\n\n"
                "Yo'llar: 1) «youtubeda <nom> ni och» (brauzerda chalinadi), "
                "2) pip install -U yt-dlp"
            )
        note = f"Yuklandi: {path.name} ({_fmt_size(path.stat().st_size)})"

    played = play_file(str(path), title=title, source="youtube")
    if save:
        return f"💾 {note}\nKutubxona: {music_dir()}\n\n{played}"
    return played


def _action_library_play(target: str) -> str:
    files = library_files()
    target = str(target or "").strip()
    if not files:
        return _library_listing()
    chosen: Path | None = None
    if target.isdigit():
        idx = int(target)
        if 1 <= idx <= len(files):
            chosen = files[idx - 1]
        else:
            return f"Xato: raqam oralig'ida emas (1..{min(len(files), 40)})."
    elif target:
        q = target.lower()
        matches = [f for f in files if q in f.stem.lower()]
        if not matches:
            return f"📂 Kutubxonadan «{target}» topilmadi. ({len(files)} trek bor)"
        chosen = matches[0]
        if len(matches) > 1:
            listed = "\n".join(
                f"{i}. {m.stem}" for i, m in enumerate(matches[:10], 1)
            )
            return (
                f"«{target}» bir nechta trekkga mos keldi — raqamni yozing:\n{listed}"
            )
    else:
        chosen = files[0]

    if chosen is None:
        return f"Xato: «{target}» trekkga mos kelmadi."
    return play_file(str(chosen), title=chosen.stem, source="local")


def _action_library_add(path_text: str) -> str:
    """Berilgan fayl yoki papkadagi audio'larni kutubxonaga nusxalaydi."""
    src = Path(str(path_text or "").strip()).expanduser()
    if not str(src).strip() or not src.exists():
        shown = str(path_text or "").strip() or "(bo'sh)"
        return f"Xato: yo'l topilmadi: {shown}"
    dest = music_dir()
    if src.is_dir():
        files = [
            f for f in src.rglob("*")
            if f.is_file() and f.suffix.lower() in AUDIO_EXTS
        ]
    elif src.suffix.lower() in AUDIO_EXTS:
        files = [src]
    else:
        return f"Xato: bu audio fayl emas ({src.suffix}): {src.name}"
    if not files:
        return f"📂 {src} da audio fayl topilmadi."
    copied = 0
    skipped = 0
    for f in files:
        to = dest / f.name
        if to.exists() and to.stat().st_size == f.stat().st_size:
            skipped += 1
            continue
        try:
            shutil.copy2(f, to)
            copied += 1
        except Exception as e:  # noqa: BLE001
            return f"Xato: nusxalab bo'lmadi ({e}): {f.name}"
    msg = f"✅ Kutubxonaga qo'shildi: {copied} ta fayl → {dest}"
    if skipped:
        msg += f"\n(allaqachon bor edi: {skipped} ta)"
    return msg
