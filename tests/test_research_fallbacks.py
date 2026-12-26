import os
import unittest
from unittest.mock import Mock, patch

from research_engine import _normalize_semantic_scholar_sources, _search_semantic_scholar_sources
from source_recovery import SourceRecoveryError, enrich_sources_with_recovery


def mock_response(payload, status=200):
    response = Mock()
    response.status_code = status
    response.json.return_value = payload
    response.text = ""
    return response


class SemanticScholarFallbackTests(unittest.TestCase):
    def test_normalizes_paper_metadata_without_treating_it_as_verified_page_content(self):
        sources = _normalize_semantic_scholar_sources({
            "data": [{
                "paperId": "paper-123",
                "title": "دراسة في الرواية الجزائرية",
                "url": "https://www.semanticscholar.org/paper/paper-123",
                "year": 2024,
                "authors": [{"name": "باحث"}],
                "externalIds": {"DOI": "10.1234/example"},
                "citationCount": 12,
                "publicationVenue": {"name": "مجلة الدراسات"},
            }]
        })
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0]["author"], "باحث")
        self.assertEqual(sources[0]["doi"], "10.1234/example")
        self.assertEqual(sources[0]["journal"], "مجلة الدراسات")
        self.assertEqual(sources[0]["citation_count"], 12)
        self.assertNotIn("page_content", sources[0])

    @patch.dict(os.environ, {"SEMANTIC_SCHOLAR_API_KEY": "s2-test"}, clear=False)
    @patch("research_engine.requests.get")
    def test_uses_optional_free_api_key_and_bounded_search(self, get):
        get.return_value = mock_response({"data": []})
        self.assertEqual(_search_semantic_scholar_sources("النقد الأدبي", rows=99), [])
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.kwargs["params"]["limit"], 6)
        self.assertEqual(get.call_args.kwargs["headers"]["x-api-key"], "s2-test")
        self.assertFalse(get.call_args.kwargs["allow_redirects"])


class FirecrawlFallbackTests(unittest.TestCase):
    @patch.dict(os.environ, {"FIRECRAWL_API_KEY": "fc-test"}, clear=False)
    @patch("source_recovery.requests.post")
    @patch("source_recovery._extract_pages")
    def test_firecrawl_reads_source_when_tavily_extraction_is_unavailable(self, extract_pages, post):
        def tavily_extract(urls, _api_key):
            if not urls:
                return {}
            raise SourceRecoveryError("Tavily quota exhausted", 429)

        extract_pages.side_effect = tavily_extract
        post.return_value = mock_response({
            "success": True,
            "data": {"markdown": "محتوى الدراسة المستخرج عبر Firecrawl. " * 12},
        })
        result = enrich_sources_with_recovery([{
            "title": "دراسة أدبية",
            "url": "https://journal.example/paper",
            "author": "",
            "published_date": "",
        }], "tvly-test")
        self.assertEqual(result[0]["page_status"], "accessible")
        self.assertEqual(result[0]["page_provider"], "firecrawl")
        self.assertIn("Firecrawl", result[0]["verification_note"])
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.args[0], "https://api.firecrawl.dev/v2/scrape")
        self.assertFalse(post.call_args.kwargs["allow_redirects"])

    @patch.dict(os.environ, {"FIRECRAWL_API_KEY": ""}, clear=False)
    @patch("source_recovery.requests.post")
    def test_firecrawl_is_not_called_without_configured_key(self, post):
        from source_recovery import _extract_pages_firecrawl
        self.assertEqual(_extract_pages_firecrawl(["https://journal.example/paper"]), {})
        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
