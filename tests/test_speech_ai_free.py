"""Speech AI-free tekshiruvlari."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import tts_ops
from speech import audio_cache, audio_library, tts_manager, voice_profiles
from speech.platform import windows_tts


class SpeechAIFreeTests(unittest.TestCase):
    def test_no_edge_tts_import(self):
        import speech.tts_manager as m
        src = Path(m.__file__).read_text(encoding="utf-8")
        self.assertNotIn("edge_tts", src)
        self.assertNotIn("edge-tts", src)

    def test_voice_status_ai_free(self):
        out = tts_ops.voice_status()
        self.assertIn("provider=windows-sapi", out)
        self.assertNotIn("edge_tts=", out)

    def test_uzbek_without_voice_raises(self):
        with patch.object(audio_library, "find", return_value=None), patch.object(
            windows_tts, "select_voice", return_value=None
        ):
            with self.assertRaises(tts_manager.VoiceUnavailableError):
                tts_ops.synthesize_to_file("Salom, men Yuna")

    def test_cache_works(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            os.environ["SPEECH_CACHE_DIR"] = tmp.name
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
                out2 = tts_ops.synthesize_to_file("Hello world")
                self.assertEqual(Path(out2).read_bytes(), Path(out).read_bytes())
                self.assertEqual(synth.call_count, 1)
        finally:
            os.environ.pop("SPEECH_CACHE_DIR", None)
            tmp.cleanup()

    def test_library_clip_used(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            os.environ["SPEECH_CACHE_DIR"] = tmp.name
            clip = Path(tmp.name) / "salom.wav"
            clip.write_bytes(b"RIFF" + b"\0" * 300)
            with patch.object(audio_library, "find", return_value=clip):
                out = tts_ops.synthesize_to_file("Salom, men Yuna.")
            self.assertEqual(Path(out).read_bytes(), clip.read_bytes())
        finally:
            os.environ.pop("SPEECH_CACHE_DIR", None)
            tmp.cleanup()

    def test_voice_profiles_exist(self):
        profiles = voice_profiles.list_profiles()
        self.assertEqual({p["lang"] for p in profiles}, {"uz", "ru", "en"})


if __name__ == "__main__":
    unittest.main()
