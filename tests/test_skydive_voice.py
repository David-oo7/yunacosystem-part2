"""yuna_skydive voice (ovozli buyruq) testlari - audio va model mock."""
from __future__ import annotations

import io
import time
import wave
from types import SimpleNamespace

import pytest

from yuna_skydive import voice as voice_mod
from yuna_skydive.config import SkydiveConfig
from yuna_skydive.voice import VoiceController, VoiceError, pcm_to_wav_bytes, transcribe_audio


def test_pcm_to_wav_bytes():
    pcm = b"\x01\x02" * 800
    data = pcm_to_wav_bytes(pcm, rate=16000, channels=1)
    assert data[:4] == b"RIFF"
    with wave.open(io.BytesIO(data), "rb") as wav:
        assert wav.getframerate() == 16000
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.readframes(wav.getnframes()) == pcm


def test_transcribe_audio_with_fake_client():
    calls = []

    class FakeModels:
        def generate_content(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(text="  notepad och  ")

    client = SimpleNamespace(models=FakeModels())
    text = transcribe_audio(b"RIFFxxxx", api_key="k", model="gemini-test", client=client)
    assert text == "notepad och"
    assert calls[0]["model"] == "gemini-test"
    assert len(calls[0]["contents"]) == 2


def test_transcribe_audio_empty_and_errors():
    with pytest.raises(VoiceError):
        transcribe_audio(b"", api_key="k", client=SimpleNamespace())

    class EmptyModels:
        def generate_content(self, **kwargs):
            return SimpleNamespace(text="   ")

    with pytest.raises(VoiceError):
        transcribe_audio(
            b"data", api_key="k", client=SimpleNamespace(models=EmptyModels())
        )

    class BadModels:
        def generate_content(self, **kwargs):
            raise RuntimeError("tarmoq")

    with pytest.raises(VoiceError):
        transcribe_audio(b"data", api_key="k", client=SimpleNamespace(models=BadModels()))


def test_voice_controller_passes_text_to_agent():
    received = []
    cfg = SkydiveConfig(gemini_api_key="k", voice_enabled=True)
    vc = VoiceController(
        cfg,
        on_text=received.append,
        recorder=lambda: b"RIFFxxxx",
        transcriber=lambda audio: "brauzerni och",
    )
    assert vc.start(listen=False) is True
    vc._finish_recording(b"RIFFxxxx")
    assert received == ["brauzerni och"]
    vc.stop()


def test_voice_controller_disabled_by_default():
    cfg = SkydiveConfig(gemini_api_key="k")
    vc = VoiceController(cfg, on_text=lambda t: None)
    assert vc.start(listen=False) is False


def test_voice_controller_recorder_error_is_safe(caplog):
    received = []
    cfg = SkydiveConfig(gemini_api_key="k", voice_enabled=True)
    vc = VoiceController(
        cfg,
        on_text=received.append,
        recorder=lambda: (_ for _ in ()).throw(VoiceError("mikrofon yo'q")),
        transcriber=lambda audio: "salom",
    )
    vc._finish_recording(b"")
    assert received == []
    vc.handle_transcript("   ")
    assert received == []


def test_voice_controller_push_to_talk_flow():
    received = []
    cfg = SkydiveConfig(gemini_api_key="k", voice_enabled=True)
    vc = VoiceController(
        cfg,
        on_text=received.append,
        recorder=lambda: b"RIFFxxxx",
        transcriber=lambda audio: "notepad och",
    )
    ctrl = SimpleNamespace(char=None, name="ctrl")
    alt = SimpleNamespace(char=None, name="alt")
    v = SimpleNamespace(char="v", name=None)
    vc._on_press(ctrl)
    vc._on_press(alt)
    vc._on_press(v)
    deadline = time.time() + 2.0
    while not received and time.time() < deadline:
        time.sleep(0.01)
    assert received == ["notepad och"]
    vc._on_release(v)
    assert vc._recording is False
