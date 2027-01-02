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


class RelevanceGateTests(unittest.TestCase):
    def test_removes_zero_match_noise_when_relevant_pages_exist(self):
        from research_engine import _gate_sources_by_relevance

        results = _gate_sources_by_relevance("الرواية الجزائرية المعاصرة", [
            {
                "title": "صفحة لا تتصل بالموضوع",
                "content": "رياضة وتقنية وأخبار عامة",
                "page_content": "محتوى بعيد تماماً عن موضوع آخر.",
                "_relevance_score": 0,
            },
            {
                "title": "تحولات الرواية الجزائرية",
                "content": "دراسة عن السرد الجزائري",
                "page_content": "تتناول هذه الدراسة الرواية الجزائرية وتحولاتها المعاصرة.",
                "_relevance_score": 40,
            },
        ])
        self.assertEqual(len(results), 1)
        self.assertIn("الرواية الجزائرية", results[0]["title"])
        self.assertGreater(results[0]["_relevance_score"], 0)

    def test_keeps_all_candidates_if_lexical_matching_finds_no_terms(self):
        from research_engine import _gate_sources_by_relevance

        sources = [
            {"title": "دراسة متخصصة", "page_content": "مصطلحات نقدية غير مطابقة حرفياً"},
            {"title": "كتاب في النظرية", "page_content": "مادة نظرية ذات صلة محتملة"},
        ]
        results = _gate_sources_by_relevance("تحولات الرواية الجزائرية المعاصرة", sources)
        self.assertEqual(len(results), 2)
        self.assertTrue(all(item["_relevance_score"] == 0 for item in results))

    def test_recovered_page_text_can_rescue_a_relevant_result(self):
        from research_engine import _gate_sources_by_relevance

        results = _gate_sources_by_relevance("الرواية الجزائرية", [{
            "title": "عنوان عام",
            "content": "مقتطف عام",
            "page_content": "بحث أكاديمي حول الرواية الجزائرية وتاريخها.",
            "_relevance_score": 0,
        }])
        self.assertEqual(len(results), 1)
        self.assertGreater(results[0]["_relevance_score"], 0)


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
            "volume": "12",
            "issue": "3",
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
            "title": ["دراسة في السرد العربي"], "DOI": "10.1234/example.2026",
            "URL": "https://doi.org/10.1234/example.2026",
            "author": [{"given": "ليلى", "family": "باحث"}],
            "published-print": {"date-parts": [[2024, 3]]},
            "container-title": ["مجلة الدراسات الأدبية"], "publisher": "دار أكاديمية",
            "volume": "12", "issue": "2", "page": "20-39", "type": "journal-article",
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
        self.assertEqual(get.call_args.kwargs["timeout"], 3)

    @patch.dict(os.environ, {"OPENALEX_API_KEY": ""}, clear=False)
    @patch("research_engine.requests.get")
    def test_openalex_uses_public_free_access_without_configured_key(self, get):
        from research_engine import _search_openalex_sources
        response = Mock()
        response.status_code = 200
        response.json.return_value = {"results": []}
        get.return_value = response
        self.assertEqual(_search_openalex_sources("الفلسفة"), [])
        self.assertNotIn("Authorization", get.call_args.kwargs["headers"])
        self.assertNotIn("api_key", get.call_args.kwargs["params"])

    @patch.dict(os.environ, {"OPENALEX_API_KEY": "free-test-key"}, clear=False)
    @patch("research_engine.requests.get")
    def test_openalex_uses_bearer_auth_and_bounded_search(self, get):
        from research_engine import _search_openalex_sources
        response = Mock()
        response.status_code = 200
        response.json.return_value = {"results": []}
        get.return_value = response
        self.assertEqual(_search_openalex_sources("الفلسفة", rows=99), [])
        self.assertEqual(get.call_args.kwargs["params"]["per-page"], 5)
        self.assertEqual(get.call_args.kwargs["headers"]["Authorization"], "Bearer free-test-key")
        self.assertNotIn("api_key", get.call_args.kwargs["params"])

    def test_scholarly_indexes_are_queried_concurrently(self):
        import threading
        from research_engine import _search_scholarly_index_metadata
        all_started = threading.Barrier(3)

        def crossref(query, rows=6):
            all_started.wait(timeout=2)
            return [{"source_provider": "crossref"}]

        def openalex(query, rows=5):
            all_started.wait(timeout=2)
            return [{"source_provider": "openalex"}]

        def semantic_scholar(query, rows=6):
            all_started.wait(timeout=2)
            return [{"source_provider": "semantic_scholar"}]

        with patch("research_engine._search_crossref_sources", side_effect=crossref), patch(
            "research_engine._search_openalex_sources", side_effect=openalex
        ), patch("research_engine._search_semantic_scholar_sources", side_effect=semantic_scholar):
            crossref_result, openalex_result, semantic_result = _search_scholarly_index_metadata("بحث أدبي")

        self.assertEqual(crossref_result[0]["source_provider"], "crossref")
        self.assertEqual(openalex_result[0]["source_provider"], "openalex")
        self.assertEqual(semantic_result[0]["source_provider"], "semantic_scholar")

    @patch.dict(os.environ, {"CROSSREF_MAILTO": "research@example.org"}, clear=False)
    @patch("research_engine.requests.get")
    def test_crossref_adds_contact_only_when_configured(self, get):
        from research_engine import _search_crossref_sources
        response = Mock()
        response.status_code = 200
        response.json.return_value = {"message": {"items": []}}
        get.return_value = response
        self.assertEqual(_search_crossref_sources("بحث أدبي"), [])
        self.assertEqual(get.call_args.kwargs["params"]["mailto"], "research@example.org")

    def test_merge_deduplicates_sources_by_canonical_url(self):
        from research_engine import _merge_research_sources
        merged = _merge_research_sources(
            [{"title": "نتيجة ويب", "url": "https://doi.org/10.1234/a", "content": "مقتطف"}],
            [{"title": "نتيجة فهرسة", "url": "https://doi.org/10.1234/a", "doi": "10.1234/a"}],
        )
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["title"], "نتيجة ويب")
        self.assertEqual(merged[0]["doi"], "10.1234/a")

    def test_unmatched_index_record_is_not_added_as_unverified_candidate(self):
        from research_engine import _merge_research_sources
        merged = _merge_research_sources(
            [{"title": "مصدر ويب مقروء لاحقاً", "url": "https://publisher.example/a"}],
            [{"title": "دراسة أخرى", "url": "https://doi.org/10.9999/b", "doi": "10.9999/b"}],
        )
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["title"], "مصدر ويب مقروء لاحقاً")

    def test_same_title_with_different_authors_is_not_merged(self):
        from research_engine import _merge_research_sources
        merged = _merge_research_sources(
            [{"title": "مدخل إلى الفلسفة", "author": "أحمد الكاتب",
              "url": "https://publisher.example/a"}],
            [{"title": "مدخل إلى الفلسفة", "author": "محمد الباحث",
              "url": "https://doi.org/10.1234/b", "doi": "10.1234/b",
              "journal": "مجلة أخرى"}],
        )
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0].get("doi", ""), "")

    def test_title_only_match_does_not_attach_unverified_bibliographic_metadata(self):
        from research_engine import _merge_research_sources
        merged = _merge_research_sources(
            [{"title": "دراسة في الأدب العربي",
              "url": "https://publisher.example/a"}],
            [{"title": "دراسة في الأدب العربي",
              "url": "https://doi.org/10.1234/c", "doi": "10.1234/c",
              "journal": "مجلة غير مرتبطة"}],
        )
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0].get("doi", ""), "")
        self.assertEqual(merged[0].get("journal", ""), "")

    def test_index_metadata_matches_by_normalized_title(self):
        from research_engine import _merge_research_sources
        merged = _merge_research_sources(
            [{"title": "دراسة في الأدب العربي", "author": "ليلى باحث",
              "url": "https://publisher.example/a"}],
            [{"title": "دراسة في الأدب العربي", "author": "ليلى باحث",
              "url": "https://doi.org/10.1234/a", "doi": "10.1234/a",
              "journal": "مجلة النقد"}],
        )
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["doi"], "10.1234/a")
        self.assertEqual(merged[0]["journal"], "مجلة النقد")


class LiteraryResearchTests(unittest.TestCase):
    def setUp(self):
        # Integration tests must remain deterministic and must not call live scholarly indexes.
        crossref = patch("research_engine._search_crossref_sources", return_value=[])
        openalex = patch("research_engine._search_openalex_sources", return_value=[])
        semantic_scholar = patch("research_engine._search_semantic_scholar_sources", return_value=[])
        crossref.start()
        openalex.start()
        semantic_scholar.start()
        self.addCleanup(crossref.stop)
        self.addCleanup(openalex.stop)
        self.addCleanup(semantic_scholar.stop)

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
        search_calls = [
            call for call in post.call_args_list
            if call.args and call.args[0] == "https://api.tavily.com/search"
        ]
        self.assertEqual(len(search_calls), 2)
        self.assertTrue(all(call.kwargs["json"]["search_depth"] == "advanced" for call in search_calls))
        self.assertEqual(
            sorted(call.kwargs["json"]["max_results"] for call in search_calls),
            [6, 10],
        )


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
    @patch("research_engine.requests.post")
    def test_tavily_quota_error_does_not_fall_back_to_google_search(self, post):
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

        sources = [
            {"id": "a1", "domain": "same.example"},
            {"id": "a2", "domain": "same.example"},
            {"id": "a3", "domain": "same.example"},
            {"id": "b1", "domain": "other.example"},
            {"id": "c1", "domain": "third.example"},
        ]
        result = _diversify_sources_by_domain(sources, max_per_domain=2)
        self.assertEqual([item["id"] for item in result[:4]], ["a1", "a2", "b1", "c1"])
        self.assertEqual({item["id"] for item in result}, {item["id"] for item in sources})
        self.assertEqual(len(result), len(sources))

    def test_domain_diversification_is_stable_and_does_not_merge_unknown_domains(self):
        from research_engine import _diversify_sources_by_domain

        sources = [
            {"id": "one", "domain": ""},
            {"id": "two", "domain": ""},
            {"id": "three", "domain": "same.example"},
            {"id": "four", "domain": "same.example"},
            {"id": "five", "domain": "same.example"},
        ]
        result = _diversify_sources_by_domain(sources)
        self.assertEqual([item["id"] for item in result], ["one", "two", "three", "four", "five"])

    def test_ranks_sources_by_query_relevance_without_changing_source_order_on_ties(self):
        from research_engine import _rank_sources_by_relevance
        sources = [
            {"title": "موضوع بعيد", "content": "محتوى عام"},
            {"title": "الرواية الجزائرية وتحليل السرد", "content": "دراسة نقدية"},
            {"title": "الرواية الجزائرية", "content": "بحث حول السرد"},
        ]
        ranked = _rank_sources_by_relevance("الرواية الجزائرية", sources)
        self.assertEqual(ranked[0]["title"], "الرواية الجزائرية")
        self.assertEqual(ranked[1]["title"], "الرواية الجزائرية وتحليل السرد")
        self.assertEqual(ranked[2]["title"], "موضوع بعيد")
        self.assertGreater(ranked[0]["_relevance_score"], ranked[2]["_relevance_score"])

    def test_relevance_ranking_is_arabic_diacritic_insensitive(self):
        from research_engine import _source_relevance_score
        plain = {"title": "الرواية الجزائرية", "content": ""}
        vocalized = {"title": "الرِّوايَةُ الجَزائِرِيَّةُ", "content": ""}
        self.assertEqual(
            _source_relevance_score("الرواية الجزائرية", plain),
            _source_relevance_score("الرواية الجزائرية", vocalized),
        )

    def test_query_rare_terms_receive_more_weight_than_common_terms(self):
        from research_engine import _rank_sources_by_relevance
        sources = [
            {"id": "common", "title": "الرواية", "content": "الرواية"},
            {"id": "rare", "title": "الجزائرية", "content": "دراسة"},
            {"id": "common-2", "title": "الرواية العربية", "content": "النقد"},
            {"id": "common-3", "title": "الرواية الحديثة", "content": "السرد"},
        ]
        ranked = _rank_sources_by_relevance("الرواية الجزائرية", sources)
        self.assertEqual(ranked[0]["id"], "rare")
        self.assertGreater(ranked[0]["_relevance_score"], ranked[1]["_relevance_score"])

    def test_idf_ranking_is_stable_when_sources_have_equal_scores(self):
        from research_engine import _rank_sources_by_relevance
        sources = [
            {"id": "first", "title": "الرواية", "content": ""},
            {"id": "second", "title": "الرواية", "content": ""},
        ]
        ranked = _rank_sources_by_relevance("الرواية الجزائرية", sources)
        self.assertEqual([item["id"] for item in ranked], ["first", "second"])

    def test_phrase_match_in_title_beats_scattered_term_matches(self):
        from research_engine import _source_relevance_score
        phrase_match = {
            "title": "دراسة عن الرواية الجزائرية المعاصرة",
            "content": "تحليل نقدي",
        }
        scattered_match = {
            "title": "الجزائر في الرواية",
            "content": "موضوعات متفرقة عن السرد",
        }
        self.assertGreater(
            _source_relevance_score("الرواية الجزائرية", phrase_match),
            _source_relevance_score("الرواية الجزائرية", scattered_match),
        )

    def test_phrase_matching_ignores_diacritics_and_stop_words(self):
        from research_engine import _source_relevance_score
        source = {"title": "دراسة في الرِّوايَةِ الجَزائِرِيَّةِ", "content": ""}
        self.assertGreater(
            _source_relevance_score("دراسة عن الرواية الجزائرية", source),
            80,
        )


class ResearcherMapTests(unittest.TestCase):
    def test_groups_exact_index_names_and_keeps_source_links(self):
        from research_engine import _build_researcher_map
        result = _build_researcher_map([
            {"author": "باحث أدبي", "title": "دراسة أولى", "url": "https://a.example/1", "page_status": "accessible", "citation_number": 1},
            {"author": "باحث أدبي", "title": "دراسة ثانية", "url": "https://b.example/2", "page_status": "unavailable"},
            {"author": "باحثة أخرى", "title": "عمل ثالث", "url": "https://c.example/3"},
            {"author": "", "title": "بلا مؤلف", "url": "https://d.example/4"},
        ])
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["name"], "باحث أدبي")
        self.assertEqual(len(result[0]["works"]), 2)
        self.assertEqual(result[0]["works"][0]["citation_number"], 1)
        self.assertIn("لا يُعد إثباتاً", result[0]["basis"])

    def test_does_not_merge_similar_but_distinct_names(self):
        from research_engine import _build_researcher_map
        result = _build_researcher_map([
            {"author": "محمد أحمد", "title": "أ", "url": "https://a.example"},
            {"author": "محمد احمد", "title": "ب", "url": "https://b.example"},
        ])
        self.assertEqual(len(result), 2)

    def test_ignores_unsafe_or_missing_source_urls(self):
        from research_engine import _build_researcher_map
        result = _build_researcher_map([{"author": "اسم", "title": "عمل", "url": "http://unsafe.example"}])
        self.assertEqual(result[0]["works"], [])


if __name__ == "__main__":
    unittest.main()


class ComparativeAnalysisPromptTests(unittest.TestCase):
    def test_prompt_requires_source_linked_agreement_and_disagreement(self):
        from research_engine import ANALYSIS_PROMPT
        self.assertIn("مواضع الاتفاق", ANALYSIS_PROMPT)
        self.assertIn("مواضع الاختلاف", ANALYSIS_PROMPT)
        self.assertIn("لا تنشئ خلافاً مصطنعاً", ANALYSIS_PROMPT)
        self.assertIn("اربط كل موقف وحجة وإسناد واقعي بإحالة مصدرية محددة", ANALYSIS_PROMPT)


class EvidenceGraphTests(unittest.TestCase):
    def test_graph_uses_only_explicit_metadata_and_marks_author_uncertainty(self):
        from research_engine import _build_evidence_graph
        graph = _build_evidence_graph([
            {
                "title": "دراسة في النقد الروائي",
                "url": "https://journal.example/article",
                "domain": "journal.example",
                "author": "باحث تجريبي",
                "document_type": "مقالة في دورية أو مجلة محتملة",
                "document_type_basis": "وجود بيانات دورية في الصفحة",
            }
        ])
        self.assertEqual(len(graph["nodes"]), 4)
        self.assertEqual(len(graph["edges"]), 3)
        source_node = next(node for node in graph["nodes"] if node["type"] == "source")
        self.assertEqual(source_node["url"], "https://journal.example/article")
        domain_node = next(node for node in graph["nodes"] if node["type"] == "domain")
        self.assertIsNone(domain_node["url"])
        author_edges = [edge for edge in graph["edges"] if edge["relation"] == "اسم مؤلف وارد في فهرس البحث"]
        self.assertEqual(len(author_edges), 1)
        self.assertIn("لا تثبت الهوية", author_edges[0]["basis"])
        self.assertIn("لا تستنتج انتماءً", graph["basis"])

    def test_graph_links_only_explicit_doi_and_isbn_identifiers(self):
        from research_engine import _build_evidence_graph

        graph = _build_evidence_graph([
            {"title": "دراسة موثقة", "doi": "10.1234/example", "isbn": "9780306406157"},
            {"title": "دراسة بلا معرفات"},
        ])
        doi_nodes = [node for node in graph["nodes"] if node["type"] == "doi"]
        isbn_nodes = [node for node in graph["nodes"] if node["type"] == "isbn"]
        self.assertEqual([node["label"] for node in doi_nodes], ["10.1234/example"])
        self.assertEqual([node["label"] for node in isbn_nodes], ["9780306406157"])
        self.assertTrue(any(edge["relation"] == "يحمل معرّف DOI" for edge in graph["edges"]))
        self.assertTrue(any(edge["relation"] == "يحمل رقم ISBN" for edge in graph["edges"]))
        self.assertIn("لم يُتحقق", next(edge["basis"] for edge in graph["edges"] if edge["relation"] == "يحمل معرّف DOI"))

    def test_graph_limits_sources_and_reports_truncation(self):
        from research_engine import _build_evidence_graph
        graph = _build_evidence_graph([
            {"title": "مصدر " + str(index), "domain": "example.org"}
            for index in range(35)
        ])
        self.assertTrue(graph["truncated"])
        self.assertEqual(len([node for node in graph["nodes"] if node["type"] == "source"]), 30)


class ResearchCoverageSummaryTests(unittest.TestCase):
    def test_counts_readable_pages_domains_and_identifiers_without_quality_claims(self):
        from research_engine import _research_coverage_summary
        summary = _research_coverage_summary([
            {
                "domain": "journal.example",
                "page_status": "accessible",
                "page_content": "نص مقروء",
                "doi": "10.1234/example",
                "document_type": "مقالة في دورية أو مجلة محتملة",
            },
            {
                "domain": "repository.example",
                "page_status": "recovered_alternative",
                "page_content": "نسخة بديلة",
                "isbn": "9780306406157",
                "document_type": "رسالة جامعية أو أطروحة محتملة",
            },
            {
                "domain": "journal.example",
                "page_status": "unavailable",
                "page_content": "",
            },
        ])
        self.assertEqual(summary["sources_found"], 3)
        self.assertEqual(summary["readable_sources"], 2)
        self.assertEqual(summary["unreadable_sources"], 1)
        self.assertEqual(summary["distinct_domains"], 2)
        self.assertEqual(summary["sources_with_doi"], 1)
        self.assertEqual(summary["sources_with_isbn"], 1)
        self.assertIn("لا يقيس موثوقية", summary["interpretation_note"])


class SearchQueryPlanningTests(unittest.TestCase):
    def test_balanced_mode_uses_one_search_query(self):
        from research_engine import _build_search_queries, _research_profile
        query = "دراسات نقدية حول الرواية الجزائرية"
        self.assertEqual(len(_build_search_queries(query, _research_profile(query), "balanced")), 1)

    def test_deep_mode_adds_a_complementary_profile_query(self):
        from research_engine import _build_search_queries, _research_profile
        query = "دراسات نقدية حول الرواية الجزائرية"
        queries = _build_search_queries(query, _research_profile(query), "deep")
        self.assertEqual(len(queries), 2)
        self.assertIn(query, queries[0])
        self.assertIn("مقالات نقدية", queries[1])


class ResearchProfileTests(unittest.TestCase):
    def test_selects_bibliographic_workflow(self):
        from research_engine import _research_profile
        self.assertEqual(_research_profile("أريد ISBN ودار النشر والطبعة")["id"], "bibliography")

    def test_selects_current_cultural_monitoring(self):
        from research_engine import _research_profile
        self.assertEqual(_research_profile("أحدث الجوائز الأدبية هذا العام")["id"], "current")

    def test_selects_critical_reading(self):
        from research_engine import _research_profile
        self.assertEqual(_research_profile("حلل البنية السردية في الرواية")["id"], "critical")

    def test_selects_debate_profile_and_requires_strong_counterarguments(self):
        from research_engine import _research_profile, _research_method_instruction
        query = "اعتراضات الباحثين على نظرية التلقي والردود عليها"
        profile = _research_profile(query)
        self.assertEqual(profile["id"], "debate")
        instruction = _research_method_instruction(profile)
        self.assertIn("أقوى الاعتراضات", instruction)
        self.assertIn("لا تصنع توازناً زائفاً", instruction)

    def test_deep_debate_search_adds_counterargument_discovery_route(self):
        from research_engine import _build_search_queries, _research_profile
        query = "الجدل حول مفهوم الحداثة"
        queries = _build_search_queries(query, _research_profile(query), "deep")
        self.assertEqual(len(queries), 2)
        self.assertIn("counterarguments", queries[1])
        self.assertIn("حدود النظرية", queries[1])

    def test_debate_query_expansion_includes_arabic_english_and_french_terms(self):
        from research_engine import _expand_literary_search_query
        expanded = _expand_literary_search_query("الاعتراضات على النظرية")
        self.assertIn("اعتراضات", expanded)
        self.assertIn("counterarguments", expanded)
        self.assertIn("controversy", expanded)
        self.assertIn("débat", expanded)

    def test_selects_general_survey_when_intent_is_not_specific(self):
        from research_engine import _research_profile
        self.assertEqual(_research_profile("الأدب الجزائري")["id"], "academic_survey")

    def test_method_instruction_is_non_speculative(self):
        from research_engine import _research_profile, _research_method_instruction
        profile = _research_profile("أريد بيانات ISBN ودار النشر")
        instruction = _research_method_instruction(profile)
        self.assertIn("لا تملأها بالتخمين", instruction)

    def test_selects_author_research_profile(self):
        from research_engine import _research_profile, _research_method_instruction
        profile = _research_profile("سيرة ومسيرة الروائي وأعماله الكاملة")
        self.assertEqual(profile["id"], "author")
        self.assertIn("ملفاً موثقاً", _research_method_instruction(profile))

    def test_selects_literary_movement_profile(self):
        from research_engine import _research_profile
        self.assertEqual(_research_profile("تاريخ الحركة الرمزية ومدرستها الأدبية")["id"], "movement")

    def test_selects_translation_and_reception_profile(self):
        from research_engine import _research_profile
        self.assertEqual(_research_profile("دراسات الترجمة الأدبية والتلقي")["id"], "translation")

    def test_selects_interdisciplinary_intellectual_context_profile(self):
        from research_engine import _research_profile, _research_method_instruction
        profile = _research_profile("سوسيولوجيا الرواية والذاكرة الثقافية في أدب ما بعد الاستعمار")
        self.assertEqual(profile["id"], "intellectual_context")
        instruction = _research_method_instruction(profile)
        self.assertIn("الأنثروبولوجي", instruction)
        self.assertIn("لا تُسقط إطاراً نظرياً", instruction)

    def test_expands_interdisciplinary_queries_across_arabic_and_english(self):
        from research_engine import _expand_literary_search_query
        expanded = _expand_literary_search_query("الذاكرة الثقافية في الرواية الجزائرية")
        self.assertIn("cultural", expanded)
        self.assertIn("memory", expanded)
        self.assertIn("postcolonial", expanded)
        self.assertIn("سوسيولوجيا", expanded)

    def test_algerian_literature_expansion_adds_regional_discovery_terms(self):
        from research_engine import _expand_literary_search_query
        expanded = _expand_literary_search_query("الرواية الجزائرية")
        self.assertIn("Algerian literature", expanded)
        self.assertIn("مغاربي", expanded)

    def test_translation_profile_builds_a_specific_deep_route(self):
        from research_engine import _build_search_queries, _research_profile
        query = "دراسات الترجمة الأدبية والتلقي"
        queries = _build_search_queries(query, _research_profile(query), "deep")
        self.assertEqual(len(queries), 2)
        self.assertIn("translation studies", queries[1])


class SourceEvidenceSummaryTests(unittest.TestCase):
    def test_summary_distinguishes_access_from_relevance(self):
        from research_engine import _source_evidence_summary
        summary = _source_evidence_summary({
            "page_status": "accessible",
            "page_content": "نص الصفحة",
            "author": "باحث",
            "_relevance_score": 72,
        })
        self.assertEqual(summary["access_label"], "قُرئت الصفحة الأصلية")
        self.assertEqual(summary["relevance_score"], 72)
        self.assertIn("لا تقيس موثوقية المصدر", summary["interpretation_note"])

    def test_recovered_copy_is_not_called_original(self):
        from research_engine import _source_evidence_summary
        summary = _source_evidence_summary({
            "page_status": "recovered_alternative",
            "page_content": "نص نسخة بديلة",
        })
        self.assertIn("نسخة بديلة", summary["access_label"])

    def test_missing_page_is_not_claimed_verified(self):
        from research_engine import _source_evidence_summary
        summary = _source_evidence_summary({"page_status": "unavailable"})
        self.assertEqual(summary["access_label"], "لم يُتحقق من محتوى الصفحة")


class ComparativeEvidencePromptTests(unittest.TestCase):
    def test_prompt_separates_factual_interpretive_methodological_and_evidence_gaps(self):
        from research_engine import ANALYSIS_PROMPT

        self.assertIn("اختلاف واقعي", ANALYSIS_PROMPT)
        self.assertIn("اختلاف تأويلي", ANALYSIS_PROMPT)
        self.assertIn("اختلاف منهجي أو اصطلاحي", ANALYSIS_PROMPT)
        self.assertIn("فجوة أو نقص أدلة", ANALYSIS_PROMPT)

    def test_prompt_requires_readable_source_support_for_each_claim(self):
        from research_engine import ANALYSIS_PROMPT

        self.assertIn("لم يتضمن نصاً مقروءاً يدعم الادعاء", ANALYSIS_PROMPT)
        self.assertIn("عنوان الصفحة أو مقتطف غير كافٍ", ANALYSIS_PROMPT)
        self.assertIn("لا تنشئ أرقام إحالات أو مراجع جديدة", ANALYSIS_PROMPT)


class ArabicResearchNormalizationTests(unittest.TestCase):
    def test_tokens_normalize_taa_marbuta_and_alef_wasla_consistently(self):
        from research_engine import _research_tokens

        self.assertEqual(
            _research_tokens("الرواية الأدبية"),
            _research_tokens("الروايه الادبيه"),
        )
        self.assertEqual(
            _research_tokens("ٱلأدب الأندلسي"),
            _research_tokens("الادب الاندلسي"),
        )

    def test_phrase_matching_uses_the_same_arabic_normalization(self):
        from research_engine import _research_phrase

        self.assertEqual(
            _research_phrase("الرواية الجزائرية"),
            _research_phrase("الروايه الجزائريه"),
        )

    def test_unicode_compatibility_forms_are_normalized_before_tokenization(self):
        from research_engine import _research_tokens

        self.assertEqual(
            _research_tokens("ﻻ أدب"),
            _research_tokens("لا ادب"),
        )
