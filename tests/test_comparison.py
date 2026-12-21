import os
import unittest
from unittest.mock import patch, Mock

from app import app


def gemini_response(text="تقرير مقارنة موثق بالشواهد.", status=200):
    response = Mock()
    response.status_code = status
    if status < 400:
        response.json.return_value = {
            "steps": [{
                "type": "model_output",
                "content": [{"type": "text", "text": text}],
            }]
        }
    else:
        response.json.return_value = {"error": {"message": "temporary failure"}}
    return response


class LiteraryComparisonRouteTests(unittest.TestCase):
    _client_counter = 0

    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()
        type(self)._client_counter += 1
        self.headers = {"CF-Connecting-IP": f"198.51.100.{type(self)._client_counter}"}
        self.payload = {
            "text_a": "هذا نص أدبي أول يتضمن صوراً وبناءً دلالياً واضحاً للاختبار النقدي.",
            "text_b": "هذا نص أدبي ثانٍ يختلف في لغته وإيقاعه وبنائه عن النص الأول.",
            "title_a": "النص الأول",
            "title_b": "النص الثاني",
            "kind_a": "قصيدة نثر",
            "kind_b": "نص نثري / أدبي",
        }

    @patch.dict(os.environ, {"GEMINI_API_KEY": "gemini-test", "GEMINI_COMPARE_MODEL": "gemini-test-primary"}, clear=False)
    @patch("comparison_engine.requests.post")
    def test_compares_both_texts_and_returns_the_model(self, post):
        post.return_value = gemini_response()
        response = self.client.post("/api/compare", json=self.payload, headers=self.headers)

        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["comparison"], "تقرير مقارنة موثق بالشواهد.")
        self.assertEqual(result["model"], "gemini-test-primary")
        request_payload = post.call_args.kwargs["json"]
        self.assertIn(self.payload["text_a"], request_payload["input"])
        self.assertIn(self.payload["text_b"], request_payload["input"])
        self.assertIn("لا تنشئ اقتباساً", request_payload["system_instruction"])
        self.assertFalse(request_payload["store"])

    @patch.dict(os.environ, {"GEMINI_API_KEY": "gemini-test"}, clear=False)
    @patch("comparison_engine.requests.post")
    def test_rejects_short_or_missing_text_before_provider_call(self, post):
        payload = dict(self.payload)
        payload["text_b"] = "قصير"
        response = self.client.post("/api/compare", json=payload, headers=self.headers)
        self.assertEqual(response.status_code, 400)
        post.assert_not_called()

    @patch.dict(os.environ, {"GEMINI_API_KEY": "gemini-test"}, clear=False)
    @patch("comparison_engine.requests.post")
    def test_rejects_oversized_text_before_provider_call(self, post):
        payload = dict(self.payload)
        payload["text_a"] = "أ" * 80001
        response = self.client.post("/api/compare", json=payload, headers=self.headers)
        self.assertEqual(response.status_code, 413)
        post.assert_not_called()

    @patch.dict(os.environ, {}, clear=True)
    @patch("comparison_engine.requests.post")
    def test_missing_api_key_returns_configuration_error(self, post):
        response = self.client.post("/api/compare", json=self.payload, headers=self.headers)
        self.assertEqual(response.status_code, 503)
        self.assertIn("GEMINI_API_KEY", response.get_json()["error"])
        post.assert_not_called()

    @patch.dict(os.environ, {"GEMINI_API_KEY": "gemini-test", "GEMINI_COMPARE_MODEL": "gemini-test-primary"}, clear=False)
    @patch("comparison_engine.time.sleep")
    @patch("comparison_engine.requests.post")
    def test_primary_503_falls_back_to_secondary_model(self, post, sleep):
        post.side_effect = [
            gemini_response(status=503),
            gemini_response(status=503),
            gemini_response("مقارنة بعد الانتقال إلى النموذج الاحتياطي."),
        ]
        response = self.client.post(
            "/api/compare",
            json=self.payload,
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["model"], "gemini-3.1-flash-lite")
        self.assertEqual(post.call_count, 3)
        self.assertEqual(post.call_args_list[0].kwargs["json"]["model"], "gemini-test-primary")
        self.assertEqual(post.call_args_list[2].kwargs["json"]["model"], "gemini-3.1-flash-lite")
        sleep.assert_called_once_with(2)


if __name__ == "__main__":
    unittest.main()
