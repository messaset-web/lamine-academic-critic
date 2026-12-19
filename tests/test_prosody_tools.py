import unittest
from unittest.mock import patch

import app as app_module
import prosody_tools


class ProsodyToolsTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()

    def test_requires_a_poem(self):
        response = self.client.post("/api/prosody", json={"text": "قصير"})
        self.assertEqual(response.status_code, 400)

    def test_requires_explicit_or_line_based_hemistichs(self):
        response = self.client.post("/api/prosody", json={"text": "هذا بيت واحد في سطر واحد"})
        self.assertEqual(response.status_code, 400)

    @patch("prosody_tools._call_gemini")
    def test_prosody_requires_two_passes_and_returns_reviewed_report(self, gemini):
        gemini.side_effect = [
            ("مسودة التقطيع.", "primary-model", None),
            ("التقطيع بعد المراجعة.", "primary-model", None),
        ]
        response = self.client.post(
            "/api/prosody",
            json={"text": "ألا ليت الشباب يعود يوماً | فأخبره بما فعل المشيب\nبيت ثان طويل بما يكفي | عجز ثان طويل بما يكفي"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(gemini.call_count, 2)
        data = response.get_json()
        self.assertTrue(data["reviewed"])
        self.assertEqual(data["report"], "التقطيع بعد المراجعة.")
        self.assertIn("لا تبدأ بافتراض البحر", gemini.call_args_list[0].args[0])
        self.assertIn("أعد تقطيع النص الأصلي", gemini.call_args_list[1].args[0])

    @patch("prosody_tools._call_gemini")
    def test_does_not_return_unreviewed_draft_when_second_pass_fails(self, gemini):
        gemini.side_effect = [
            ("مسودة أولية غير مدققة.", "primary-model", None),
            (None, "primary-model", {"status": 503, "error": "تعذر الاتصال"}),
        ]
        response = self.client.post(
            "/api/prosody",
            json={"text": "ألا ليت الشباب يعود يوماً | فأخبره بما فعل المشيب"}
        )
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("مسودة أولية", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
