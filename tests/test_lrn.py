"""LRN (Local Response Network) testlari: reja 12-bo'limi."""
from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core.local_reply import lrn
from core.local_reply.analyzer import analyze, time_part
from core.local_reply.engine import LocalReplyEngine
from core.local_reply.lrn_context import ContextManager
from core.local_reply.lrn_intents import detect_intent
from core.local_reply.lrn_selector import (
    ResponseSelector,
    get_bank,
    personality_filter,
)
from core.local_reply.normalize import detect_language
from scripts.import_lrn_responses import import_responses

ROOT = Path(__file__).resolve().parent.parent
TXT = ROOT / "data" / "local_responses" / "Yuna_Local_Response_4000plus.txt"
JSON = ROOT / "data" / "local_responses" / "lrn_responses.json"

EXPECTED_INTENTS = [
    "greeting", "farewell", "wellbeing", "thanks", "apology", "praise",
    "humor", "simple_questions", "confirmation", "refusal", "surprise",
    "joy", "boredom", "help", "continue_conversation", "start_conversation",
    "waiting_answer", "misunderstanding", "daily_chat", "emotional_support",
]

INTENT_SAMPLES = {
    "greeting": "Salom",
    "farewell": "Xayr, ko'rishguncha",
    "wellbeing": "Qalaysan?",
    "thanks": "Rahmat sizga",
    "apology": "Kechirasiz, uzr",
    "praise": "Bravo, juda zo'r ish",
    "humor": "Bu hazil edi, kuldim",
    "simple_questions": "Nima gap, qanday yangiliklar?",
    "confirmation": "Ha, to'g'ri, kelishdik",
    "refusal": "Yo'q, kerak emas",
    "surprise": "Voy, rostdanmi?",
    "joy": "Men juda xursandman",
    "boredom": "Zerikdim, nima qilay?",
    "help": "Menga yordam kerak",
    "continue_conversation": "Davom et, yana gapir",
    "start_conversation": "Suhbat boshlaymizmi, gaplashamizmi?",
    "waiting_answer": "Javob kutayapman, tezroq javob ber",
    "misunderstanding": "Tushunmadim, takrorla",
    "daily_chat": "Bugun nima qilding, kuning qanday o'tdi?",
    "emotional_support": "Xafaman, charchadim",
}


class LRNBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.memory = Path(self.tmp.name) / "lrn_context.json"
        self._env = {
            name: os.environ.get(name)
            for name in (
                "LRN_ENABLED", "LRN_MEMORY_PATH", "LRN_BANK_PATH",
                "LRN_LEARN_PRIVATE", "LRN_PRIVATE_PEERS", "LRN_DEFAULT_TZ",
                "USERBOT_LOCAL_FALLBACK",
            )
        }
        os.environ["LRN_ENABLED"] = "1"
        os.environ["LRN_MEMORY_PATH"] = str(self.memory)
        os.environ["USERBOT_LOCAL_FALLBACK"] = "1"
        os.environ.pop("LRN_BANK_PATH", None)
        os.environ.pop("LRN_LEARN_PRIVATE", None)
        os.environ.pop("LRN_PRIVATE_PEERS", None)
        os.environ.pop("LRN_DEFAULT_TZ", None)
        engine = lrn.get_lrn()
        engine.context._explicit_path = None
        engine.context.reload()
        engine.context.reset()
        engine.bank.reload()

    def tearDown(self):
        engine = lrn.get_lrn()
        engine.context.reset()
        engine.context._explicit_path = None
        engine.context.reload()
        for name, value in self._env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self.tmp.cleanup()


class ImportTestCase(LRNBase):
    def test_source_txt_has_4000_numbered_responses(self):
        text = TXT.read_text(encoding="utf-8")
        lines = [line for line in text.splitlines() if line[:4].isdigit()]
        self.assertEqual(len(lines), 4000)
        self.assertTrue(lines[0].startswith("0001. "))
        self.assertTrue(lines[-1].startswith("4000. "))

    def test_bank_has_20_categories_and_200_each(self):
        bank = get_bank()
        counts = bank.counts()
        self.assertEqual(bank.total(), 4000)
        self.assertEqual(len(counts), 20)
        self.assertEqual(set(counts), set(EXPECTED_INTENTS))
        for intent, count in counts.items():
            self.assertEqual(count, 200, intent)

    def test_global_ids_and_texts_are_unique(self):
        data = json.loads(JSON.read_text(encoding="utf-8"))
        responses = data["responses"]
        ids = [item["id"] for item in responses]
        texts = [item["text"] for item in responses]
        self.assertEqual(len(ids), 4000)
        self.assertEqual(len(set(ids)), 4000)
        self.assertEqual(len(set(texts)), 4000)
        self.assertTrue(all(item["lang"] == "uz" for item in responses))
        for key in ("category", "intent", "tone", "length", "words", "emoji",
                    "time_hint", "near_duplicate"):
            self.assertIn(key, responses[0])
        stats = data["stats"]
        self.assertEqual(stats["exact_duplicates"], 0)
        self.assertEqual(stats["duplicate_ids"], 0)
        self.assertEqual(stats["near_duplicate_pairs"], 20)
        self.assertEqual(stats["near_duplicate_flagged"], 40)
        self.assertEqual(stats["unique_texts"], 4000)

    def test_import_script_is_reproducible(self):
        out = Path(self.tmp.name) / "imported.json"
        stats = import_responses(TXT, out)
        self.assertEqual(stats["total"], 4000)
        self.assertEqual(stats["exact_duplicates"], 0)
        self.assertEqual(len(stats["per_category"]), 20)
        self.assertTrue(all(count == 200 for count in stats["per_category"].values()))
        imported = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(len(imported["responses"]), 4000)


class AnalyzerTestCase(LRNBase):
    def test_languages(self):
        self.assertEqual(detect_language("Salom, qalaysan?"), "uz")
        self.assertEqual(detect_language("Привет, как дела?"), "ru")
        self.assertEqual(detect_language("Hello, how are you?"), "en")
        self.assertEqual(analyze("Hello, how are you?").lang, "en")
        self.assertEqual(analyze("Привет").lang, "ru")

    def test_message_types_and_tone(self):
        self.assertEqual(analyze("Salom!").message_type, "greeting")
        self.assertEqual(analyze("Bu nima?").message_type, "question")
        self.assertEqual(analyze("Bugun havo issiq.").message_type, "statement")
        self.assertEqual(analyze("😊🔥").message_type, "emoji")
        self.assertEqual(analyze("Qalaysan?").tone, "informal")
        self.assertEqual(analyze("Qandaysiz?").tone, "formal")
        self.assertEqual(analyze("Bugun ishlar bor.").tone, "neutral")
        self.assertTrue(analyze("Salom 😊").has_emoji)

    def test_time_parts_tashkent(self):
        # UTC+5: 03:00 UTC -> 08:00 (morning), 12:00 -> 17:00 (day),
        # 15:00 -> 20:00 (evening), 20:00 -> 01:00 (night).
        base = 1767225600  # 2026-01-01 00:00 UTC
        self.assertEqual(time_part(base + 3 * 3600), "morning")
        self.assertEqual(time_part(base + 12 * 3600), "day")
        self.assertEqual(time_part(base + 15 * 3600), "evening")
        self.assertEqual(time_part(base + 20 * 3600), "night")


class IntentTestCase(LRNBase):
    def test_all_20_categories_are_detected(self):
        for intent, sample in INTENT_SAMPLES.items():
            with self.subTest(intent=intent):
                match = detect_intent(sample)
                self.assertEqual(match.intent, intent, sample)
                self.assertGreaterEqual(match.confidence, 0.84)

    def test_russian_and_english_intents(self):
        self.assertEqual(detect_intent("Извини меня").intent, "apology")
        self.assertEqual(detect_intent("мне скучно").intent, "boredom")
        self.assertEqual(detect_intent("Thank you very much").intent, "thanks")
        self.assertEqual(detect_intent("I am so bored").intent, "boredom")
        self.assertEqual(detect_intent("help me please").intent, "help")

    def test_unknown_text_is_not_hijacked(self):
        self.assertEqual(detect_intent("qwerty tushunarsiz matn").intent, "unknown")
        self.assertEqual(detect_intent("kvant fizikasi haqida gapirib ber").intent, "unknown")


class ContextTestCase(LRNBase):
    def test_style_learning_and_persistence(self):
        peer = 501
        context = ContextManager(self.memory)
        context.observe(peer, analyze("Hello, how are you? 😊"), now=1000.0)
        context.observe(peer, analyze("ok"), now=1001.0)
        profile = context.profile(peer)
        self.assertEqual(profile["total_msgs"], 2)
        self.assertEqual(profile["emoji_msgs"], 1)
        self.assertGreater(profile["lang_counts"].get("en", 0), 0)
        style = context.style(peer)
        self.assertEqual(style["lang"], "en")
        self.assertTrue(style["uses_emoji"])

        context.record_response(
            peer, intent="apology", response_id="0801", category="KECHIRIM",
            lang="uz", style="formal", layer="static", text="Kechirim qabul qilindi.",
            now=1002.0,
        )
        context.flush()
        self.assertTrue(self.memory.exists())
        other = ContextManager(self.memory)
        history = other.history(peer)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["intent"], "apology")
        self.assertEqual(history[0]["response_id"], "0801")
        self.assertEqual(history[0]["category"], "KECHIRIM")
        self.assertEqual(history[0]["ts"], 1002.0)

    def test_per_user_isolation(self):
        context = ContextManager(self.memory)
        context.observe(1, analyze("Salom, qalaysan?"), now=10.0)
        context.observe(2, analyze("Hello, how are you?"), now=11.0)
        self.assertEqual(context.profile(1)["total_msgs"], 1)
        self.assertEqual(context.profile(2)["total_msgs"], 1)
        self.assertEqual(context.style(1)["lang"], "uz")
        self.assertEqual(context.style(2)["lang"], "en")

    def test_private_chats_can_be_excluded_from_learning(self):
        os.environ["LRN_LEARN_PRIVATE"] = "0"
        context = ContextManager(self.memory)
        context.observe(601, analyze("Salom"), is_private=True)
        self.assertEqual(context.profile(601), {})
        context.observe(601, analyze("Salom"), is_private=False)
        self.assertEqual(context.profile(601)["total_msgs"], 1)

        os.environ["LRN_LEARN_PRIVATE"] = "1"
        os.environ["LRN_PRIVATE_PEERS"] = "602"
        context.observe(602, analyze("Hello there"), is_private=False)
        self.assertEqual(context.profile(602), {})


class SelectorTestCase(LRNBase):
    def test_static_selection_avoids_repeats(self):
        selector = ResponseSelector()
        analysis = analyze("kechirasiz")
        recent_ids: list[str] = []
        recent_texts: list[str] = []
        seen = set()
        for _ in range(10):
            selection = selector.select(
                "apology", analysis, lang="uz",
                recent_ids=recent_ids, recent_texts=recent_texts,
            )
            self.assertIsNotNone(selection)
            self.assertEqual(selection.layer, "static")
            self.assertEqual(selection.category, "KECHIRIM")
            self.assertTrue(selection.response_id)
            self.assertRegex(selection.response_id, r"^0[89]\d{2}$")
            self.assertNotIn(selection.text, seen)
            seen.add(selection.text)
            recent_ids.append(selection.response_id)
            recent_texts.append(selection.text)

    def test_dynamic_templates_for_ru_and_en(self):
        selector = ResponseSelector()
        ru = selector.select("apology", analyze("извини"), lang="ru")
        self.assertIsNotNone(ru)
        self.assertEqual(ru.layer, "dynamic")
        self.assertRegex(ru.text, r"[А-Яа-я]")

        en = selector.select("help", analyze("help me"), lang="en")
        self.assertIsNotNone(en)
        self.assertEqual(en.layer, "dynamic")
        self.assertIn("help", en.text.lower())

    def test_greeting_uses_time_aware_template(self):
        selector = ResponseSelector()
        morning_ts = 1767236400 + 3 * 3600  # 08:00 Tashkent
        analysis = analyze("good morning", now=morning_ts)
        self.assertEqual(analysis.time_part, "morning")
        selection = selector.select("greeting", analysis, lang="en", now=morning_ts)
        self.assertIsNotNone(selection)
        self.assertIn("Good morning", selection.text)

    def test_personality_filter_and_emoji_adaptation(self):
        self.assertIn("sen", personality_filter(
            "{sen} yaxshisan", analyze("qalaysan")
        ))
        polite = personality_filter("{sen} yaxshisan", analyze("qandaysiz"))
        self.assertIn("siz", polite)
        self.assertNotIn("{", polite)
        with_emoji = personality_filter(
            "Yaxshi.", analyze("salom"), {"uses_emoji": True, "tone": "informal"}
        )
        self.assertIn("🙂", with_emoji)

    def test_contextual_layer_uses_previous_intent(self):
        selector = ResponseSelector()
        selection = selector.select_contextual(
            "praise", analyze("zo'r ish"), "uz", {}, set(), set(), "praise"
        )
        self.assertIsNotNone(selection)
        self.assertEqual(selection.layer, "contextual")
        self.assertTrue(selection.text)


class RouterAndEngineTestCase(LRNBase):
    def test_router_local_and_ai_fallback(self):
        router = lrn.ResponseRouter()
        local_match = detect_intent("kechirasiz")
        self.assertEqual(router.route(analyze("kechirasiz"), local_match), "local")
        unknown = detect_intent("qwerty tushunarsiz matn")
        self.assertEqual(
            router.route(analyze("qwerty tushunarsiz matn"), unknown), "ai_fallback"
        )
        # Murakkab savol AI ga qaytadi.
        complex_text = "nima uchun osmon ko'k? tushuntirib ber"
        self.assertEqual(
            router.route(analyze(complex_text), detect_intent(complex_text)),
            "ai_fallback",
        )

    def test_engine_new_intents_work(self):
        engine = LocalReplyEngine()
        for text, expected in (
            ("kechirasiz", "apology"),
            ("bravo, juda zo'r ish", "praise"),
            ("zerikdim, nima qilay?", "boredom"),
            ("yordam kerak", "help"),
            ("tushunmadim, takrorla", "misunderstanding"),
            ("xafaman, charchadim", "emotional_support"),
        ):
            with self.subTest(text=text):
                reply = engine.get_local_reply(text, peer_id=710)
                self.assertIsNotNone(reply, text)
                self.assertEqual(reply.kind, "local")
                self.assertEqual(reply.intent, expected)
                self.assertNotIn("{", reply.text)

    def test_legacy_intents_are_preserved(self):
        engine = LocalReplyEngine()
        self.assertEqual(engine.get_local_reply("Salom", peer_id=711).intent, "greeting")
        self.assertEqual(engine.get_local_reply("Qalaysan?", peer_id=712).intent, "wellbeing")
        self.assertEqual(engine.get_local_reply("Rahmat", peer_id=713).intent, "thanks")
        unknown = engine.get_local_reply("qwerty tushunarsiz matn", peer_id=714)
        self.assertEqual(unknown.intent, "unknown")
        self.assertEqual(unknown.kind, "hold")

    def test_english_and_russian_replies(self):
        engine = LocalReplyEngine()
        english = engine.get_local_reply("hello, how are you?", peer_id=720)
        self.assertIsNotNone(english)
        self.assertEqual(english.kind, "local")
        self.assertRegex(english.text, r"[A-Za-z]")
        russian = engine.get_local_reply("извини меня", peer_id=721)
        self.assertIsNotNone(russian)
        self.assertEqual(russian.intent, "apology")
        self.assertRegex(russian.text, r"[А-Яа-я]")

    def test_no_consecutive_duplicate_and_memory_recorded(self):
        engine = LocalReplyEngine()
        peer = 730
        first = engine.get_local_reply("kechirasiz", peer_id=peer)
        second = engine.get_local_reply("kechirasiz", peer_id=peer)
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        self.assertNotEqual(first.text, second.text)
        history = lrn.get_lrn().context.history(peer)
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["intent"], "apology")
        self.assertIn("ts", history[0])
        self.assertIn("style", history[0])

    def test_parallel_users(self):
        engine = LocalReplyEngine()
        messages = [
            ("kechirasiz", "apology"),
            ("tushunmadim, takrorla", "misunderstanding"),
            ("xafaman", "emotional_support"),
            ("yordam kerak", "help"),
            ("zerikdim", "boredom"),
        ]
        errors: list[Exception] = []

        def run(peer: int) -> list[str]:
            results: list[str] = []
            try:
                for index in range(10):
                    text, _intent = messages[index % len(messages)]
                    reply = engine.get_local_reply(text, peer_id=peer)
                    if reply is None or not reply.text:
                        raise AssertionError(f"javob yo'q: {text}")
                    results.append(reply.text)
            except Exception as exc:  # noqa: BLE001 - testda yig'amiz
                errors.append(exc)
            return results

        with ThreadPoolExecutor(max_workers=8) as pool:
            outputs = list(pool.map(run, range(1000, 1008)))
        self.assertEqual(errors, [])
        self.assertEqual(len(outputs), 8)
        for index, items in enumerate(outputs):
            self.assertEqual(len(items), 10)
            self.assertEqual(lrn.get_lrn().context.turns(1000 + index), 10)
        # Har bir javob bitta yozuvchi thread ichida ketma-ket takrorlanmasin.
        for items in outputs:
            for left, right in zip(items, items[1:]):
                self.assertNotEqual(left, right)

    def test_performance(self):
        started = time.perf_counter()
        bank = get_bank()
        self.assertEqual(bank.total(), 4000)
        engine = LocalReplyEngine()
        for index in range(300):
            reply = engine.get_local_reply("kechirasiz", peer_id=2000)
            self.assertIsNotNone(reply)
        elapsed = time.perf_counter() - started
        self.assertLess(elapsed, 5.0, f"300 javob {elapsed:.2f}s ketdi")


if __name__ == "__main__":
    unittest.main()
