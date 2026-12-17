import unittest
from unittest.mock import patch

import app as app_module


class ArabicToolsTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()

    def test_health_route_is_unchanged(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json().get("status"), "ok")

    def test_dictionary_requires_a_word(self):
        response = self.client.post("/api/dictionary", json={"word": " "})
        self.assertEqual(response.status_code, 400)

    @patch("arabic_tools._call_gemini")
    @patch("arabic_tools._lookup_wiktionary")
    def test_dictionary_returns_source_and_explanation(self, lookup, gemini):
        lookup.return_value = {
            "title": "استعار",
            "extract": "مادة معجمية للاختبار.",
            "url": "https://ar.wiktionary.org/wiki/%D8%A7%D8%B3%D8%AA%D8%B9%D8%A7%D8%B1"
        }
        gemini.return_value = ("شرح لغوي للاختبار.", "test-model", None)
        response = self.client.post(
            "/api/dictionary",
            json={"word": "استعار", "context": "استعار سلماً من قلب غيره"}
        )
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertTrue(data["source_found"])
        self.assertIn("wiktionary.org", data["source_url"])
        self.assertIn("شرح لغوي", data["report"])

    def test_grammar_rejects_too_short_text(self):
        response = self.client.post("/api/grammar", json={"text": "أب"})
        self.assertEqual(response.status_code, 400)

    @patch("arabic_tools._call_gemini")
    def test_grammar_requires_two_passes_and_returns_reviewed_report(self, gemini):
        gemini.side_effect = [
            ("مسودة الإعراب.", "primary-model", None),
            ("الإعراب بعد المراجعة.", "review-model", None)
        ]
        response = self.client.post(
            "/api/grammar",
            json={"text": "قرأ الطالب الكتاب."}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(gemini.call_count, 2)
        data = response.get_json()
        self.assertTrue(data["reviewed"])
        self.assertEqual(data["report"], "الإعراب بعد المراجعة.")
        final_prompt = gemini.call_args_list[1].args[0]
        self.assertIn("أخرج للمستخدم الإعراب النهائي الصحيح فقط", final_prompt)
        self.assertIn("جدولاً واحداً", final_prompt)
        self.assertIn("لا تكتب مسودة أو مراجعة أو اعتراضات", final_prompt)


    @patch("arabic_tools._call_gemini")
    def test_grammar_review_is_completed_even_when_same_model_is_used(self, gemini):
        gemini.side_effect = [
            ("مسودة الإعراب.", "same-model", None),
            ("الإعراب بعد المراجعة.", "same-model", None)
        ]
        response = self.client.post(
            "/api/grammar",
            json={"text": "قرأ الطالب الكتاب."}
        )
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertTrue(data["reviewed"])
        self.assertTrue(data["review_pass_completed"])
        self.assertFalse(data["review_model_distinct"])


if __name__ == "__main__":
    unittest.main()
