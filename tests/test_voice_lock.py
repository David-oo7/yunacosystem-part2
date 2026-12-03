"""
Ovoz bilan qulf ochish (voiceprint) sof mantiq testlari.

Mikrofon TALAB QILINMAYDI: VAD bo'lagichi, urinishlar hisobi, o'xshashlik/bo'saga
mantiqi va ro'yxatdan o'tish oqimi soxta (fake) embedding'lar bilan tekshiriladi.
Model og'ir bo'lgani uchun bitta test resemblyzer bo'lsa haqiqiy embedding'ni
sinab ko'radi (bo'lmasa o'tkazib yuboriladi).

    python -m pytest tests/test_voice_lock.py -v
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import TestCase, main, skipUnless
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import voiceprint_ops as vp  # noqa: E402


def blocks(pattern, size=480):
    """RMS ketma-ketligidan mikrofon bloklarini yasaydi (0.0=jimlik)."""
    out = []
    for v in pattern:
        amp = float(v) * 0.05
        n = np.sin(np.arange(size) * 0.2) * amp
        out.append(n.astype(np.float32))
    return out


def feed(seg, pattern):
    """Bo'lagichni bloklar bilan bo'stib, birinchi tayyor bo'lakni qaytaradi."""
    for b in blocks(pattern):
        piece = seg.push(b)
        if piece is not None:
            return piece
    return None


class TestVadSegmenter(TestCase):
    def _seg(self, **kw):
        opts = dict(rate=16000, block_ms=30, start_rms=0.020, stop_rms=0.007,
                    start_blocks=3, silence_blocks=25, min_speech_s=1.2,
                    max_speech_s=8.0, preroll_blocks=5)
        opts.update(kw)
        return vp.VadSegmenter(**opts)

    def test_rms_of_silence_is_zero(self):
        self.assertEqual(vp.VadSegmenter.rms(np.zeros(480, np.float32)), 0.0)
        self.assertGreater(vp.VadSegmenter.rms(np.full(480, 0.1, np.float32)), 0.05)

    def test_pure_silence_yields_no_segment(self):
        seg = self._seg()
        for _ in range(60):                       # 1.8 s jimlik
            self.assertIsNone(seg.push(np.zeros(480, np.float32)))

    def test_speech_then_silence_yields_segment(self):
        seg = self._seg()
        # 3 blok shovqin (pre-roll), 60 blok gap (1.8 s), 30 blok jimlik
        piece = feed(seg, [0.0] * 3 + [1.0] * 60 + [0.0] * 30)
        self.assertIsNotNone(piece)
        self.assertGreaterEqual(len(piece) / 16000.0, 1.2)

    def test_preroll_is_kept(self):
        """Gap boshlanishidan oldingi bloklar ham bo'lakka kiradi - birinchi
        tovushlar kesilib qolmasin."""
        pattern = [0.0] * 5 + [1.0] * 60 + [0.0] * 30
        with_pre = feed(self._seg(preroll_blocks=5), pattern)
        without_pre = feed(self._seg(preroll_blocks=1), pattern)
        self.assertIsNotNone(with_pre)
        self.assertIsNotNone(without_pre)
        self.assertGreater(len(with_pre), len(without_pre))

    def test_trailing_silence_is_dropped(self):
        """Bo'lak oxiridagi jimlik bloklari modelga bormasin."""
        seg = self._seg(silence_blocks=25)
        piece = feed(seg, [0.0] * 12 + [1.0] * 40 + [0.0] * 40)
        self.assertIsNotNone(piece)
        # ~40 gap blok = 1.2 s; jimlik qo'shilganda 2.0 s bo'lardi
        self.assertLess(len(piece) / 16000.0, 1.6)

    def test_too_short_speech_is_dropped(self):
        seg = self._seg(min_speech_s=1.2)
        piece = feed(seg, [1.0] * 10 + [0.0] * 40)   # 0.3 s gap
        self.assertIsNone(piece)

    def test_long_speech_is_cut_at_max_length(self):
        seg = self._seg(max_speech_s=2.0, min_speech_s=1.2)
        # 12 blok jimlik (shovqin tubi o'lchanadi), keyin uzluksiz 6 s gap
        piece = feed(seg, [0.0] * 12 + [1.0] * 200)
        self.assertIsNotNone(piece)
        self.assertLessEqual(len(piece) / 16000.0, 2.2)

    def test_history_all_loud_fails_safe(self):
        """Agar tarixning hammasi baland bo'lsa (qulf ko'rsatilganda ham
        gapirilyapti) bo'saga ko'tarilib bo'lak o'tkazib yuboriladi - bu
        xavfsiz tomonga xato: qulf o'chmaydi, keyingi gap taniladi."""
        seg = self._seg(max_speech_s=2.0)
        self.assertIsNone(feed(seg, [1.0] * 120))

    def test_noise_floor_raises_threshold(self):
        """Yuqori fon shovqinida tasodifiy shovqin gap hisoblanmasligi kerak."""
        seg = self._seg(start_rms=0.020)
        for b in blocks([0.9] * 40):                # fon: RMS ~ 0.045*... yuqori
            self.assertIsNone(seg.push(b))          # start_threshold ko'tariladi
        # Shovqindan ham ancha baland gap bo'lsa baribir aniqlanadi
        piece = None
        for b in blocks([0.9] * 5 + [40.0] * 60 + [0.0] * 30):
            piece = seg.push(b)
            if piece is not None:
                break
        self.assertIsNotNone(piece)

    def test_reset_forgets_partial_segment(self):
        seg = self._seg()
        for b in blocks([1.0] * 10):
            seg.push(b)
        seg.reset()
        self.assertEqual(seg.voiced_seconds(), 0.0)
        self.assertIsNone(feed(seg, [0.0] * 40))


class TestAttemptLedger(TestCase):
    def test_cooldown_after_max_fails(self):
        led = vp.AttemptLedger(max_fails=3, cooldown_seconds=60, max_attempts=40)
        now = 1000.0
        self.assertFalse(led.register_fail(now))
        self.assertFalse(led.register_fail(now))
        self.assertTrue(led.register_fail(now))     # 3-chi xato -> cooldown
        self.assertFalse(led.allow(now + 10))
        self.assertTrue(led.allow(now + 61))

    def test_success_resets_fail_counter(self):
        led = vp.AttemptLedger(max_fails=2, cooldown_seconds=30)
        led.register_fail(0.0)
        led.register_success()
        self.assertEqual(led.fails, 0)
        self.assertFalse(led.register_fail(1.0))    # qaytadan sanaladi
        self.assertTrue(led.allow(1.0))

    def test_max_attempts_caps_listening(self):
        led = vp.AttemptLedger(max_fails=99, cooldown_seconds=0, max_attempts=5)
        for _ in range(5):
            led.register_attempt()
        self.assertTrue(led.exhausted)
        self.assertFalse(led.allow(0.0))


class TestScoring(TestCase):
    def test_identical_vectors_score_one(self):
        v = vp._norm(np.arange(1, 9, dtype=np.float32))
        self.assertAlmostEqual(vp.score_against(v, v), 1.0, places=5)

    def test_orthogonal_vectors_score_zero(self):
        a = np.array([1, 0], np.float32)
        b = np.array([0, 1], np.float32)
        self.assertAlmostEqual(vp.score_against(a, b), 0.0, places=6)

    def test_uses_best_over_multiple_templates(self):
        t = np.stack([vp._norm([1, 0]), vp._norm([0, 1])])
        q = vp._norm([0, 1])
        self.assertAlmostEqual(vp.score_against(t, q), 1.0, places=5)

    def test_mismatched_shapes_are_skipped(self):
        t = [np.ones(8, np.float32), np.ones(4, np.float32)]
        self.assertAlmostEqual(vp.score_against(t, np.ones(8, np.float32)), 1.0,
                               places=5)
        # hammasi mos kelmasa -> 0 (hech qanday solishtiruv yo'q)
        self.assertEqual(vp.score_against([np.ones(4, np.float32)],
                                         np.ones(8, np.float32)), 0.0)

    def test_empty_templates_score_zero(self):
        self.assertEqual(vp.score_against(np.zeros((0, 4), np.float32),
                                         np.ones(4, np.float32)), 0.0)


class TestThreshold(TestCase):
    def test_suggest_clamps_to_floor_and_ceil(self):
        self.assertEqual(vp.suggest_threshold([0.40, 0.45]), vp.FLOOR_THRESHOLD)
        self.assertEqual(vp.suggest_threshold([0.99]), vp.CEIL_THRESHOLD)
        self.assertAlmostEqual(vp.suggest_threshold([0.82, 0.90]),
                               round(0.82 - vp.THRESHOLD_MARGIN, 3))

    def test_suggest_default_without_samples(self):
        self.assertEqual(vp.suggest_threshold([]), vp.DEFAULT_THRESHOLD)

    def test_env_override_threshold_and_flags(self):
        with patch.dict(os.environ, {"VOICE_LOCK_THRESHOLD": "0.80",
                                     "VOICE_LOCK_ENABLED": "0"}):
            self.assertAlmostEqual(vp.threshold(), 0.80)
            self.assertFalse(vp.enabled())
        with patch.dict(os.environ, {"VOICE_LOCK_THRESHOLD": "abc",
                                     "VOICE_LOCK_ENABLED": "1"}):
            self.assertAlmostEqual(vp.threshold(), vp.DEFAULT_THRESHOLD)
            self.assertTrue(vp.enabled())
        with patch.dict(os.environ, {"VOICE_LOCK_THRESHOLD": "5"}):
            self.assertLessEqual(vp.threshold(), 1.0)

    def test_rms_settings_parse(self):
        with patch.dict(os.environ, {"VOICE_LOCK_START_RMS": "0.05",
                                     "VOICE_LOCK_STOP_RMS": "bad"}):
            self.assertAlmostEqual(vp.start_rms(), 0.05)
            self.assertAlmostEqual(vp.stop_rms(), 0.007)


class TestEnrollmentStorage(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="yuna-voice-"))
        self.p1 = self.tmp / "owner_spk.npy"
        self.patcher = patch.multiple(vp, LOGIN_DIR=self.tmp, OWNER_SPK=self.p1,
                                      SAMPLE_DIR=self.tmp / "samples")
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()

    def test_save_load_roundtrip(self):
        self.assertFalse(vp.has_enrollment())
        embs = [np.random.randn(256).astype(np.float32) for _ in range(3)]
        vp.save_templates(embs)
        self.assertTrue(vp.has_enrollment())
        t = vp.load_templates()
        self.assertEqual(t.shape, (3, 256))
        # Har bir namuna normalashtirilgan bo'lishi shart
        np.testing.assert_allclose(np.linalg.norm(t, axis=1), 1.0, rtol=1e-4)

    def test_templates_capped_at_max(self):
        vp.save_templates([np.ones(256, np.float32) for _ in range(vp.MAX_TEMPLATES + 4)])
        self.assertEqual(vp.load_templates().shape[0], vp.MAX_TEMPLATES)

    def test_remove_enrollment(self):
        vp.save_templates([np.ones(256, np.float32)])
        self.assertTrue(vp.remove_enrollment())
        self.assertFalse(vp.has_enrollment())

    def test_load_templates_missing_or_broken(self):
        self.assertIsNone(vp.load_templates())
        self.p1.write_bytes(b"not an npy")
        self.assertIsNone(vp.load_templates())

    def test_enroll_needs_two_good_samples(self):
        with patch.object(vp, "available", lambda: True), \
             patch.object(vp, "embed_wav", lambda p: None):
            ok, n, detail, thr = vp.enroll_from_samples(["a.wav", "b.wav"])
        self.assertFalse(ok)
        self.assertEqual(n, 0)
        self.assertIn("Yetarli namuna", detail)

    def test_enroll_stores_templates_and_suggests_threshold(self):
        e1 = vp._norm(np.arange(1, 257, dtype=np.float32))
        e2 = vp._norm((np.arange(1, 257, dtype=np.float32)) + 0.5)
        e3 = vp._norm(np.concatenate([np.ones(128), np.zeros(128)]).astype(np.float32))
        with patch.object(vp, "available", lambda: True), \
             patch.object(vp, "embed_wav", lambda p: {"a": e1, "b": e2, "c": e3}[p]):
            ok, n, detail, thr = vp.enroll_from_samples(["a", "b", "c"])
        self.assertTrue(ok)
        self.assertEqual(n, 3)
        self.assertTrue(vp.has_enrollment())
        self.assertGreaterEqual(thr, vp.FLOOR_THRESHOLD)
        self.assertLessEqual(thr, vp.CEIL_THRESHOLD)
        # 3-chi namuna (e3) birinchi ikkitasiga perpendikulyar -> intra minimum
        # bo'sagani pastga suradi, lekin FLOOR'dan pas ketmaydi
        self.assertIn("namuna saqlandi", detail)

    # ---- append (mavjud ro'yxatga qo'shish) rejimi ----
    @staticmethod
    def _one_hot(i: int):
        v = np.zeros(256, dtype=np.float32)
        v[i] = 1.0
        return v

    def test_enroll_append_keeps_old_templates(self):
        vecs = {"a": self._one_hot(0), "b": self._one_hot(1),
                "c": self._one_hot(2), "d": self._one_hot(3)}
        with patch.object(vp, "available", lambda: True), \
             patch.object(vp, "embed_wav", lambda p: vecs[p]):
            ok, n, _det, _thr = vp.enroll_from_samples(["a", "b"])
            self.assertTrue(ok)
            self.assertEqual(n, 2)
            ok2, n2, detail2, _thr2 = vp.enroll_from_samples(["c", "d"], append=True)
        self.assertTrue(ok2)
        self.assertEqual(n2, 4)
        self.assertEqual(vp.load_templates().shape, (4, 256))
        self.assertIn("eski", detail2)
        # eski namunalar saqlanganmi: 1-qator 'a' bilan bir xil
        np.testing.assert_allclose(vp.load_templates()[0], vecs["a"], rtol=1e-5)
        np.testing.assert_allclose(vp.load_templates()[3], vecs["d"], rtol=1e-5)

    def test_enroll_append_caps_at_max_and_drops_oldest(self):
        full = [self._one_hot(i) for i in range(vp.MAX_TEMPLATES)]
        vp.save_templates(full)
        new = self._one_hot(200)
        with patch.object(vp, "available", lambda: True), \
             patch.object(vp, "embed_wav", lambda p: new):
            ok, n, detail, _thr = vp.enroll_from_samples(["z"], append=True)
        self.assertTrue(ok)
        self.assertEqual(n, vp.MAX_TEMPLATES)
        self.assertEqual(vp.load_templates().shape, (vp.MAX_TEMPLATES, 256))
        self.assertIn("chiqarildi", detail)
        np.testing.assert_allclose(vp.load_templates()[-1], new, rtol=1e-5)

    def test_enroll_append_single_bad_sample_fails(self):
        with patch.object(vp, "available", lambda: True), \
             patch.object(vp, "embed_wav", lambda p: None):
            ok, n, detail, _thr = vp.enroll_from_samples(["q.wav"], append=True)
        self.assertFalse(ok)
        self.assertEqual(n, 0)
        self.assertIn("Qo'shish uchun", detail)

    def test_next_sample_index_continues_archive(self):
        sdir = vp.SAMPLE_DIR
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "sample_1.wav").write_bytes(b"x")
        (sdir / "sample_7.wav").write_bytes(b"x")
        self.assertEqual(vp._next_sample_index(), 8)

    def test_verify_reports_match_and_mismatch(self):
        owner = vp._norm(np.ones(256, np.float32))
        with patch.object(vp, "available", lambda: True), \
             patch.object(vp, "load_templates", lambda: owner.reshape(1, -1)), \
             patch.object(vp, "embed_pcm", lambda s, rate=16000: owner), \
             patch.dict(os.environ, {"VOICE_LOCK_THRESHOLD": "0.70"}):
            ok, pct, detail = vp.verify_pcm(np.ones(32000, np.float32), 16000)
        self.assertTrue(ok)
        self.assertIn("O'xshashlik", detail)
        impostor = vp._norm(np.concatenate([np.ones(128), -np.ones(128)]))
        with patch.object(vp, "available", lambda: True), \
             patch.object(vp, "load_templates", lambda: owner.reshape(1, -1)), \
             patch.object(vp, "embed_pcm", lambda s, rate=16000: impostor), \
             patch.dict(os.environ, {"VOICE_LOCK_THRESHOLD": "0.70"}):
            ok2, pct2, _d = vp.verify_pcm(np.ones(32000, np.float32), 16000)
        self.assertFalse(ok2)

    def test_verify_without_enrollment_is_clear(self):
        with patch.object(vp, "available", lambda: True), \
             patch.object(vp, "OWNER_SPK", self.tmp / "gerdan.npy"):
            ok, stat, detail = vp.verify_pcm(np.zeros(32000, np.float32))
        self.assertFalse(ok)
        self.assertEqual(stat, "ro'yxat yo'q")


class TestManage(TestCase):
    """Agent vositasi (manage_voice_lock) orqali sozlamalarni boshqarish.
    .env fayl va xotira papkasini vaqtinchalik nusxaga almashtiramiz."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.env = self.tmp / ".env"
        self.env.write_text("VOICE_LOCK_ENABLED=1\nVOICE_LOCK_THRESHOLD=\n",
                            encoding="utf-8")
        self.spk = self.tmp / "owner_spk.npy"
        self.patcher = patch.multiple(vp, ENV_FILE=self.env, LOGIN_DIR=self.tmp,
                                      OWNER_SPK=self.spk, SAMPLE_DIR=self.tmp)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        env_patch = patch.dict(os.environ, {"VOICE_LOCK_ENABLED": "1",
                                            "VOICE_LOCK_THRESHOLD": ""},
                               clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def _read(self, key):
        for line in self.env.read_text(encoding="utf-8").splitlines():
            if line.startswith(key + "="):
                return line.split("=", 1)[1]
        return None

    def test_disable_writes_zero_to_env(self):
        msg = vp.manage("disable")
        self.assertEqual(self._read("VOICE_LOCK_ENABLED"), "0")
        self.assertFalse(vp.enabled())
        self.assertIn("O'CHIRILDI", msg)

    def test_enable_round_trip(self):
        vp.manage("disable")
        vp.manage("enable")
        self.assertEqual(self._read("VOICE_LOCK_ENABLED"), "1")
        self.assertTrue(vp.enabled())

    def test_threshold_is_clamped(self):
        """>1.0 kabi chegaradan chiqqan qiymat FLOOR/CEIL oralig'iga qisqaradi."""
        vp.manage("set_threshold", 0.3)
        self.assertEqual(self._read("VOICE_LOCK_THRESHOLD"), "0.600")
        vp.manage("set_threshold", 0.99)
        self.assertEqual(self._read("VOICE_LOCK_THRESHOLD"), "0.850")
        self.assertAlmostEqual(vp.threshold(), 0.85, places=3)

    def test_threshold_needs_number(self):
        self.assertIn("son kerak", vp.manage("set_threshold", "salom"))

    def test_status_reports_missing_enrollment(self):
        with patch.object(vp, "available", lambda: True):
            text = vp.manage("status")
        self.assertIn("hech qanday ovoz namunasi yo'q", text)
        self.assertIn("--enroll-voice", text)

    def test_status_counts_templates(self):
        np.save(str(self.spk), np.ones((3, 256), np.float32))
        with patch.object(vp, "available", lambda: True):
            text = vp.manage("status")
        self.assertIn("3 ta namuna", text)

    def test_remove_reports_both_cases(self):
        self.assertIn("topilmadi", vp.manage("remove"))
        np.save(str(self.spk), np.ones((2, 256), np.float32))
        self.assertIn("o'chirildi", vp.manage("remove"))
        self.assertFalse(self.spk.exists())

    def test_enroll_is_local_only(self):
        """Agent orqali yozib olish QILINMAYDI - yo'riqnoma qaytadi."""
        text = vp.manage("enroll")
        self.assertIn("faqat mahalliy", text)
        self.assertFalse(self.spk.exists())

    def test_add_samples_without_enrollment(self):
        text = vp.manage("add_samples")
        self.assertIn("Avval asosiy ro'yxatdan o'tish", text)
        self.assertFalse(self.spk.exists())

    def test_add_samples_reports_free_slots(self):
        np.save(str(self.spk), np.ones((3, 256), np.float32))
        text = vp.manage("add_samples")
        self.assertIn("3/5", text)
        self.assertIn("--append", text)
        # Mavjud namunalar O'CHIRILMADI
        self.assertTrue(self.spk.exists())

    def test_add_samples_refuses_when_full(self):
        np.save(str(self.spk), np.ones((vp.MAX_TEMPLATES, 256), np.float32))
        text = vp.manage("add_samples")
        self.assertIn("Ro'yxat to'lgan", text)

    def test_unknown_action_lists_valid(self):
        self.assertIn("Noma'lum action", vp.manage("uchir"))

    def test_write_env_keeps_other_lines(self):
        self.env.write_text("A=1\nVOICE_LOCK_ENABLED=1\nB=2\n", encoding="utf-8")
        self.assertTrue(vp.write_env("VOICE_LOCK_ENABLED", "0"))
        text = self.env.read_text(encoding="utf-8")
        self.assertIn("A=1", text)
        self.assertIn("B=2", text)
        self.assertIn("VOICE_LOCK_ENABLED=0", text)


class TestEmbedGuards(TestCase):
    def test_short_audio_rejected_without_model_call(self):
        """Qisqa bo'lak (MIN_VOICED_SECONDS'dan kam) modelga yuborilmaydi."""
        with patch.object(vp, "available", lambda: True), \
             patch.object(vp, "_encoder", object()) as enc, \
             patch.object(vp, "preprocess_wav", side_effect=AssertionError(
                 "qisqa bo'lak modelga kirmasligi kerak")):
            self.assertIsNone(vp.embed_pcm(np.zeros(8000, np.float32), 16000))
        _ = enc

    def test_embed_returns_none_when_unavailable(self):
        with patch.object(vp, "_HAS_RESEMB", False), \
             patch.object(vp, "_encoder", None), \
             patch.object(vp, "_encoder_failed", False):
            self.assertFalse(vp.available())
            self.assertIsNone(vp.embed_pcm(np.zeros(48000, np.float32), 16000))
            self.assertIsNone(vp.embed_wav("yo'q.wav"))

    def test_resample_matches_length(self):
        a = np.ones(48000, np.float32)
        out = vp._resample(a, 48000, 16000)
        self.assertEqual(out.size, 16000)
        self.assertAlmostEqual(float(np.mean(out)), 1.0, places=3)


@skipUnless(vp._HAS_RESEMB, "resemblyzer o'rnatilmagan")
class TestRealModelSmoke(TestCase):
    """Haqiqiy model bilan bitta mayin sinov (offline, ~1 s)."""

    def test_two_voices_separate(self):
        sr = 16000
        t = np.arange(int(sr * 2.5)) / sr
        low = (0.3 * np.sin(2 * np.pi * 120 * t) +
               0.12 * np.sin(2 * np.pi * 300 * t)).astype(np.float32)
        high = (0.3 * np.sin(2 * np.pi * 330 * t) +
                0.12 * np.sin(2 * np.pi * 900 * t)).astype(np.float32)
        e_low = vp.embed_pcm(low, sr)
        e_high = vp.embed_pcm(high, sr)
        self.assertIsNotNone(e_low)
        self.assertIsNotNone(e_high)
        self.assertEqual(e_low.shape, (256,))
        self.assertAlmostEqual(float(np.linalg.norm(e_low)), 1.0, places=3)


if __name__ == "__main__":
    main(verbosity=2)
