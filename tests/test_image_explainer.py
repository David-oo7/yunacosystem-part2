"""Rasm tushuntirish testlari (RASM_TUSHUNTIRISH_REJASI.txt, 2-7, 9.8).

Tekshiriladi:
  - rasm xotirada kichraytiriladi (uzun tomon IMAGE_MAX_SIDE dan oshmaydi);
  - prompt izohni savol sifatida oladi va belgi (doira/strelka) qoidasini beradi;
  - vision zanjiri birinchi ishlamagan modeldan keyingisiga o'tadi;
  - oxirgi rasm IMAGE_MEMORY_MINUTES ichida eslab qolinadi, keyin unutiladi;
  - faqat ruxsat etilgan foydalanuvchi rasm yubora oladi;
  - foto handler rasmni diskka saqlamaydi, tarixga yo'l yozmaydi;
  - 4096 belgi limitiga bo'lish ishlaydi;
  - juda katta rasm-hujjat yuklab olinmaydi.

Hech qanday tarmoq/Telegram talab qilmaydi.
"""
import asyncio
import base64
import io
import os
import time
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from PIL import Image

from bot import image_explainer as ie
from providers import vision as pv


def _image_bytes(size=(3000, 2000), mode="RGB", fmt="JPEG", color=(200, 20, 20)):
    buffer = io.BytesIO()
    Image.new(mode, size, color).save(buffer, format=fmt)
    return buffer.getvalue()


def _photo_update(user_id=42, caption=""):
    photo = MagicMock()
    photo.file_id = "file-1"
    message = MagicMock()
    message.caption = caption
    message.photo = [photo]
    message.reply_text = AsyncMock()
    update = MagicMock()
    update.message = message
    update.effective_message = message
    update.effective_user.id = user_id
    update.effective_chat.id = user_id
    return update, message


def _context(raw: bytes):
    tg_file = MagicMock()
    tg_file.file_size = len(raw)
    tg_file.download_as_bytearray = AsyncMock(return_value=bytearray(raw))
    context = MagicMock()
    context.bot.get_file = AsyncMock(return_value=tg_file)
    context.bot.send_chat_action = AsyncMock()
    return context


class PrepareImageTest(unittest.TestCase):
    def test_large_image_is_resized(self):
        raw = _image_bytes((3000, 2000))
        with patch.dict(os.environ, {"IMAGE_MAX_SIDE": "800"}):
            data = ie.prepare_image(raw)
        with Image.open(io.BytesIO(data)) as im:
            self.assertLessEqual(max(im.size), 800)
            self.assertEqual(im.format, "JPEG")

    def test_small_image_is_not_blown_up(self):
        raw = _image_bytes((640, 480))
        with patch.dict(os.environ, {"IMAGE_MAX_SIDE": "1600"}):
            data = ie.prepare_image(raw)
        with Image.open(io.BytesIO(data)) as im:
            self.assertEqual(im.size, (640, 480))

    def test_transparent_png_becomes_jpeg(self):
        raw = _image_bytes((400, 300), mode="RGBA", fmt="PNG")
        data = ie.prepare_image(raw)
        with Image.open(io.BytesIO(data)) as im:
            self.assertEqual(im.format, "JPEG")
            self.assertEqual(im.mode, "RGB")


class PromptTest(unittest.TestCase):
    def test_caption_becomes_question(self):
        prompt = ie.build_prompt("o'ngdagi qizil narsa nima?")
        self.assertIn("o'ngdagi qizil narsa nima?", prompt)
        self.assertIn("doira", prompt)

    def test_no_caption_asks_for_general_description(self):
        prompt = ie.build_prompt("")
        self.assertIn("Izoh berilmagan", prompt)

    def test_prompt_has_privacy_and_expert_rules(self):
        self.assertIn("maxfiy", ie.SYSTEM_PROMPT)
        self.assertIn("mutaxassis o'rnini bosmaydi", ie.SYSTEM_PROMPT)
        self.assertIn("o'ylab topma", ie.SYSTEM_PROMPT)

    def test_followup_detection(self):
        self.assertTrue(ie.is_followup("buni qanday ishlataman?"))
        self.assertTrue(ie.is_followup("narxi qancha"))
        self.assertFalse(ie.is_followup("Chrome ni och"))
        self.assertFalse(ie.is_followup(""))


class VisionChainTest(unittest.TestCase):
    def setUp(self):
        pv._VISION_CACHE.clear()

    def tearDown(self):
        pv._VISION_CACHE.clear()

    def test_falls_back_to_next_model(self):
        broken = MagicMock()
        broken.describe_image.side_effect = RuntimeError("402")
        working = MagicMock()
        working.describe_image.return_value = "  Rasmda olma bor.  "
        with patch.object(pv, "_vision_providers", return_value=[broken, working]):
            text = pv.describe(b"jpeg", "savol")
        self.assertEqual(text, "Rasmda olma bor.")
        working.describe_image.assert_called_once()

    @unittest.skipIf(
        pv.config.cloud_mode or pv.config.role == "server",
        "hub rejimi kerak (backend o'z-o'ziga murojaat qilmasligi uchun)",
    )
    def test_backend_is_added_once_for_hub(self):
        class YunaBackendProvider:
            def describe_image(self, image, prompt):
                return "Natija: -3."

        with patch.object(pv.config, "vision_api_key", ""), patch.object(
            pv.config, "gemini_api_key", ""
        ), patch.object(pv.config, "openrouter_api_key", ""), patch.object(
            pv.config, "groq_api_key", ""
        ), patch(
            "providers.factory.get_vision_provider",
            return_value=YunaBackendProvider(),
        ):
            names = [type(p).__name__ for p in pv._vision_providers()]
        self.assertEqual(names.count("YunaBackendProvider"), 1)

    def test_hung_models_respect_single_deadline(self):
        def hang(image, prompt):
            time.sleep(0.6)
            return "kech"

        first, second = MagicMock(), MagicMock()
        first.describe_image.side_effect = hang
        second.describe_image.side_effect = hang
        with patch.object(pv, "VISION_TIMEOUT_SECONDS", 0.2), patch.object(
            pv, "_vision_providers", return_value=[first, second]
        ):
            started = time.monotonic()
            with self.assertRaises(RuntimeError):
                pv.describe(b"jpeg", "savol")
            elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.45)

    def test_raises_when_all_models_fail(self):
        broken = MagicMock()
        broken.describe_image.side_effect = RuntimeError("402")
        with patch.object(pv, "_vision_providers", return_value=[broken]):
            with self.assertRaises(RuntimeError):
                pv.describe(b"jpeg", "savol")


class BackendVisionTest(unittest.TestCase):
    def test_service_decodes_data_url(self):
        from server import service

        raw = _image_bytes((80, 60))
        data_url = "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")
        with patch("providers.vision.describe", return_value="Rasmda olma bor.") as describe:
            text = service.describe_image(data_url, "bu nima?")
        self.assertEqual(text, "Rasmda olma bor.")
        self.assertEqual(describe.call_args[0][0], raw)
        self.assertIn("bu nima?", describe.call_args[0][1])

    def test_service_rejects_bad_data_url(self):
        from server import service

        with self.assertRaises(ValueError):
            service.describe_image("not-an-image", "")

    def test_backend_404_means_unsupported(self):
        import httpx

        from providers.yuna_backend_provider import YunaBackendProvider

        transport = httpx.MockTransport(lambda request: httpx.Response(404))
        provider = YunaBackendProvider("http://backend.test", "k", transport=transport)
        with self.assertRaises(NotImplementedError):
            provider.describe_image(b"jpeg", "savol")

    def test_backend_returns_vision_text(self):
        import httpx

        from providers.yuna_backend_provider import YunaBackendProvider

        def handler(request):
            self.assertEqual(request.url.path, "/api/v1/vision")
            return httpx.Response(200, json={"text": "  Rasmda olma bor.  "})

        provider = YunaBackendProvider(
            "http://backend.test", "k", transport=httpx.MockTransport(handler)
        )
        self.assertEqual(provider.describe_image(b"jpeg", "savol"), "Rasmda olma bor.")


class MemoryTest(unittest.TestCase):
    def setUp(self):
        ie._LAST.clear()

    def tearDown(self):
        ie._LAST.clear()

    def test_recent_image_is_remembered_then_expires(self):
        with patch.dict(os.environ, {"IMAGE_MEMORY_MINUTES": "30"}):
            with patch.object(ie, "_now", return_value=1000.0):
                ie.remember(7, b"data")
                self.assertIsNotNone(ie.recent(7))
                self.assertEqual(ie.recent(7).data, b"data")
            with patch.object(ie, "_now", return_value=1000.0 + 31 * 60):
                self.assertIsNone(ie.recent(7))
                self.assertNotIn(7, ie._LAST)

    def test_memory_can_be_disabled(self):
        with patch.dict(os.environ, {"IMAGE_MEMORY_MINUTES": "0"}):
            ie.remember(7, b"data")
            self.assertIsNone(ie.recent(7))


class HandlerTest(unittest.TestCase):
    def setUp(self):
        ie._LAST.clear()

    def tearDown(self):
        ie._LAST.clear()

    def test_stranger_is_ignored(self):
        update, message = _photo_update(user_id=99)
        context = _context(_image_bytes((100, 100)))
        with patch.object(ie.config, "allowed_user_ids", {42}):
            asyncio.run(ie.handle_photo(update, context))
        context.bot.get_file.assert_not_called()
        message.reply_text.assert_not_called()

    def test_photo_is_analyzed_in_memory_and_remembered(self):
        update, message = _photo_update(caption="bu nima?")
        context = _context(_image_bytes((2400, 1200)))
        with patch.object(ie.config, "allowed_user_ids", {42}), patch.dict(
            os.environ, {"IMAGE_MAX_SIDE": "800", "IMAGE_MEMORY_MINUTES": "30"}
        ), patch.object(ie, "describe", return_value="Rasmda qizil olma bor.") as vision, patch.object(
            ie, "memory_db"
        ) as db:
            asyncio.run(ie.handle_photo(update, context))

        message.reply_text.assert_awaited()
        self.assertIn("olma", message.reply_text.await_args[0][0])
        passed_image = vision.call_args[0][0]
        self.assertIsInstance(passed_image, bytes)
        self.assertIn("bu nima?", vision.call_args[0][1])
        with Image.open(io.BytesIO(passed_image)) as im:
            self.assertLessEqual(max(im.size), 800)

        last = ie.recent(42)
        self.assertIsNotNone(last)
        self.assertIsInstance(last.data, bytes)

        for call in db.add_message.call_args_list:
            self.assertNotIn("photo_", str(call))
            self.assertNotIn("AI-incoming", str(call))

    def test_oversized_image_document_is_not_downloaded(self):
        document = MagicMock()
        document.file_id = "doc-1"
        document.file_size = ie.MAX_DOWNLOAD_BYTES + 1
        message = MagicMock()
        message.document = document
        message.caption = ""
        message.reply_text = AsyncMock()
        update = MagicMock()
        update.message = message
        update.effective_message = message
        update.effective_user.id = 42
        context = _context(b"x")
        with patch.object(ie.config, "allowed_user_ids", {42}):
            asyncio.run(ie.handle_image_document(update, context))
        context.bot.get_file.assert_not_called()
        self.assertIn("juda katta", message.reply_text.await_args[0][0])

    def test_followup_uses_last_image(self):
        ie.remember(42, b"jpeg-bytes")
        update, message = _photo_update()
        update.message.text = "uning narxi qancha?"
        context = _context(b"")
        with patch.object(ie.config, "allowed_user_ids", {42}), patch.dict(
            os.environ, {"IMAGE_MEMORY_MINUTES": "30"}
        ), patch.object(ie, "describe", return_value="Taxminan 10 ming so'm.") as vision:
            handled = asyncio.run(
                ie.handle_followup(update, context, "uning narxi qancha?")
            )
        self.assertTrue(handled)
        self.assertEqual(vision.call_args[0][0], b"jpeg-bytes")
        self.assertIn("narxi", vision.call_args[0][1])
        self.assertIn("10 ming", message.reply_text.await_args[0][0])

    def test_plain_command_is_not_treated_as_followup(self):
        ie.remember(42, b"jpeg-bytes")
        update, _message = _photo_update()
        context = _context(b"")
        with patch.object(ie.config, "allowed_user_ids", {42}), patch.dict(
            os.environ, {"IMAGE_MEMORY_MINUTES": "30"}
        ):
            handled = asyncio.run(
                ie.handle_followup(update, context, "Chrome ni och")
            )
        self.assertFalse(handled)


class TextLimitTest(unittest.TestCase):
    def test_long_answer_is_split_under_limit(self):
        parts = ie._split_text("a" * 9000 + "\n" + "b" * 5000)
        self.assertTrue(all(len(p) <= ie.TEXT_SAFE_LIMIT for p in parts))
        self.assertGreater(len(parts), 1)

    def test_short_answer_is_single_part(self):
        self.assertEqual(ie._split_text("salom"), ["salom"])


if __name__ == "__main__":
    unittest.main()
