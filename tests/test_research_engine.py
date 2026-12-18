import unittest
from unittest.mock import Mock, patch

from research_engine import (
    LiteraryResearchError,
    parse_interaction,
    run_literary_research,
)


class ResearchParsingTests(unittest.TestCase):
    def test_extracts_search_answer_citations_and_queries(self):
        payload = {
            "steps": [
                {"type": "google_search_call", "arguments": {"queries": ["new Arabic novels 2026"]}},
                {"type": "model_output", "content": [{
                    "type": "text",
                    "text": "صدرت رواية جديدة وفق المصدر.",
                    "annotations": [{
                        "type": "url_citation",
                        "url": "https://publisher.example/books/new-novel",
                        "title": "دار النشر",
                        "start_index": 0,
                        "end_index": 20,
                    }],
                }]},
            ]
        }
        result = parse_interaction(payload)
        self.assertEqual(result["answer"], "صدرت رواية جديدة وفق المصدر.")
        self.assertTrue(result["searched"])
        self.assertEqual(result["search_queries"], ["new Arabic novels 2026"])
        self.assertEqual(result["sources"][0]["title"], "دار النشر")

    def test_rejects_response_without_actual_search(self):
        with self.assertRaises(LiteraryResearchError) as caught:
            parse_interaction({"steps": [{"type": "model_output", "content": [{"type": "text", "text": "معلومة عامة"}]}]})
        self.assertEqual(caught.exception.status_code, 503)

    def test_rejects_out_of_scope_marker(self):
        with self.assertRaises(LiteraryResearchError) as caught:
            parse_interaction({"steps": [{"type": "model_output", "content": [{"type": "text", "text": "LITERARY_SCOPE_OUT"}]}]})
        self.assertEqual(caught.exception.status_code, 422)

    def test_ignores_unsafe_citation_urls(self):
        result = parse_interaction({
            "steps": [
                {"type": "google_search_call", "arguments": {"queries": ["x"]}},
                {"type": "model_output", "content": [{
                    "type": "text", "text": "نتيجة",
                    "annotations": [
                        {"type": "url_citation", "url": "http://bad.example", "title": "bad"},
                        {"type": "url_citation", "url": "https://good.example/source", "title": "good"},
                    ],
                }]},
            ]
        })
        self.assertEqual([item["title"] for item in result["sources"]], ["good"])


class ResearchRequestTests(unittest.TestCase):
    @patch("research_engine.requests.post")
    def test_uses_google_search_tool_and_does_not_store(self, post):
        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            "steps": [
                {"type": "google_search_call", "arguments": {"queries": ["literary query"]}},
                {"type": "model_output", "content": [{"type": "text", "text": "نتيجة موثقة", "annotations": [{"type": "url_citation", "url": "https://source.example/research", "title": "مصدر"}]}]},
            ]
        }
        post.return_value = response
        result = run_literary_research("آخر الإصدارات الروائية العربية", "test-key", "gemini-3.5-flash-lite")
        self.assertTrue(result["searched"])
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["tools"], [{"type": "google_search"}])
        self.assertFalse(payload["store"])
        self.assertEqual(payload["model"], "gemini-3.5-flash-lite")

    @patch("research_engine.requests.post")
    def test_default_25_model_uses_free_grounding_and_parses_sources(self, post):
        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            "candidates": [{
                "content": {"parts": [{"text": "بحث حي موثق"}]},
                "groundingMetadata": {
                    "webSearchQueries": ["أحدث الروايات الجزائرية"],
                    "groundingChunks": [{"web": {"uri": "https://publisher.example/title", "title": "دار نشر"}}],
                },
            }]
        }
        post.return_value = response
        result = run_literary_research("أحدث الروايات الجزائرية", "test-key")
        self.assertTrue(result["searched"])
        self.assertEqual(result["sources"][0]["title"], "دار نشر")
        self.assertIn("/models/gemini-2.5-flash-lite:generateContent", post.call_args.args[0])
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["tools"], [{"google_search_retrieval": {}}])

    def test_rejects_generate_content_without_grounding(self):
        from research_engine import _parse_generate_content
        with self.assertRaises(LiteraryResearchError) as caught:
            _parse_generate_content({"candidates": [{
                "content": {"parts": [{"text": "معلومة من الذاكرة"}]},
                "groundingMetadata": {},
            }]})
        self.assertEqual(caught.exception.status_code, 503)

    def test_validates_query_before_call(self):
        with self.assertRaises(LiteraryResearchError) as caught:
            run_literary_research("x", "test-key")
        self.assertEqual(caught.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
