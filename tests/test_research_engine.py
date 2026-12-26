import os
import unittest
from unittest.mock import Mock, patch

from research_engine import (
    LiteraryResearchError,
    _normalize_tavily_sources,
    _source_relevance_score,
    run_literary_research,
)


def gemini_response(text):
    response = Mock()
    response.status_code = 200
    response.json.return_value = {
        "steps": [{
            "type": "model_output",
            "content": [{"type": "text", "text": text}],
        }]
    }
    return response


def tavily_response(results=None, status=200):
    response = Mock()
    response.status_code = status
    response.json.return_value = {
        "results": results if results is not None else [{
            "title": "دراسة أدبية",
            "url": "https://journal.example/article",
            "content": "مقتطف موثوق من الدراسة الأدبية.",
            "published_date": "2026-12-10",
            "author": "باحث أكاديمي",
        }]
    }
    response.text = ""
    return response


def extract_response(results=None):
    response = Mock()
    response.status_code = 200
    response.json.return_value = {
        "results": results if results is not None else [{
            "url": "https://journal.example/article",
            "raw_content": "نص الصفحة الأصلية المستخرج من الناشر. " * 20,
        }],
        "failed_results": [],
    }
    response.text = ""
    return response


class MultiProviderFallbackTests(unittest.TestCase):
    @patch.dict(os.environ, {"GROQ_API_KEY": "groq-test", "OPENROUTER_API_KEY": ""}, clear=False)
    @patch("research_engine.requests.post")
    def test_gemini_quota_falls_back_to_groq(self, post):
        from research_engine import _call_gemini

        quota = Mock()
        quota.status_code = 429
        quota.json.return_value = {"error": {"message": "quota"}}
        groq = Mock()
        groq.status_code = 200
        groq.json.return_value = {"choices": [{"message": {"content": "تحليل احتياطي"}}]}
        post.side_effect = [quota, groq]

        result = _call_gemini("gemini-test", "gemini-3.5-flash-lite", "system", "input")
        self.assertEqual(result, "تحليل احتياطي")
        self.assertEqual(post.call_count, 2)
        self.assertEqual(post.call_args_list[1].args[0], "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(post.call_args_list[1].kwargs["headers"]["Authorization"], "Bearer groq-test")

    @patch.dict(os.environ, {
        "GROQ_API_KEY": "groq-test",
        "OPENROUTER_API_KEY": "router-test",
        "OPENROUTER_MODEL": "openrouter/free",
    }, clear=False)
    @patch("research_engine.requests.post")
    def test_router_uses_openrouter_free_only_after_groq_is_unavailable(self, post):
        from research_engine import _call_gemini

        def failed(status):
            response = Mock()
            response.status_code = status
            response.json.return_value = {"error": {"message": "unavailable"}}
            return response

        router = Mock()
        router.status_code = 200
        router.json.return_value = {"choices": [{"message": {"content": "تحليل مجاني"}}]}
        post.side_effect = [failed(429), failed(503), router]

        result = _call_gemini("gemini-test", "gemini-3.5-flash-lite", "system", "input")
        self.assertEqual(result, "تحليل مجاني")
        self.assertEqual(post.call_count, 3)
        self.assertEqual(post.call_args_list[2].args[0], "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(post.call_args_list[2].kwargs["json"]["model"], "openrouter/free")

    @patch.dict(os.environ, {
        "GROQ_API_KEY": "",
        "OPENROUTER_API_KEY": "router-test",
        "OPENROUTER_MODEL": "some-provider/paid-model",
    }, clear=False)
    @patch("research_engine.requests.post")
    def test_openrouter_paid_model_is_never_called(self, post):
        from research_engine import _call_gemini

        quota = Mock()
        quota.status_code = 429
        quota.json.return_value = {"error": {"message": "quota"}}
        post.return_value = quota

        with self.assertRaises(LiteraryResearchError) as caught:
            _call_gemini("gemini-test", "gemini-3.5-flash-lite", "system", "input")
        self.assertEqual(caught.exception.status_code, 429)
        self.assertEqual(post.call_count, 1)


    @patch.dict(os.environ, {
        "GROQ_API_KEY": "groq-test",
        "OPENROUTER_API_KEY": "router-test",
        "OPENROUTER_MODEL": "openrouter/free",
        "CLOUDFLARE_API_TOKEN": "cf-test",
        "CLOUDFLARE_ACCOUNT_ID": "account-test",
        "CLOUDFLARE_MODEL": "@cf/zai-org/glm-4.7-flash",
    }, clear=False)
    @patch("research_engine.requests.post")
    def test_cloudflare_is_last_free_fallback_after_groq_and_openrouter(self, post):
        from research_engine import _call_gemini

        def failed(status):
            response = Mock()
            response.status_code = status
            response.json.return_value = {"error": {"message": "unavailable"}}
            response.text = ""
            return response

        cloudflare = Mock()
        cloudflare.status_code = 200
        cloudflare.json.return_value = {
            "choices": [{"message": {"content": "تحليل عبر Cloudflare"}}]
        }
        post.side_effect = [failed(429), failed(503), failed(429), cloudflare]

        result = _call_gemini("gemini-test", "gemini-3.5-flash-lite", "system", "input")
        self.assertEqual(result, "تحليل عبر Cloudflare")
        self.assertEqual(post.call_count, 4)
        call = post.call_args_list[3]
        self.assertEqual(
            call.args[0],
            "https://api.cloudflare.com/client/v4/accounts/account-test/ai/v1/chat/completions",
        )
        self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer cf-test")
        self.assertEqual(call.kwargs["json"]["model"], "@cf/zai-org/glm-4.7-flash")
        self.assertEqual(call.kwargs["json"]["options"], {"rejectIfBusy": True})

    @patch.dict(os.environ, {
        "GROQ_API_KEY": "",
        "OPENROUTER_API_KEY": "",
        "CLOUDFLARE_API_TOKEN": "cf-test",
        "CLOUDFLARE_ACCOUNT_ID": "account-test",
        "CLOUDFLARE_MODEL": "@cf/zai-org/glm-5.3-flash",
    }, clear=False)
    @patch("research_engine.requests.post")
    def test_cloudflare_paid_or_restricted_model_is_never_called(self, post):
        from research_engine import _call_gemini

        quota = Mock()
        quota.status_code = 429
        quota.json.return_value = {"error": {"message": "quota"}}
        post.return_value = quota

        with self.assertRaises(LiteraryResearchError):
            _call_gemini("gemini-test", "gemini-3.5-flash-lite", "system", "input")
        self.assertEqual(post.call_count, 1)

    @patch.dict(os.environ, {
        "GROQ_API_KEY": "",
        "OPENROUTER_API_KEY": "",
        "CLOUDFLARE_API_TOKEN": "cf-test",
        "CLOUDFLARE_ACCOUNT_ID": "",
    }, clear=False)
    @patch("research_engine.requests.post")
    def test_cloudflare_is_skipped_until_both_credentials_are_configured(self, post):
        from research_engine import _call_gemini

        quota = Mock()
        quota.status_code = 429
        quota.json.return_value = {"error": {"message": "quota"}}
        post.return_value = quota

        with self.assertRaises(LiteraryResearchError):
            _call_gemini("gemini-test", "gemini-3.5-flash-lite", "system", "input")
        self.assertEqual(post.call_count, 1)


class RelevanceMatchingTests(unittest.TestCase):
    def test_arabic_joined_words_in_titles_are_still_matched(self):
        score = _source_relevance_score(
            "تحولات الرواية الجزائرية المعاصرة",
            {"title": "منطق السرد فيالروايةالجزائريةالمعاصرة", "content": ""},
        )
        self.assertGreater(score, 0)

    def test_short_substrings_do_not_create_false_relevance(self):
        score = _source_relevance_score(
            "فن",
            {"title": "الفلسفة المعاصرة", "content": ""},
        )
        self.assertEqual(score, 0)


class TavilyParsingTests(unittest.TestCase):
    def test_normalizes_sources_and_rejects_unsafe_or_duplicate_urls(self):
        result = _normalize_tavily_sources({"results": [
            {"title": "مصدر آمن", "url": "https://safe.example/a", "content": "نص"},
            {"title": "مكرر", "url": "https://safe.example/a", "content": "نص آخر"},
            {"title": "غير آمن", "url": "http://unsafe.example/a", "content": "نص"},
            {"title": "بلا محتوى", "url": "https://empty.example/a", "content": ""},
        ]})
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["title"], "مصدر آمن")
        self.assertEqual(result[0]["domain"], "safe.example")
        self.assertEqual(result[0]["author"], "")
        self.assertEqual(result[0]["source_type"], "موقع ويب؛ لم تُتحقق صفته الأكاديمية")

    def test_extracts_valid_doi_and_isbn_without_inventing_missing_fields(self):
        from research_engine import _extract_bibliographic_metadata

        metadata = _extract_bibliographic_metadata({
            "title": "بحث في السرد",
            "url": "https://doi.org/10.1234/example.2026",
            "content": "ISBN 978-0-306-40615-7",
        })
        self.assertEqual(metadata["doi"], "10.1234/example.2026")
        self.assertEqual(metadata["isbn"], "9780306406157")
        self.assertEqual(metadata["publisher"], "")
        self.assertEqual(metadata["journal"], "")
        self.assertIn("لم تُستنتج", metadata["bibliographic_basis"])

    def test_rejects_invalid_doi_and_isbn_identifiers(self):
        from research_engine import _extract_bibliographic_metadata

        metadata = _extract_bibliographic_metadata({
            "url": "https://example.org/item",
            "content": "DOI 10.12/weak ISBN 978-0-306-40615-8",
        })
        self.assertEqual(metadata["doi"], "")
        self.assertEqual(metadata["isbn"], "")

    def test_preserves_explicit_bibliographic_fields_only(self):
        from research_engine import _extract_bibliographic_metadata

        metadata = _extract_bibliographic_metadata({
            "title": "مقالة",
            "content": "مجلة الآداب، المجلد 2، العدد 1",
            "journal": "مجلة الدراسات الأدبية",
            "volume": "12",            "issue": "3",
            "pages": "44-61",
            "institution": "جامعة الجزائر",
        })
        self.assertEqual(metadata["journal"], "مجلة الدراسات الأدبية")
        self.assertEqual(metadata["volume"], "12")
        self.assertEqual(metadata["issue"], "3")
        self.assertEqual(metadata["pages"], "44-61")
        self.assertEqual(metadata["institution"], "جامعة الجزائر")
        self.assertEqual(metadata["publisher"], "")

    def test_literary_document_classifier_identifies_thesis_from_explicit_text(self):
        from research_engine import _classify_literary_document

        result = _classify_literary_document({
            "title": "أثر الصورة في الرواية الجزائرية",
            "page_content": "رسالة ماجستير مقدمة لنيل شهادة الدكتوراه...",
            "domain": "repository.example",
        })
        self.assertEqual(result["document_type"], "رسالة جامعية أو أطروحة محتملة")
        self.assertIn("لا يثبت التحكيم", result["document_type_basis"])

    def test_literary_document_classifier_distinguishes_journal_article_and_book(self):
        from research_engine import _classify_literary_document

        article = _classify_literary_document({
            "title": "تحولات السرد",
            "page_content": "المجلة العلمية، المجلد 12، العدد 2، ISSN 1234",
        })
        book = _classify_literary_document({
            "title": "مدخل إلى النقد الأدبي",
            "page_content": "ISBN 9780000000000، دار النشر، الطبعة الثانية",
        })
        self.assertEqual(article["document_type"], "مقالة في دورية أو مجلة محتملة")
        self.assertEqual(book["document_type"], "كتاب أو فصل من كتاب محتمل")

    def test_literary_document_classifier_does_not_infer_document_type_from_unknown_site(self):
        from research_engine import _classify_literary_document

        result = _classify_literary_document({
            "title": "مادة أدبية",
            "content": "نص عام عن الأدب دون بيانات ببليوغرافية",
            "domain": "literature.example",
        })
        self.assertEqual(result["document_type"], "نوع المادة غير محسوم")

    def test_source_classification_uses_exact_domain_labels_and_avoids_quality_claims(self):
        from research_engine import _classify_source_domain

        self.assertEqual(
            _classify_source_domain("journal.edu"),
            "نطاق تعليمي محتمل؛ لا يثبت التحكيم العلمي",
        )
        self.assertEqual(
            _classify_source_domain("dept.university.ac.uk"),
            "نطاق تعليمي محتمل؛ لا يثبت التحكيم العلمي",
        )
        self.assertEqual(
            _classify_source_domain("archive.asjp.cerist.dz"),
            "منصة نشر أو مستودع محتمل؛ يلزم التحقق من الجهة والوثيقة",
        )
        self.assertEqual(
            _classify_source_domain("university-news.example"),
            "موقع ويب؛ لم تُتحقق صفته الأكاديمية",
        )
        self.assertEqual(
            _classify_source_domain("repository-project.example"),
            "موقع ويب؛ لم تُتحقق صفته الأكاديمية",
        )
        self.assertEqual(
            _classify_source_domain("ministry.gov.example"),
            "نطاق حكومي محتمل؛ لا يثبت الصفة الأكاديمية",
        )

    def test_non_object_payload_is_ignored_safely(self):
        self.assertEqual(_normalize_tavily_sources([]), [])
        self.assertEqual(_normalize_tavily_sources(None), [])

    def test_rejects_malformed_results_collection(self):
        for malformed in (None, "unexpected", {"item": "not-a-list"}, 7):
            with self.subTest(results=malformed):
                self.assertEqual(_normalize_tavily_sources({"results": malformed}), [])

    def test_rejects_non_string_search_content(self):
        result = _normalize_tavily_sources({"results": [
            {"title": "قائمة وليست نصاً", "url": "https://bad.example/list", "content": ["word", "word"]},
            {"title": "كائن وليس نصاً", "url": "https://bad.example/object", "content": {"text": "paragraph"}},
            {"title": "مصدر نصي", "url": "https://good.example/paper", "content": "محتوى نصي صالح."},
        ]})
        self.assertEqual([item["title"] for item in result], ["مصدر نصي"])

    def test_rejects_nonpublic_hosts_and_ip_literals(self):
        result = _normalize_tavily_sources({"results": [
            {"title": "loopback", "url": "https://127.0.0.1/private", "content": "text"},
            {"title": "private", "url": "https://192.168.1.5/paper", "content": "text"},
            {"title": "local name", "url": "https://service.internal/paper", "content": "text"},
            {"title": "public", "url": "https://journal.example/paper", "content": "text"},
        ]})
        self.assertEqual([item["title"] for item in result], ["public"])


    def test_collapses_tracking_and_fragment_variants_of_same_source(self):
        result = _normalize_tavily_sources({"results": [
            {
                "title": "المصدر الأصلي",
                "url": "https://www.journal.example/paper/?utm_source=mail&id=7#section",
                "content": "المحتوى الأول",
            },
            {
                "title": "نسخة مكررة",
                "url": "https://journal.example/paper?id=7&fbclid=tracking",
                "content": "محتوى مكرر",
            },
        ]})
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["title"], "المصدر الأصلي")

    def test_preserves_distinct_semantic_query_parameters(self):
        result = _normalize_tavily_sources({"results": [
            {
                "title": "العدد الأول",
                "url": "https://journal.example/archive?issue=1",
                "content": "محتوى",
            },
            {
                "title": "العدد الثاني",
                "url": "https://journal.example/archive?issue=2",
                "content": "محتوى",
            },
        ]})
        self.assertEqual(len(result), 2)



    def test_philosophy_search_expansion_seeks_primary_texts_as_well_as_scholarship(self):
        from research_engine import _expand_literary_search_query

        expanded = _expand_literary_search_query("الحب في فلسفة أفلاطون")
        self.assertIn("النصوص", expanded)
        self.assertIn("primary", expanded)
        self.assertIn("philosophical", expanded)



class AcademicIndexTests(unittest.TestCase):
    def test_crossref_normalization_preserves_explicit_metadata_only(self):
        from research_engine import _normalize_crossref_sources
        result = _normalize_crossref_sources({"message": {"items": [{
            "title": ["دراسة في السرد العربي"],
            "DOI": "10.1234/example.2026",
            "URL": "https://doi.org/10.1234/example.2026",
            "author": [{"given": "ليلى", "family": "باحث"}],
            "published-print": {"date-parts": [[2024, 3]]},
            "container-title": ["مجلة الدراسات الأدبية"],
            "publisher": "دار أكاديمية", "volume": "12", "issue": "2",
            "page": "20-39", "type": "journal-article",
        }]}})
        self.assertEqual(len(result), 1)
        item = result[0]
        self.assertEqual(item["source_provider"], "crossref")
        self.assertEqual(item["author"], "ليلى باحث")
        self.assertEqual(item["published_date"], "2024")
        self.assertEqual(item["journal"], "مجلة الدراسات الأدبية")
        self.assertEqual(item["doi"], "10.1234/example.2026")
        self.assertEqual(item["publisher"], "دار أكاديمية")
        self.assertIn("لا يثبت التحكيم", item["source_type"])

    def test_crossref_rejects_unsafe_and_duplicate_urls(self):
        from research_engine import _normalize_crossref_sources
        items = [
            {"title": ["آمن"], "DOI": "10.1/a", "URL": "https://doi.org/10.1/a"},
            {"title": ["مكرر"], "DOI": "10.1/a", "URL": "https://doi.org/10.1/a"},
            {"title": ["غير آمن"], "URL": "http://publisher.example/paper"},
        ]
        result = _normalize_crossref_sources({"message": {"items": items}})
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["title"], "آمن")

    @patch("research_engine.requests.get")
    def test_crossref_search_is_bounded_and_fail_soft(self, get):
        from research_engine import _search_crossref_sources
        response = Mock()
        response.status_code = 503
        response.json.return_value = {}
        get.return_value = response
        self.assertEqual(_search_crossref_sources("بحث أدبي", rows=99), [])
        self.assertEqual(get.call_args.kwargs["params"]["rows"], 8)
        self.assertEqual(get.call_args.kwargs["timeout"], 12)

    @patch.dict(os.environ, {"OPENALEX_API_KEY": ""}, clear=False)
    @patch("research_engine.requests.get")
    def test_openalex_is_skipped_without_configured_key(self, get):
        from research_engine import _search_openalex_sources
        self.assertEqual(_search_openalex_sources("الفلسفة"), [])
        get.assert_not_called()

    def test_merge_deduplicates_sources_by_canonical_url(self):
        from research_engine import _merge_research_sources
        merged = _merge_research_sources(
            [{"title": "نتيجة ويب", "url": "https://doi.org/10.1234/a", "content": "مقتطف"}],
            [{"title": "نتيجة فهرسة", "url": "https://doi.org/10.1234/a", "doi": "10.1234/a"}],
        )
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["title"], "نتيجة ويب")
        self.assertEqual(merged[0]["doi"], "10.1234/a")


class LiteraryResearchTests(unittest.TestCase):
    @patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"}, clear=False)
    @patch("research_engine.requests.post")
    def test_searches_with_tavily_then_uses_gemini_for_analysis(self, post):
        post.side_effect = [
            tavily_response(),
            extract_response(),
            gemini_response("توضح الدراسة [1] أن البنية السردية..."),
        ]

        result = run_literary_research(
            "دراسات حديثة حول الرواية الجزائرية",
            "gemini-test",
            "gemini-3.5-flash-lite",
        )

        self.assertTrue(result["searched"])
        self.assertIn("[1]", result["answer"])
        self.assertEqual(result["sources"][0]["title"], "دراسة أدبية")
        self.assertEqual(result["sources"][0]["published_date"], "2026-12-10")
        self.assertEqual(result["sources"][0]["author"], "باحث أكاديمي")
        self.assertEqual(result["sources"][0]["domain"], "journal.example")
        self.assertEqual(result["sources"][0]["page_status"], "accessible")
        self.assertEqual(result["sources"][0]["citation_number"], 1)
        self.assertIn("evidence_role", result["sources"][0])
        self.assertIn("peer_review_status", result["sources"][0])
        self.assertIn("attribution_status", result["sources"][0])
        self.assertTrue(result["retrieved_at"])
        self.assertEqual(post.call_count, 3)

        tavily_call = post.call_args_list[0]
        extract_call = post.call_args_list[1]
        analysis_payload = post.call_args_list[2].kwargs["json"]

        self.assertEqual(tavily_call.args[0], "https://api.tavily.com/search")
        self.assertEqual(tavily_call.kwargs["headers"]["Authorization"], "Bearer tvly-test")
        self.assertEqual(tavily_call.kwargs["json"]["max_results"], 6)
        self.assertTrue(tavily_call.kwargs["json"]["include_published_date"])
        self.assertEqual(extract_call.args[0], "https://api.tavily.com/extract")
        self.assertNotIn("tools", analysis_payload)
        self.assertFalse(analysis_payload["store"])
        self.assertIn("https://journal.example/article", analysis_payload["input"])
        self.assertIn("نص الصفحة الأصلية المستخرج", analysis_payload["input"])

    @patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"}, clear=False)
    @patch("research_engine.requests.post")
    def test_deep_mode_uses_advanced_search_and_more_results(self, post):
        from research_engine import _CACHE
        _CACHE.clear()
        post.side_effect = [
            tavily_response(),
            tavily_response(),
            extract_response(),
            gemini_response("تثبت المادة المقروءة ذلك [1]."),
        ]

        result = run_literary_research(
            "دراسات نقدية حول الرواية الجزائرية",
            "gemini-test",
            "gemini-3.5-flash-lite",
            depth="deep",
        )

        self.assertEqual(result["research_depth"], "deep")
        self.assertEqual(len(result["search_queries"]), 2)
        self.assertEqual(post.call_args_list[0].kwargs["json"]["search_depth"], "advanced")
        self.assertEqual(post.call_args_list[0].kwargs["json"]["max_results"], 10)
        self.assertEqual(post.call_args_list[1].kwargs["json"]["search_depth"], "advanced")
        self.assertEqual(post.call_args_list[1].kwargs["json"]["max_results"], 6)


    @patch("research_engine.time.sleep")
    @patch("research_engine.requests.post")
    def test_gemini_503_is_retried_then_succeeds(self, post, sleep):
        overloaded = gemini_response("busy")
        overloaded.status_code = 503
        post.side_effect = [overloaded, gemini_response("IN_SCOPE")]
        from research_engine import _call_gemini

        result = _call_gemini("gemini-test", "gemini-3.5-flash-lite", "system", "input", max_tokens=20)
        self.assertEqual(result, "IN_SCOPE")
        self.assertEqual(post.call_count, 2)
        sleep.assert_called_once_with(2)

    @patch("research_engine.time.sleep")
    @patch("research_engine.requests.post")
    def test_gemini_503_after_retries_returns_clear_temporary_error(self, post, sleep):
        overloaded = gemini_response("busy")
        overloaded.status_code = 503
        post.side_effect = [overloaded, overloaded, overloaded]
        from research_engine import _call_gemini

        with self.assertRaises(LiteraryResearchError) as caught:
            _call_gemini("gemini-test", "gemini-3.5-flash-lite", "system", "input", max_tokens=20)
        self.assertEqual(caught.exception.status_code, 503)
        self.assertIn("مشغول مؤقتاً", str(caught.exception))
        self.assertEqual(post.call_count, 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [2, 4])

    @patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"}, clear=False)
    @patch("research_engine.requests.post")
    def test_out_of_scope_question_is_rejected_before_web_search(self, post):
        with self.assertRaises(LiteraryResearchError) as caught:
            run_literary_research("ما نتيجة مباراة كرة القدم؟", "gemini-test")
        self.assertEqual(caught.exception.status_code, 422)
        post.assert_not_called()

    @patch.dict(os.environ, {}, clear=True)
    @patch("research_engine.requests.post")
    def test_missing_tavily_key_returns_clear_configuration_error(self, post):
        with self.assertRaises(LiteraryResearchError) as caught:
            run_literary_research("آخر الإصدارات الروائية", "gemini-test")
        self.assertEqual(caught.exception.status_code, 503)
        self.assertIn("TAVILY_API_KEY", str(caught.exception))
        post.assert_not_called()

    @patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"}, clear=False)
    @patch("research_engine.requests.post")    def test_tavily_quota_error_does_not_fall_back_to_google_search(self, post):
        quota = tavily_response(status=429)
        quota.json.return_value = {"detail": "monthly limit reached"}
        post.side_effect = [quota]

        with self.assertRaises(LiteraryResearchError) as caught:
            run_literary_research("تحليل نقدي للرواية الجزائرية", "gemini-test")
        self.assertEqual(caught.exception.status_code, 429)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args_list[0].args[0], "https://api.tavily.com/search")

    @patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"}, clear=False)
    @patch("research_engine.requests.post")
    def test_refuses_to_generate_answer_without_verified_sources(self, post):
        post.side_effect = [
            tavily_response(results=[
                {"title": "مصدر غير آمن", "url": "http://bad.example", "content": "محتوى"}
            ]),
        ]
        with self.assertRaises(LiteraryResearchError) as caught:
            run_literary_research("بحث في النقد الأدبي العربي", "gemini-test")
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(post.call_count, 1)

    def test_literary_search_expansion_adds_domain_vocabulary_without_replacing_question(self):
        from research_engine import _expand_literary_search_query

        query = "دراسات حول الرواية الجزائرية المعاصرة"
        expanded = _expand_literary_search_query(query)
        self.assertTrue(expanded.startswith(query + " "))
        self.assertIn("رواية", expanded)
        self.assertIn("novel", expanded)
        self.assertIn("narrative", expanded)

    def test_poetry_search_expansion_includes_poetry_bibliographic_terms(self):
        from research_engine import _expand_literary_search_query

        expanded = _expand_literary_search_query("الشعر الجزائري الحديث")
        self.assertIn("دواوين", expanded)
        self.assertIn("poetry", expanded)
        self.assertIn("poems", expanded)

    def test_general_literary_query_gets_bilingual_academic_discovery_terms(self):
        from research_engine import _expand_literary_search_query

        expanded = _expand_literary_search_query("الأدب الأندلسي")
        self.assertIn("literature", expanded)
        self.assertIn("scholarly", expanded)

    def test_cache_key_normalizes_arabic_diacritics_and_alef_variants(self):
        from research_engine import _cache_key

        self.assertEqual(
            _cache_key("أَلا، يا صَبا نَجْدٍ"),
            _cache_key("الا يا صبا نجد"),
        )
        self.assertNotEqual(
            _cache_key("نقد الرواية الجزائرية"),
            _cache_key("نقد الرواية المصرية"),
        )

    @patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"}, clear=False)
    @patch("research_engine.requests.post")
    def test_repeated_query_uses_cache_without_provider_calls(self, post):
        from research_engine import _CACHE
        _CACHE.clear()
        post.side_effect = [tavily_response(), extract_response(), gemini_response("تقرير محفوظ [1]")]
        first = run_literary_research("تحليل أدبي للرواية الجزائرية", "gemini-test")
        self.assertFalse(first["cached"])
        post.reset_mock()
        second = run_literary_research("تحليل أدبي للرواية الجزائرية", "gemini-test")
        self.assertTrue(second["cached"])
        self.assertEqual(second["answer"], first["answer"])
        self.assertEqual(second["retrieved_at"], first["retrieved_at"])
        self.assertEqual(second["research_depth"], first["research_depth"])
        post.assert_not_called()

    @patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"}, clear=False)
    @patch("research_engine.requests.post")
    def test_balanced_and_deep_queries_do_not_share_cached_results(self, post):
        from research_engine import _CACHE

        _CACHE.clear()
        post.side_effect = [
            tavily_response(), extract_response(), gemini_response("تقرير متوازن [1]"),
            tavily_response(), tavily_response(), extract_response(),
            gemini_response("تقرير معمق [1]"),
        ]

        balanced = run_literary_research(
            "تحليل أدبي للرواية الجزائرية", "gemini-test", depth="balanced"
        )
        self.assertFalse(balanced["cached"])
        self.assertEqual(balanced["research_depth"], "balanced")
        self.assertEqual(post.call_args_list[0].kwargs["json"]["search_depth"], "basic")

        post.reset_mock()
        deep = run_literary_research(
            "تحليل أدبي للرواية الجزائرية", "gemini-test", depth="deep"
        )
        self.assertFalse(deep["cached"])
        self.assertEqual(deep["research_depth"], "deep")
        self.assertEqual(post.call_count, 4)
        self.assertEqual(
            [call.kwargs["json"]["search_depth"] for call in post.call_args_list[:2]],
            ["advanced", "advanced"],
        )
        self.assertNotEqual(deep["answer"], balanced["answer"])

    @patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"}, clear=False)
    @patch("research_engine.requests.post")
    def test_changing_analysis_model_does_not_reuse_another_models_cache(self, post):
        from research_engine import _CACHE

        _CACHE.clear()
        post.side_effect = [
            tavily_response(), extract_response(), gemini_response("تقرير النموذج الأول [1]"),
            tavily_response(), extract_response(), gemini_response("تقرير النموذج الثاني [1]"),
        ]

        first = run_literary_research(
            "تحليل أدبي للرواية الجزائرية", "gemini-test", model="model-a"
        )
        self.assertFalse(first["cached"])

        post.reset_mock()
        second = run_literary_research(
            "تحليل أدبي للرواية الجزائرية", "gemini-test", model="model-b"
        )
        self.assertFalse(second["cached"])
        self.assertNotEqual(second["answer"], first["answer"])
        self.assertEqual(post.call_count, 3)

        post.reset_mock()
        repeated = run_literary_research(
            "تحليل أدبي للرواية الجزائرية", "gemini-test", model="model-b"
        )
        self.assertTrue(repeated["cached"])
        self.assertEqual(repeated["answer"], second["answer"])
        post.assert_not_called()

    def test_cached_nested_metadata_is_isolated_from_mutation(self):
        from research_engine import _CACHE, _get_cached_result, _store_cached_result

        _CACHE.clear()
        original = {
            "answer": "نتيجة [1]",
            "sources": [{"title": "مصدر", "metadata": {"tags": ["أدب"]}}],
            "search_queries": ["بحث أدبي"],
            "research_profile": {"labels": ["نقد"]},
            "coverage_summary": {"domains": ["journal.example"]},
            "evidence_graph": {
                "nodes": [{"id": "source:1", "label": "مصدر"}],
                "edges": [{"from": "source:1", "to": "domain:1"}],
            },
            "research_depth": "balanced",
            "retrieved_at": "2026-12-23T00:00:00+00:00",
        }

        _store_cached_result("nested-copy-test", original)
        original["coverage_summary"]["domains"].append("mutated.example")
        original["evidence_graph"]["nodes"][0]["label"] = "تعديل خارجي"

        first_read = _get_cached_result("nested-copy-test")
        self.assertEqual(first_read["coverage_summary"]["domains"], ["journal.example"])
        self.assertEqual(first_read["evidence_graph"]["nodes"][0]["label"], "مصدر")

        first_read["coverage_summary"]["domains"].append("mutated-by-reader.example")
        first_read["evidence_graph"]["edges"].clear()
        first_read["sources"][0]["metadata"]["tags"].append("تعديل")

        second_read = _get_cached_result("nested-copy-test")
        self.assertEqual(second_read["coverage_summary"]["domains"], ["journal.example"])
        self.assertEqual(len(second_read["evidence_graph"]["edges"]), 1)
        self.assertEqual(second_read["sources"][0]["metadata"]["tags"], ["أدب"])

    def test_cache_expires_entries_after_configured_ttl(self):
        from research_engine import _CACHE, _CACHE_TTL, _get_cached_result, _store_cached_result

        _CACHE.clear()
        value = {
            "answer": "نتيجة [1]",
            "sources": [],
            "search_queries": [],
            "research_profile": {},
            "coverage_summary": {},
            "evidence_graph": {},
            "research_depth": "balanced",
            "retrieved_at": "2026-12-23T00:00:00+00:00",
        }
        with patch("research_engine.time.time", return_value=1000):
            _store_cached_result("ttl-test", value)
        with patch("research_engine.time.time", return_value=1000 + _CACHE_TTL - 1):
            self.assertIsNotNone(_get_cached_result("ttl-test"))
        with patch("research_engine.time.time", return_value=1000 + _CACHE_TTL + 1):
            self.assertIsNone(_get_cached_result("ttl-test"))
        self.assertNotIn("ttl-test", _CACHE)

    def test_cache_uses_lru_order_when_capacity_is_reached(self):
        from research_engine import _CACHE, _CACHE_LIMIT, _get_cached_result, _store_cached_result

        _CACHE.clear()
        def value(answer):
            return {
                "answer": answer,
                "sources": [],
                "search_queries": [],
                "research_profile": {},
                "coverage_summary": {},
                "evidence_graph": {},
                "research_depth": "balanced",
                "retrieved_at": "2026-12-23T00:00:00+00:00",
            }

        with patch("research_engine.time.time", return_value=1000):
            for index in range(_CACHE_LIMIT):
                _store_cached_result("lru-" + str(index), value(str(index)))
            self.assertEqual(_get_cached_result("lru-0")["answer"], "0")
            _store_cached_result("lru-new", value("new"))

        self.assertNotIn("lru-1", _CACHE)
        self.assertIn("lru-0", _CACHE)
        self.assertIn("lru-new", _CACHE)
        self.assertEqual(len(_CACHE), _CACHE_LIMIT)

    def test_citation_validation_accepts_arabic_digits(self):
        from research_engine import _validate_citations
        _validate_citations("تؤكد الدراسة [١] ذلك، وتضيف دراسة أخرى [2].", 2)

    def test_citation_validation_rejects_missing_or_unknown_references(self):
        from research_engine import _validate_citations
        with self.assertRaises(LiteraryResearchError):
            _validate_citations("تقرير بلا إحالات.", 2)
        with self.assertRaises(LiteraryResearchError):
            _validate_citations("إحالة غير موجودة [3].", 2)

    def test_citation_validation_accepts_grouped_and_ranged_references(self):
        from research_engine import _validate_citations

        _validate_citations("تستند النتيجة إلى المصادر [1، 2] و[٢؛ 3].", 3)
        _validate_citations("تؤيدها المصادر [1-3].", 3)

    def test_citation_validation_rejects_out_of_range_grouped_and_ranged_references(self):
        from research_engine import _validate_citations

        for answer in ("إحالات [1، 4].", "إحالات [1-4].", "إحالات [3-1].", "إحالات [٠]."):
            with self.subTest(answer=answer):
                with self.assertRaises(LiteraryResearchError):
                    _validate_citations(answer, 3)

    def test_validates_query_before_any_api_call(self):
        with patch("research_engine.requests.post") as post:
            with self.assertRaises(LiteraryResearchError) as caught:
                run_literary_research("x", "gemini-test")
        self.assertEqual(caught.exception.status_code, 400)
        post.assert_not_called()


    def test_domain_diversification_prefers_multiple_publishers_but_keeps_every_result(self):
        from research_engine import _diversify_sources_by_domain