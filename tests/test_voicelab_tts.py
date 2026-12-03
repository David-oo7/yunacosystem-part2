"""VoiceLab TTS klienti uchun OFFLINE testlar.

Barcha HTTP chaqiruvlari mock qilinadi - testlar internet va API kalitisiz
o'tadi. Rasmiy hujjat: https://docs.voicelab.uz/api/tts
"""
import io
import json
import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import tts_ops, voicelab_tts  # noqa: E402


def _wav_bytes(seconds: float = 0.1, rate: int = 24000) -> bytes:
    """Kichik, lekin haqiqiy WAV (24 kHz, mono, 16-bit) yasaydi."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x00\x00" * int(rate * seconds))
    return buf.getvalue()


def _frames(path: str) -> int:
    with wave.open(path, "rb") as wav:
        return wav.getnframes()


class TestClampSpeed(unittest.TestCase):
    def test_range_and_invalid_values(self):
        self.assertEqual(voicelab_tts.clamp_speed(0.1), 0.5)
        self.assertEqual(voicelab_tts.clamp_speed(3), 2.0)
        self.assertEqual(voicelab_tts.clamp_speed("1.25"), 1.25)
        self.assertEqual(voicelab_tts.clamp_speed(None), 1.0)
        self.assertEqual(voicelab_tts.clamp_speed("abc"), 1.0)


class TestSplitText(unittest.TestCase):
    def test_short_text_is_single_chunk(self):
        self.assertEqual(voicelab_tts.split_text("Salom, Yuna."), ["Salom, Yuna."])

    def test_empty_returns_empty_list(self):
        self.assertEqual(voicelab_tts.split_text("   "), [])

    def test_long_text_respects_limit(self):
        text = " ".join(["Bu gap juda uzun va takrorlanadi."] * 500)
        chunks = voicelab_tts.split_text(text, limit=1000)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(len(chunk), 1000, chunk)
        # Hech qanday so'z yo'qolmaydi.
        self.assertEqual(len(" ".join(chunks).split()), len(text.split()))

    def test_single_huge_sentence_is_split_on_words(self):
        text = "a" * 300 + " " + "b" * 300
        chunks = voicelab_tts.split_text(text, limit=200)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= 200 for c in chunks))


class TestMergeWav(unittest.TestCase):
    def test_merged_length_is_sum(self):
        a = _wav_bytes(0.1)
        b = _wav_bytes(0.2)
        merged = voicelab_tts._merge_wav([a, b])
        with wave.open(io.BytesIO(a), "rb") as wa, \
             wave.open(io.BytesIO(b), "rb") as wb, \
             wave.open(io.BytesIO(merged), "rb") as wm:
            self.assertEqual(wm.getnframes(), wa.getnframes() + wb.getnframes())
            self.assertEqual(wm.getframerate(), 24000)
            self.assertEqual(wm.getnchannels(), 1)

    def test_single_part_returned_as_is(self):
        a = _wav_bytes()
        self.assertIs(voicelab_tts._merge_wav([a]), a)

    def test_empty_raises(self):
        with self.assertRaises(voicelab_tts.VoiceLabError):
            voicelab_tts._merge_wav([])


class TestSynthesizeBytes(unittest.TestCase):
    def test_200_returns_audio_and_sends_documented_payload(self):
        audio = _wav_bytes()
        seen = {}

        def fake_request(method, url, **kwargs):
            seen.update(method=method, url=url, **kwargs)
            return 200, {}, audio

        with patch.object(voicelab_tts, "_request_with_retry", side_effect=fake_request):
            got = voicelab_tts.synthesize_bytes(
                "Salom", api_key="k", voice_id="voice_x", speed=1.25)

        self.assertEqual(got, audio)
        self.assertEqual(seen["method"], "POST")
        self.assertEqual(seen["url"], "https://api.voicelab.uz/v1/tts")
        payload = seen["payload"]
        self.assertEqual(payload["text"], "Salom")
        self.assertEqual(payload["voice_id"], "voice_x")
        self.assertEqual(payload["language"], "uz")
        self.assertEqual(payload["speed"], 1.25)
        # Hujjatda yo'q parametrlar yuborilmaydi.
        self.assertEqual(set(payload), {"text", "language", "voice_id", "speed"})
        self.assertTrue(8 <= len(seen["idempotency_key"]) <= 128)

    def test_202_polls_and_downloads_signed_url_without_auth(self):
        audio = _wav_bytes()

        def fake_request(method, url, **kwargs):
            if url.endswith("/v1/tts"):
                return 202, {}, json.dumps(
                    {"status_url": "https://api.voicelab.uz/v1/tts/status/abc"}
                ).encode()
            if url.endswith("/status/abc"):
                return 200, {}, json.dumps(
                    {"status": "completed",
                     "audio_url": "https://cdn.example/audio.wav?sig=1"}
                ).encode()
            if url.startswith("https://cdn.example/"):
                # Imzolangan URL: Authorization yuborilmaydi.
                self.assertNotIn("api_key", kwargs)
                return 200, {}, audio
            raise AssertionError(f"kutilmagan URL: {url}")

        with patch.object(voicelab_tts, "_request_with_retry", side_effect=fake_request), \
             patch.object(voicelab_tts.time, "sleep"):
            got = voicelab_tts.synthesize_bytes(
                "Salom", api_key="k", voice_id="voice_x")

        self.assertEqual(got, audio)

    def test_402_reports_insufficient_credits(self):
        body = json.dumps(
            {"error": {"code": "insufficient_credits", "message": "Kredit tugadi"}}
        ).encode()
        with patch.object(voicelab_tts, "_request_with_retry",
                          return_value=(402, {}, body)):
            with self.assertRaises(voicelab_tts.VoiceLabError) as ctx:
                voicelab_tts.synthesize_bytes(
                    "Salom", api_key="k", voice_id="voice_x")
        self.assertIn("insufficient_credits", str(ctx.exception))

    def test_empty_text_rejected_before_network(self):
        with patch.object(voicelab_tts, "_request_with_retry") as req:
            with self.assertRaises(voicelab_tts.VoiceLabError):
                voicelab_tts.synthesize_bytes("  ", api_key="k", voice_id="v")
        req.assert_not_called()


class TestSynthesizeToFile(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        for f in Path(self.dir).glob("*"):
            f.unlink(missing_ok=True)
        os.rmdir(self.dir)

    def test_chunks_are_merged_into_one_wav(self):
        calls = []

        def fake_synth(chunk, **kwargs):
            calls.append(chunk)
            return _wav_bytes(0.05)

        text = " ".join(["Gap shu yerda tugaydi."] * 600)
        out = os.path.join(self.dir, "out.wav")
        with patch.object(voicelab_tts, "synthesize_bytes", side_effect=fake_synth):
            got = voicelab_tts.synthesize_to_file(
                text, out, api_key="k", voice_id="voice_x", speed=1.0)

        self.assertEqual(got, out)
        self.assertGreater(len(calls), 1)
        self.assertTrue(all(len(c) <= voicelab_tts.MAX_CHARS for c in calls))
        self.assertGreater(_frames(out), 0)

    def test_missing_key_raises_clear_error(self):
        out = os.path.join(self.dir, "out.wav")
        with patch.object(voicelab_tts, "synthesize_bytes") as synth:
            with self.assertRaises(voicelab_tts.VoiceLabError) as ctx:
                voicelab_tts.synthesize_to_file(
                    "Salom", out, api_key="", voice_id="voice_x")
        self.assertIn("VOICELAB_API_KEY", str(ctx.exception))
        synth.assert_not_called()


class TestTtsOpsIntegration(unittest.TestCase):
    """tts_ops: VoiceLab -> edge-tts zaxira zanjiri."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.mp3 = os.path.join(self.dir, "out.mp3")

    def tearDown(self):
        for f in Path(self.dir).glob("*"):
            f.unlink(missing_ok=True)
        os.rmdir(self.dir)

    def test_voicelab_primary_returns_wav(self):
        def fake_vl(text, output_path):
            target = str(Path(output_path).with_suffix(".wav"))
            Path(target).write_bytes(_wav_bytes())
            return target

        with patch.object(tts_ops, "_voicelab_enabled", return_value=True), \
             patch.object(tts_ops, "_run_voicelab", side_effect=fake_vl), \
             patch.object(tts_ops, "_run_edge_tts") as edge:
            got = tts_ops.synthesize_to_file("Salom", self.mp3)

        self.assertTrue(got.endswith(".wav"), got)
        self.assertTrue(Path(got).is_file())
        self.assertFalse(Path(self.mp3).exists())
        edge.assert_not_called()

    def test_voicelab_failure_falls_back_to_edge(self):
        def fake_edge(text, output_path):
            Path(output_path).write_bytes(b"x" * 2048)

        with patch.object(tts_ops, "_voicelab_enabled", return_value=True), \
             patch.object(tts_ops, "_run_voicelab",
                          side_effect=RuntimeError("402 insufficient_credits")), \
             patch.object(tts_ops, "_run_edge_tts", side_effect=fake_edge) as edge:
            got = tts_ops.synthesize_to_file("Salom", self.mp3)

        self.assertEqual(got, self.mp3)
        self.assertTrue(Path(self.mp3).is_file())
        edge.assert_called_once()

    def test_voicelab_enabled_respects_provider_and_key(self):
        fake = type("C", (), {"tts_provider": "auto"})()
        with patch.object(tts_ops, "config", fake), \
             patch.object(tts_ops.voicelab_tts, "is_configured", return_value=True):
            self.assertTrue(tts_ops._voicelab_enabled())

        fake_edge = type("C", (), {"tts_provider": "edge"})()
        with patch.object(tts_ops, "config", fake_edge), \
             patch.object(tts_ops.voicelab_tts, "is_configured", return_value=True):
            self.assertFalse(tts_ops._voicelab_enabled())

        fake_auto = type("C", (), {"tts_provider": "auto"})()
        with patch.object(tts_ops, "config", fake_auto), \
             patch.object(tts_ops.voicelab_tts, "is_configured", return_value=False):
            self.assertFalse(tts_ops._voicelab_enabled())


if __name__ == "__main__":
    unittest.main(verbosity=2)
