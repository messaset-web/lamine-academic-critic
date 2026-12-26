import unittest
from unittest.mock import patch

import app as app_module
import arabic_tools


class ArabicToolsTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()

    def test_health_route_is_unchanged(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json().get("status"), "ok")

    @patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"})
    @patch("arabic_tools.requests.post")
    def test_gemini_client_does_not_follow_redirects(self, post):
        post.return_value.status_code = 302
        result, model, error = arabic_tools._call_gemini(
            "prompt", "system", model_override="test-model"
        )
        self.assertIsNone(result)
        self.assertEqual(model, "test-model")
        self.assertEqual(error["status"], 502)
        self.assertFalse(post.call_args.kwargs["allow_redirects"])

    @patch("arabic_tools.requests.get")
    def test_wiktionary_client_does_not_follow_redirects(self, get):
        get.return_value.status_code = 302
        self.assertIsNone(arabic_tools._lookup_wiktionary("لفظة"))
        self.assertFalse(get.call_args.kwargs["allow_redirects"])

    @patch("arabic_tools.requests.get")
    def test_wiktionary_reuses_cached_verified_entries(self, get):
        from unittest.mock import Mock
        arabic_tools._WIKTIONARY_CACHE.clear()
        search = Mock(status_code=200)
        search.json.return_value = {
            "query": {"search": [{"title": "استعار"}]}
        }
        page = Mock(status_code=200)
        page.json.return_value = {
            "query": {"pages": {"1": {"extract": "مادة معجمية موثقة."}}}
        }
        get.side_effect = [search, page]

        first = arabic_tools._lookup_wiktionary("استعار")
        second = arabic_tools._lookup_wiktionary("استعار")

        self.assertEqual(first, second)
        self.assertEqual(first["extract"], "مادة معجمية موثقة.")
        self.assertEqual(get.call_count, 2)
        arabic_tools._WIKTIONARY_CACHE.clear()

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

    def test_dictionary_text_rejects_short_input(self):
        response = self.client.post(
            "/api/dictionary/analyze-text", json={"text": "قصير"}
        )
        self.assertEqual(response.status_code, 400)

    def test_dictionary_text_rejects_oversized_input(self):
        response = self.client.post(
            "/api/dictionary/analyze-text", json={"text": "ك" * 30001}
        )
        self.assertEqual(response.status_code, 413)

    @patch("arabic_tools._call_gemini")
    def test_dictionary_text_extracts_contextual_vocabulary(self, gemini):
        gemini.return_value = (
            "## معجم مفردات النص\\n### أفلاذ\\nالمعنى السياقي...",
            "test-model",
            None
        )
        response = self.client.post(
            "/api/dictionary/analyze-text",
            json={"text": "تتوزع أفلاذ المعنى في تضاعيف النص وتستدعي تأويلاً."}
        )
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertIn("أفلاذ", data["report"])
        self.assertIn("source_note", data)
        prompt = gemini.call_args.args[0]
        self.assertIn("بحد أقصى 25 مفردة", prompt)
        self.assertIn("معناها الأرجح في هذا السياق", prompt)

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
