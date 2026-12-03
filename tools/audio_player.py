"""
Audio faylni ijro etish (agentning ovozli javobi shu yerdan chiqadi).

Asosiy yo'l - Windows MCI (winmm.dll): `open` + `play` + holatni kuzatish.
Qo'shimcha pleyer o'rnatish shart emas va playsound'ga bog'liq qolmaymiz
(playsound Python 3.12/Windows 11'da ba'zan jim ishlaydi yoki xato beradi).

Zaxira yo'llar: playsound -> os.startfile (standart Windows pleyeri).

Har bir chaqiruv o'z alias'ini oladi (`aeliraVoiceN`) - shunda musiqa
bo'limining doimiy `aeliraMusic` alias'i bilan urishmaydi. Barcha MCI
buyruqlari BITTA thread orqali ketadi (mciSendStringW thread-local holat
saqlaydi).
"""
import concurrent.futures
import ctypes
import itertools
import os
import time
from pathlib import Path

_mci_pool = concurrent.futures.ThreadPoolExecutor(
    max_workers=1, thread_name_prefix="aelira-voice-mci"
)
_alias_seq = itertools.count(1)


def _mci(command: str, timeout: float = 10.0) -> tuple[int, str]:
    """mciSendStringW - doimiy bitta thread orqali."""

    def _call() -> tuple[int, str]:
        buf = ctypes.create_unicode_buffer(512)
        err = ctypes.windll.winmm.mciSendStringW(str(command), buf, 512, 0)
        if err:
            desc = ctypes.create_unicode_buffer(256)
            ctypes.windll.winmm.mciGetErrorStringW(err, desc, 256)
            return err, desc.value or f"MCI xatosi {err}"
        return 0, buf.value

    try:
        return _mci_pool.submit(_call).result(timeout=timeout)
    except concurrent.futures.TimeoutError:
        return -1, "MCI javob bermadi (timeout)"
    except Exception as e:  # noqa: BLE001
        return -1, str(e)


def _open_alias(path: str, alias: str) -> bool:
    """Faylni MCI'ga ochadi. Turini qo'lda sinab ko'ramiz (mp3/wav/...)."""
    quoted = '"' + path.replace('"', "\\\"") + '"'
    for dtype in ("mpegvideo", "waveaudio", ""):
        cmd = f"open {quoted}"
        if dtype:
            cmd += f" type {dtype}"
        cmd += f" alias {alias}"
        err, _msg = _mci(cmd)
        if not err:
            return True
    return False


def _mode(alias: str) -> str:
    err, mode = _mci(f"status {alias} mode")
    return "" if err else (mode or "").lower()


def _set_volume(alias: str, volume: int) -> None:
    """MCI `setaudio ... volume` (0-1000). Qo'llab-quvvatlanmasa jim o'tadi."""
    try:
        level = max(0, min(1000, int(volume) * 10))
    except (TypeError, ValueError):
        return
    _mci(f"setaudio {alias} volume to {level}")


def _play_mci(path: str, block: bool, max_wait: float,
              volume: int | None = None) -> bool:
    alias = f"aeliraVoice{next(_alias_seq)}"
    if not _open_alias(path, alias):
        return False
    if volume is not None:
        # Ovoz balandligi faqat ijro qurilmasida qo'llanadi; xato bo'lsa
        # ovoz baribir yangraydi (VoiceLab API'da volume parametri yo'q).
        _set_volume(alias, volume)
    err, _msg = _mci(f"play {alias}")
    if err:
        _mci(f"close {alias}")
        return False
    try:
        if block:
            deadline = time.time() + max_wait
            while time.time() < deadline:
                if _mode(alias) != "playing":
                    break
                time.sleep(0.25)
    finally:
        _mci(f"close {alias}")
    return True


def play(path: str, block: bool = True, max_wait: float = 600.0,
         volume: int | None = None) -> bool:
    """Faylni ijro etadi. True - ijro boshlandi (va block=True'da tugadi).

    `volume` (0-100) faqat Windows MCI yo'lida qo'llanadi; playsound/startfile
    zaxirasida e'tiborsiz qoladi. Chaqiruvchi odatda alohida thread'da bo'ladi
    (UI qotib qolmasin).
    """
    p = Path(path)
    if not p.is_file():
        return False
    resolved = str(p.resolve())

    try:
        if _play_mci(resolved, block, max_wait, volume=volume):
            return True
    except Exception:  # noqa: BLE001
        pass

    # Zaxira 1: playsound (bloklovchi)
    try:
        from playsound import playsound

        playsound(resolved)
        return True
    except Exception:  # noqa: BLE001
        pass

    # Zaxira 2: standart Windows pleyeri (bloklovchi emas)
    try:
        os.startfile(resolved)  # noqa: S606
        return True
    except Exception:  # noqa: BLE001
        return False
