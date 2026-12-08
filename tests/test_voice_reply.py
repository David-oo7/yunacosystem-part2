"""Ovozli javob (tools/tts_ops.py + tools/audio_player.py) uchun offline testlar.

Tarmoq/Powershell chaqiruvlari mock qilinadi - testlar internet bo'lmasa ham
o'tadi.
"""
import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import audio_player, tts_ops  # noqa: E402


def _write(path: str, size: int = 2048):
    Path(path).write_bytes(b"x" * size)


class TestCleanForSpeech(unittest.TestCase):
    def test_markdown_and_code_removed(self):
        out = tts_ops._clean_for_speech("**Salom** `Doston`\n# Sarlavha")
        self.assertEqual(out, "Salom Doston Sarlavha")

    def test_code_block_removed(self):
        out = tts_ops._clean_for_speech("Old\n```python\nprint(1)\n```\nKeyin")
        self.assertNotIn("print", out)
        self.assertIn("Old", out)
        self.assertIn("Keyin", out)

    def test_url_becomes_havola(self):
        self.assertIn("havola", tts_ops._clean_for_speech("qara: https://a.uz/x"))

    def test_empty_returns_empty(self):
        self.assertEqual(tts_ops._clean_for_speech("   "), "")


class TestSynthesizeToFileSync(unittest.TestCase):
    """edge-tts ishlagan asosiy yo'l."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.mp3 = os.path.join(self.dir, "out.mp3")

    def tearDown(self):
        for f in Path(self.dir).glob("*"):
            f.unlink(missing_ok=True)
        os.rmdir(self.dir)

    def test_edge_tts_path_returned(self):
        def fake_run_edge(text, output_path):
            _write(output_path)

        with patch.object(tts_ops, "_run_edge_tts", side_effect=fake_run_edge) as edge:
            got = tts_ops.synthesize_to_file("Salom", self.mp3)
        self.assertEqual(got, self.mp3)
        edge.assert_called_once()

    def test_empty_text_gets_placeholder(self):
        seen = {}

        def fake_run_edge(text, output_path):
            seen["text"] = text
            _write(output_path)

        with patch.object(tts_ops, "_run_edge_tts", side_effect=fake_run_edge):
            tts_ops.synthesize_to_file("   ", self.mp3)
        self.assertEqual(seen["text"], "Javob bo'sh.")

    def test_markdown_cleaned_before_tts(self):
        seen = {}

        def fake_run_edge(text, output_path):
            seen["text"] = text
            _write(output_path)

        with patch.object(tts_ops, "_run_edge_tts", side_effect=fake_run_edge):
            tts_ops.synthesize_to_file("**Tayyor** bo'ldi", self.mp3)
        self.assertEqual(seen["text"], "Tayyor bo'ldi")


class TestEdgeRetryLogic(unittest.TestCase):
    """_run_edge_tts: urinishlar, prosodiya fallback va fayl tekshiruvi."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.mp3 = os.path.join(self.dir, "o.mp3")

    def tearDown(self):
        for f in Path(self.dir).glob("*"):
            f.unlink(missing_ok=True)
        os.rmdir(self.dir)

    def _run(self, side_effect):
        with patch.object(tts_ops, "_communicate_save", side_effect=side_effect):
            tts_ops._run_edge_tts("Salom", self.mp3)

    def test_success_first_try(self):
        calls = []

        async def ok(text, output_path, voice, prosody):
            calls.append(prosody)
            _write(output_path)

        self._run(ok)
        self.assertEqual(calls, [True])   # tabiiy prosodiya bilan bo'ldi

    def test_prosody_failure_retries_plain(self):
        calls = []

        async def only_plain(text, output_path, voice, prosody):
            calls.append(prosody)
            if not prosody:
                _write(output_path)
                return
            raise RuntimeError("prosody xato")

        self._run(only_plain)
        self.assertIn(False, calls)

    def test_transient_failure_recovers_on_second_attempt(self):
        state = {"n": 0}

        async def flaky(text, output_path, voice, prosody):
            state["n"] += 1
            if state["n"] == 1:
                raise RuntimeError("403")
            _write(output_path)

        self._run(flaky)   # ikkinchi urinishda muvaffaqiyat
        self.assertTrue(Path(self.mp3).is_file())

    def test_tiny_file_is_error(self):
        async def tiny(text, output_path, voice, prosody):
            _write(output_path, size=10)

        with self.assertRaises(RuntimeError):
            self._run(tiny)

    def test_all_attempts_fail_raises(self):
        async def always_fail(text, output_path, voice, prosody):
            raise RuntimeError("403 Invalid response status")

        with self.assertRaises(RuntimeError) as ctx:
            self._run(always_fail)
        self.assertIn("403", str(ctx.exception))

    def test_timeout_is_applied(self):
        """wait_for ishlatilganini tekshiramiz (uloq tursa osilib qolmasin)."""
        seen = {}

        async def spy(coro, timeout=None):
            seen["timeout"] = timeout
            coro.close()
            raise RuntimeError("bekor qilindi")

        with patch.object(tts_ops.asyncio, "wait_for", side_effect=spy):
            with self.assertRaises(RuntimeError):
                tts_ops._run_edge_tts("Salom", self.mp3)
        self.assertEqual(seen["timeout"], tts_ops._TIMEOUT_SECONDS)


class TestAudioPlayer(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.wav = os.path.join(self.dir, "a.wav")
        _write(self.wav)

    def tearDown(self):
        for f in Path(self.dir).glob("*"):
            f.unlink(missing_ok=True)
        os.rmdir(self.dir)

    def test_missing_file_returns_false(self):
        self.assertFalse(audio_player.play(os.path.join(self.dir, "yoq.wav")))

    def test_mci_first(self):
        with patch.object(audio_player, "_play_mci", return_value=True) as mci, \
             patch("playsound.playsound") as ps:
            self.assertTrue(audio_player.play(self.wav))
        mci.assert_called_once()
        ps.assert_not_called()

    def test_falls_back_to_playsound(self):
        with patch.object(audio_player, "_play_mci", return_value=False), \
             patch("playsound.playsound") as ps:
            self.assertTrue(audio_player.play(self.wav))
        ps.assert_called_once()

    def test_falls_back_to_startfile(self):
        with patch.object(audio_player, "_play_mci", side_effect=RuntimeError("MCI yo'q")), \
             patch("playsound.playsound", side_effect=Exception("playsound xato")), \
             patch.object(audio_player.os, "startfile") as shell:
            self.assertTrue(audio_player.play(self.wav))
        shell.assert_called_once()

    def test_everything_fails_returns_false(self):
        with patch.object(audio_player, "_play_mci", return_value=False), \
             patch("playsound.playsound", side_effect=Exception("xato")), \
             patch.object(audio_player.os, "startfile", side_effect=OSError("pleyer yo'q")):
            self.assertFalse(audio_player.play(self.wav))

    def test_each_call_gets_its_own_alias(self):
        """Har chaqiruv o'z alias'ini oladi - musiqa alias'i bilan urishmaydi."""
        seen = []

        def fake_open(path, alias):
            seen.append(alias)
            return False   # ochib bo'lmadi -> _play_mci False qaytadi

        with patch.object(audio_player, "_open_alias", side_effect=fake_open):
            first = audio_player._play_mci(self.wav, True, 5.0)
            second = audio_player._play_mci(self.wav, True, 5.0)

        self.assertFalse(first)
        self.assertFalse(second)
        self.assertEqual(len(seen), 2)
        self.assertNotEqual(seen[0], seen[1])
        for alias in seen:
            self.assertTrue(alias.startswith("aeliraVoice"), alias)
            self.assertNotEqual(alias, "aeliraMusic")

    def test_mci_play_closes_alias(self):
        cmds = []

        def fake_mci(command, timeout=10.0):
            cmds.append(command)
            if command.startswith("open"):
                return 0, ""
            if command.startswith("status"):
                return 0, "stopped"
            return 0, ""

        with patch.object(audio_player, "_mci", side_effect=fake_mci):
            ok = audio_player._play_mci(self.wav, True, 5.0)
        self.assertTrue(ok)
        self.assertTrue(any(c.startswith("close aeliraVoice") for c in cmds), cmds)
        self.assertTrue(any(c.startswith("open ") for c in cmds))


class TestVoiceStatus(unittest.TestCase):
    def test_status_contains_voice_and_backend(self):
        # config.tts_voice - property, uni bevosita patch qilib bo'lmaydi:
        # butun config obyektini almashtiramiz.
        fake = SimpleNamespace(
            tts_voice="uz-UZ-MadinaNeural",
            tts_provider="edge",
            tts_speed=1.0,
            tts_volume=100,
        )
        with patch.object(tts_ops, "config", fake):
            out = tts_ops.voice_status()
        self.assertIn("uz-UZ-MadinaNeural", out)
        self.assertIn("edge_tts=", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
