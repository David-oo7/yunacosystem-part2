"""AI-free ovozli javob testlari: Windows SAPI, kesh, kutubxona, audio pleyer."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import audio_player, tts_ops
from speech import audio_cache, audio_library, tts_manager, voice_profiles
from speech.platform import windows_tts


class TestCleanForSpeech(unittest.TestCase):
    def test_markdown_and_code_removed(self):
        out = tts_ops._clean_for_speech("**Salom** `Doston`\n# Sarlavha")
        self.assertNotIn("*", out)
        self.assertNotIn("`", out)
        self.assertNotIn("#", out)
        self.assertIn("Salom", out)

    def test_code_block_removed(self):
        out = tts_ops._clean_for_speech("Old\n```python\nprint(1)\n```\nKeyin")
        self.assertNotIn("print(1)", out)
        self.assertIn("Old", out)
        self.assertIn("Keyin", out)

    def test_url_becomes_havola(self):
        self.assertIn("havola", tts_ops._clean_for_speech("qara: https://a.uz/x"))

    def test_empty_returns_empty(self):
        self.assertEqual(tts_ops._clean_for_speech("   "), "")


class TestSapiTTS(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(
            os.environ,
            {"SPEECH_CACHE_DIR": self.tmp.name, "INTELLIGENCE_CONTEXT_PATH": ":memory:"},
        )
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_synthesize_uses_sapi_and_cache(self):
        voice = {"name": "TestVoice", "culture": "en-US", "gender": "Female"}

        def fake_synth(text, out, voice="", speed=1.0, volume=100):
            Path(out).write_bytes(b"RIFF" + b"\0" * 200)
            return out

        with patch.object(audio_library, "find", return_value=None), patch.object(
            windows_tts, "select_voice", return_value=voice
        ), patch.object(windows_tts, "synthesize", side_effect=fake_synth) as synth:
            out = tts_ops.synthesize_to_file("Hello world")
            self.assertTrue(Path(out).is_file())
            self.assertEqual(synth.call_count, 1)
            # Ikkinchi chaqiruv keshdan keladi - SAPI qayta ishlamaydi.
            out2 = tts_ops.synthesize_to_file("Hello world")
            self.assertEqual(Path(out2).read_bytes(), Path(out).read_bytes())
            self.assertEqual(synth.call_count, 1)

    def test_uzbek_without_voice_raises(self):
        with patch.object(audio_library, "find", return_value=None), patch.object(
            windows_tts, "select_voice", return_value=None
        ):
            with self.assertRaises(tts_manager.VoiceUnavailableError):
                tts_ops.synthesize_to_file("Salom, men Yuna")

    def test_library_clip_is_used(self):
        clip = Path(self.tmp.name) / "salom.wav"
        clip.write_bytes(b"RIFF" + b"\0" * 300)
        with patch.object(audio_library, "find", return_value=clip):
            out = tts_ops.synthesize_to_file("Salom, men Yuna.")
        self.assertEqual(Path(out).read_bytes(), clip.read_bytes())

    def test_voice_status_is_ai_free(self):
        out = tts_ops.voice_status()
        self.assertIn("provider=windows-sapi", out)
        self.assertIn("library=", out)
        self.assertNotIn("edge_tts=", out)

    def test_cache_clear(self):
        path = Path(self.tmp.name) / "x.wav"
        path.write_bytes(b"RIFF" + b"\0" * 300)
        self.assertEqual(len(list(Path(self.tmp.name).glob("*.wav"))), 1)
        audio_cache.clear()
        self.assertEqual(len(list(Path(self.tmp.name).glob("*.wav"))), 0)

    def test_voice_profiles_do_not_raise(self):
        profiles = voice_profiles.list_profiles()
        self.assertEqual({p["lang"] for p in profiles}, {"uz", "ru", "en"})
        self.assertNotIn("providers", str(profiles))


class TestAudioPlayer(unittest.TestCase):
    def test_missing_file_returns_false(self):
        self.assertFalse(audio_player.play("C:/definitely/not/here.wav"))

    def test_mci_first(self):
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"RIFF" + b"\0" * 300)
            path = f.name
        try:
            with patch.object(audio_player, "_play_mci", return_value=True) as mci:
                self.assertTrue(audio_player.play(path, block=False))
            mci.assert_called_once()
        finally:
            os.unlink(path)

    def test_falls_back_to_playsound(self):
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"RIFF" + b"\0" * 300)
            path = f.name
        try:
            with patch.object(audio_player, "_play_mci", return_value=False), patch(
                "playsound.playsound"
            ) as ps:
                self.assertTrue(audio_player.play(path))
            ps.assert_called_once()
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
