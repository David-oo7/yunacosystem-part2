"""YUNA Smart Response System: matn rejimi va tozalash (AI'siz)."""
import unittest

from core.response_controller import (
    MODE_MICRO,
    MODE_SHORT,
    MODE_NORMAL,
    MODE_DETAILED,
    INTENT_GREETING,
    INTENT_CONFIRMATION,
    INTENT_BRIEF_REQUEST,
    INTENT_DETAILED_REQUEST,
    INTENT_TECHNICAL,
    plan_response,
    refine_response,
)


class TestResponseControllerModes(unittest.TestCase):
    def test_greeting_uses_micro(self):
        plan = plan_response("Salom, qalaysan?")
        self.assertEqual(plan.intent, INTENT_GREETING)
        self.assertEqual(plan.mode, MODE_MICRO)
        self.assertEqual(plan.max_tokens, 120)
        self.assertIn("MICRO", plan.directive)

    def test_confirmation_uses_micro(self):
        plan = plan_response("Ha, tushundim, rahmat")
        self.assertEqual(plan.intent, INTENT_CONFIRMATION)
        self.assertEqual(plan.mode, MODE_MICRO)

    def test_simple_question_uses_short(self):
        plan = plan_response("Bugun havo qanday bo'ladi?")
        self.assertEqual(plan.mode, MODE_SHORT)
        self.assertEqual(plan.max_tokens, 260)
        self.assertIn("SHORT", plan.directive)

    def test_technical_question_uses_normal(self):
        plan = plan_response("Python FastAPI da CORS xatosini qanday tuzataman?")
        self.assertEqual(plan.intent, INTENT_TECHNICAL)
        self.assertEqual(plan.mode, MODE_NORMAL)
        self.assertEqual(plan.max_tokens, 700)

    def test_complex_project_uses_detailed(self):
        plan = plan_response(
            "Yangi Telegram bot va FastAPI backend uchun loyiha arxitekturasi va "
            "reja tuzib ber, ma'lumotlar bazasi va xavfsizlikni ham ko'rsat."
        )
        self.assertEqual(plan.intent, INTENT_DETAILED_REQUEST)
        self.assertEqual(plan.mode, MODE_DETAILED)
        self.assertIsNone(plan.max_tokens)

    def test_explicit_detailed_request(self):
        plan = plan_response("Docker qanday ishlashini batafsil tushuntir")
        self.assertEqual(plan.intent, INTENT_DETAILED_REQUEST)
        self.assertEqual(plan.mode, MODE_DETAILED)
        self.assertIsNone(plan.max_tokens)

    def test_explicit_brief_request(self):
        plan = plan_response("Docker nima? Qisqa ayt")
        self.assertEqual(plan.intent, INTENT_BRIEF_REQUEST)
        self.assertEqual(plan.mode, MODE_MICRO)
        self.assertEqual(plan.max_tokens, 120)

    def test_history_followup_preserves_context(self):
        history = [
            {"role": "user", "content": "Python async/await nima uchun kerak?"},
            {"role": "assistant", "content": "I/O kutish vaqtida boshqa vazifalarni bajarish uchun."},
        ]
        plan = plan_response("Nega?", history=history)
        self.assertTrue(plan.uses_history_context)
        self.assertEqual(plan.mode, MODE_NORMAL)
        self.assertIn("Oldingi suhbat kontekstini saqlab javob ber", plan.directive)


class TestResponseRefinement(unittest.TestCase):
    def test_strips_robotic_opener_in_micro_short(self):
        plan = plan_response("Bugun nima qilsam bo'ladi?")
        raw = "Albatta! Sizga yordam berishdan xursandman. Bugun sayrga chiqing."
        cleaned = refine_response(raw, plan=plan)
        self.assertEqual(cleaned, "Bugun sayrga chiqing.")

    def test_deduplicates_repeated_sentences(self):
        plan = plan_response("Python nima?")
        raw_exact = "Python — qulay til. Python — qulay til. Unda ko'p kutubxonalar bor."
        cleaned = refine_response(raw_exact, plan=plan)
        self.assertEqual(cleaned, "Python — qulay til. Unda ko'p kutubxonalar bor.")

    def test_preserves_emotion_tag_and_code_block(self):
        plan = plan_response("Salom")
        raw = "[happy] Salom! Nima gap?\n```python\nprint('ok')\nprint('ok')\n```"
        cleaned = refine_response(raw, plan=plan)
        self.assertTrue(cleaned.startswith("[happy] "))
        self.assertIn("print('ok')\nprint('ok')", cleaned)


if __name__ == "__main__":
    unittest.main()
