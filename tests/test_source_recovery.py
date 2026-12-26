import unittest
from unittest.mock import Mock, patch

from source_recovery import enrich_sources_with_recovery, SourceRecoveryError, _safe_source_url


def response(payload, status=200):
    item = Mock()
    item.status_code = status
    item.json.return_value = payload
    item.text = ""
    return item


class SourceRecoveryTests(unittest.TestCase):
    @patch("source_recovery.requests.post")
    def test_rejects_non_object_provider_payload(self, post):
        post.return_value = response(["unexpected", "list"])
        with self.assertRaises(SourceRecoveryError) as caught:
            enrich_sources_with_recovery([{
                "title": "دراسة أدبية",
                "url": "https://journal.example/paper",
            }], "tvly-test")
        self.assertIn("بنية بيانات غير متوقعة", str(caught.exception))
        self.assertEqual(post.call_count, 1)

    @patch("source_recovery.requests.post")
    def test_non_list_extract_results_are_treated_as_unavailable(self, post):
        post.return_value = response({"results": {"url": "https://journal.example/paper"}})
        result = enrich_sources_with_recovery([{
            "title": "",
            "url": "https://journal.example/paper",
        }], "tvly-test")
        self.assertEqual(result[0]["page_status"], "unavailable")
        self.assertEqual(result[0]["page_content"], "")
        self.assertEqual(post.call_count, 1)

    @patch("source_recovery.requests.post")
    def test_non_list_recovery_search_results_are_skipped(self, post):
        post.side_effect = [
            response({"results": []}),
            response({"results": {"title": "fake", "url": "https://other.example/paper"}}),
        ]
        result = enrich_sources_with_recovery([{
            "title": "دراسة في الرواية الجزائرية",
            "url": "https://journal.example/paper",
        }], "tvly-test")
        self.assertEqual(result[0]["page_status"], "unavailable")
        self.assertEqual(result[0]["alternate_url"], "")
        self.assertEqual(post.call_count, 2)

    def test_rejects_nonpublic_hosts_and_ip_literals(self):
        for url in (
            "https://127.0.0.1/private",
            "https://10.0.0.8/paper",
            "https://[::1]/paper",
            "https://service.internal/paper",
            "https://host.localhost/paper",
        ):
            with self.subTest(url=url):
                self.assertEqual(_safe_source_url(url), "")
        self.assertEqual(_safe_source_url("https://journal.example/paper"), "https://journal.example/paper")


    @patch("source_recovery.requests.post")
    def test_ignores_non_text_extraction_content(self, post):
        post.return_value = response({
            "results": [{
                "url": "https://journal.example/paper",
                "raw_content": {"unexpected": "object"},
                "content": ["not", "plain", "text"],
            }]
        })
        result = enrich_sources_with_recovery([{
            "title": "",
            "url": "https://journal.example/paper",
            "author": "",
            "published_date": "",
        }], "tvly-test")
        self.assertEqual(result[0]["page_status"], "unavailable")
        self.assertEqual(result[0]["page_content"], "")
        self.assertEqual(post.call_count, 1)

    @patch("source_recovery.requests.post")
    def test_falls_back_to_plain_text_content_when_raw_content_is_not_text(self, post):
        content = "محتوى نصي بديل مستخرج من الصفحة. " * 12
        post.return_value = response({
            "results": [{
                "url": "https://journal.example/paper",
                "raw_content": {"unexpected": "object"},
                "content": content,
            }]
        })
        result = enrich_sources_with_recovery([{
            "title": "دراسة أدبية",
            "url": "https://journal.example/paper",
            "author": "",
            "published_date": "",
        }], "tvly-test")
        self.assertEqual(result[0]["page_status"], "accessible")
        self.assertIn("محتوى نصي بديل", result[0]["page_content"])
        self.assertEqual(post.call_count, 1)

    @patch("source_recovery.requests.post")
    def test_marks_original_page_accessible_when_extract_returns_content(self, post):
        post.return_value = response({
            "results": [{
                "url": "https://journal.example/paper",
                "raw_content": "محتوى الصفحة المستخرج من موقع الناشر. " * 12,
            }]
        })
        sources = [{
            "title": "دراسة في الرواية",
            "url": "https://journal.example/paper",
            "author": "",
            "published_date": "",
        }]

        result = enrich_sources_with_recovery(sources, "tvly-test")

        self.assertEqual(result[0]["page_status"], "accessible")
        self.assertIn("محتوى الصفحة", result[0]["page_content"])
        self.assertEqual(result[0]["alternate_url"], "")
        self.assertEqual(post.call_count, 1)

    @patch("source_recovery.requests.post")
    def test_finds_and_extracts_exact_title_alternative_for_unavailable_page(self, post):
        post.side_effect = [
            response({"results": [], "failed_results": [{"url": "https://dead.example/paper"}]}),
            response({"results": [{
                "title": "دراسة في الرواية الجزائرية الحديثة",
                "url": "https://repository.example/handle/123",
            }]}),
            response({"results": [{
                "url": "https://repository.example/handle/123",
                "raw_content": "النص الكامل لدراسة في الرواية الجزائرية الحديثة وتحليلها النقدي. " * 12,
            }]}),
        ]
        sources = [{
            "title": "دراسة في الرواية الجزائرية الحديثة",
            "url": "https://dead.example/paper",
            "author": "",
            "published_date": "",
        }]

        result = enrich_sources_with_recovery(sources, "tvly-test")

        self.assertEqual(result[0]["page_status"], "recovered_alternative")
        self.assertEqual(result[0]["alternate_url"], "https://repository.example/handle/123")
        self.assertIn("النص الكامل", result[0]["page_content"])
        self.assertEqual(post.call_count, 3)

    @patch("source_recovery.requests.post")
    def test_does_not_accept_different_title_as_alternative(self, post):
        post.side_effect = [
            response({"results": []}),
            response({"results": [{
                "title": "موضوع مختلف تماماً",
                "url": "https://other.example/unrelated",
            }]}),
        ]
        sources = [{
            "title": "دراسة في الرواية الجزائرية الحديثة",
            "url": "https://dead.example/paper",
        }]

        result = enrich_sources_with_recovery(sources, "tvly-test")

        self.assertEqual(result[0]["page_status"], "unavailable")
        self.assertEqual(result[0]["alternate_url"], "")
        self.assertEqual(post.call_count, 2)

    @patch("source_recovery.requests.post")
    def test_does_not_accept_short_partial_title_as_same_work(self, post):
        post.side_effect = [
            response({"results": []}),
            response({"results": [{
                "title": "دراسة في الرواية",
                "url": "https://other.example/short-title",
            }]}),
        ]
        sources = [{
            "title": "دراسة في الرواية الجزائرية الحديثة وتحولات السرد",
            "url": "https://dead.example/paper",
        }]

        result = enrich_sources_with_recovery(sources, "tvly-test")

        self.assertEqual(result[0]["page_status"], "unavailable")
        self.assertEqual(result[0]["alternate_url"], "")

    @patch("source_recovery.requests.post")
    def test_does_not_continue_when_tavily_quota_is_exhausted(self, post):
        post.return_value = response({"detail": "quota exceeded"}, status=429)
        with self.assertRaises(SourceRecoveryError) as caught:
            enrich_sources_with_recovery([{
                "title": "دراسة أدبية",
                "url": "https://journal.example/paper",
            }], "tvly-test")
        self.assertEqual(caught.exception.status_code, 429)
        self.assertEqual(post.call_count, 1)


    @patch("source_recovery.requests.post")
    def test_tries_next_title_match_when_best_candidate_content_is_unrelated(self, post):
        valid_content = "النص الكامل لدراسة في الرواية الجزائرية الحديثة وتحليلها النقدي. " * 12
        post.side_effect = [
            response({"results": []}),
            response({"results": [
                {
                    "title": "دراسة في الرواية الجزائرية الحديثة",
                    "url": "https://mirror.example/unrelated",
                    "content": "محتوى عن موضوع آخر لا يتصل بالدراسة المطلوبة. " * 8,
                },
                {
                    "title": "دراسة في الرواية الجزائرية الحديثة",
                    "url": "https://repository.example/handle/123",
                    "content": "النص الكامل لدراسة في الرواية الجزائرية الحديثة وتحليلها النقدي. " * 8,
                },
            ]}),
            response({"results": [
                {
                    "url": "https://mirror.example/unrelated",
                    "raw_content": "محتوى عن موضوع آخر لا يتصل بالدراسة المطلوبة. " * 15,
                },
                {
                    "url": "https://repository.example/handle/123",
                    "raw_content": valid_content,
                },
            ]}),
        ]
        sources = [{
            "title": "دراسة في الرواية الجزائرية الحديثة",
            "url": "https://dead.example/paper",
            "author": "",
        }]

        result = enrich_sources_with_recovery(sources, "tvly-test")

        self.assertEqual(result[0]["page_status"], "recovered_alternative")
        self.assertEqual(result[0]["alternate_url"], "https://repository.example/handle/123")
        self.assertIn("النص الكامل", result[0]["page_content"])
        self.assertEqual(post.call_count, 3)


    @patch("source_recovery._extract_pages")
    @patch("source_recovery._api_post")
    def test_failed_source_recovery_searches_run_concurrently_with_stable_results(self, api_post, extract_pages):
        from threading import Barrier
        barrier = Barrier(2, timeout=2)
        extract_pages.return_value = {}

        def search(_url, _key, payload):
            barrier.wait()
            title = payload["query"]
            suffix = "one" if "one" in title else "two"
            return {"results": [{
                "title": title,
                "url": "https://repository.example/" + suffix,
                "content": title + " النص الكامل",
            }]}

        api_post.side_effect = search
        result = enrich_sources_with_recovery([
            {"title": "one study", "url": "https://dead.example/one"},
            {"title": "two study", "url": "https://dead.example/two"},
        ], "tvly-test")

        self.assertEqual(len(result), 2)
        self.assertEqual(api_post.call_count, 2)

    @patch.dict("os.environ", {"FIRECRAWL_API_KEY": "fc-test"})
    @patch("source_recovery._extract_pages")
    @patch("source_recovery.requests.post")
    def test_firecrawl_fallback_scrapes_two_pages_concurrently(self, post, extract_pages):
        from threading import Barrier
        barrier = Barrier(2, timeout=2)
        extract_pages.return_value = {}

        def scrape(url, **kwargs):
            barrier.wait()
            result = response({"data": {"markdown": ("محتوى الصفحة المستخرج. " * 12)}})
            return result

        post.side_effect = scrape
        result = enrich_sources_with_recovery([
            {"title": "", "url": "https://journal.example/one"},
            {"title": "", "url": "https://journal.example/two"},
        ], "tvly-test")

        self.assertEqual([item["page_status"] for item in result], ["accessible", "accessible"])
        self.assertEqual([item["page_provider"] for item in result], ["firecrawl", "firecrawl"])
        self.assertEqual(post.call_count, 2)


if __name__ == "__main__":
    unittest.main()
