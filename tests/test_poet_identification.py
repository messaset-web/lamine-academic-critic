import os
import unittest
from unittest.mock import patch

import poet_identification as module


class PoetIdentificationTests(unittest.TestCase):
    def test_normalize_arabic_ignores_diacritics_and_common_alef_forms(self):
        self.assertEqual(module.normalize_arabic("أَلا يا صَبا نَجْدٍ"), module.normalize_arabic("الا يا صبا نجد"))

    @patch("poet_identification.requests.get")
    def test_qafiyah_client_rejects_redirects_without_following_them(self, get):
        get.return_value.status_code = 302
        with self.assertRaises(module.requests.HTTPError):
            module._qaf_get("/search", {"q": "اختبار"})
        self.assertFalse(get.call_args.kwargs["allow_redirects"])

    @patch.dict(os.environ, {"ALDIWAN_API_KEY": "test-server-key"})
    @patch("poet_identification.requests.get")
    def test_aldiwan_client_rejects_redirects_without_following_them(self, get):
        get.return_value.status_code = 302
        with self.assertRaises(module.requests.HTTPError):
            module._aldiwan_get("/search", {"q": "اختبار"})
        self.assertFalse(get.call_args.kwargs["allow_redirects"])

    def test_requires_distinctive_excerpt(self):
        self.assertEqual(
            module.identify_poet("هذا نص قصير"),
            {"status": "insufficient_text", "message": "لم يتضمن النص مقطعاً مميزاً كافياً للبحث الحرفي عن مصدره."}
        )

    def test_excerpt_candidates_sample_a_single_long_paragraph(self):
        text = " ".join(f"كلمة{i}" for i in range(1, 36))
        excerpts = module._excerpt_candidates(text)
        self.assertEqual(len(excerpts), 4)
        self.assertTrue(excerpts[0].startswith("كلمة1"))
        self.assertIn("كلمة35", excerpts[-1])

    def test_verified_match_can_cross_a_verse_boundary(self):
        poem = {
            "verses": [
                ["جلست والخوف بعينيها تتأمل فنجاني"],
                ["المقلوب قالت يا ولدي لا تحزن"]
            ]
        }
        self.assertTrue(
            module._verified_excerpt_match(
                "تتأمل فنجاني المقلوب قالت يا ولدي",
                poem
            )
        )

    @patch.dict(os.environ, {"ALDIWAN_API_KEY": "test-server-key"})
    @patch("poet_identification._aldiwan_get")
    def test_aldiwan_fallback_accepts_only_exact_verse_match(self, aldiwan_get):
        aldiwan_get.return_value = {
            "data": {
                "poems": [{
                    "id": 6243,
                    "title": "قارئة الفنجان",
                    "poet": {"id": 77, "name": "نزار قباني"},
                    "era": {"name": "حديث"},
                    "meter": None,
                    "match": {
                        "field": "verse",
                        "mode": "exact",
                        "text": "…تتأمل فنجاني المقلوب…"
                    },
                    "attribution": {
                        "text": "AlDiwan",
                        "url": "https://www.aldiwan.net/poem6243.html"
                    }
                }]
            }
        }
        result = module._identify_with_aldiwan([
            "جلست والخوف بعينيها تتأمل فنجاني المقلوب"
        ])
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["poet"]["name"], "نزار قباني")
        self.assertEqual(result["catalog"], "AlDiwan")
        self.assertEqual(result["poem"]["source_url"], "https://www.aldiwan.net/poem6243.html")
        self.assertEqual(aldiwan_get.call_args.args[1]["in"], "verses")

    @patch.dict(os.environ, {"ALDIWAN_API_KEY": "test-server-key"})
    @patch("poet_identification._aldiwan_get")
    def test_aldiwan_rejects_all_terms_when_phrase_is_not_contiguous(self, aldiwan_get):
        aldiwan_get.return_value = {
            "data": {
                "poems": [{
                    "id": 6243,
                    "title": "قارئة الفنجان",
                    "poet": {"id": 77, "name": "نزار قباني"},
                    "match": {
                        "field": "verse",
                        "mode": "all_terms",
                        "text": "فنجاني المقلوب جلست والخوف بعينيها تتأمل"
                    },
                    "attribution": {"url": "https://www.aldiwan.net/poem6243.html"}
                }]
            }
        }
        self.assertIsNone(module._identify_with_aldiwan([
            "جلست والخوف بعينيها تتأمل فنجاني المقلوب"
        ]))

    @patch.dict(os.environ, {"ALDIWAN_API_KEY": "test-server-key"})
    @patch("poet_identification._aldiwan_get")
    def test_aldiwan_accepts_all_terms_only_when_normalized_phrase_is_contiguous(self, aldiwan_get):
        aldiwan_get.return_value = {
            "data": {
                "poems": [{
                    "id": 10339,
                    "title": "بكيت على الشباب بدمع عيني",
                    "poet": {"id": 12, "name": "أبو العتاهية", "era": {"name": "عباسي"}},
                    "meter": "الوافر",
                    "match": {
                        "field": "verse",
                        "mode": "all_terms",
                        "text": "بَكيتُ عَلى الشَبابِ بِدَمعِ عَيني فَلَم يُغنِ البُكاءُ وَلا النَحيبُ"
                    },
                    "attribution": {
                        "text": "AlDiwan",
                        "url": "https://www.aldiwan.net/poem10339.html"
                    }
                }]
            }
        }
        result = module._identify_with_aldiwan([
            "بكيْتُ على الشّبابِ بدمعِ عيني فلم يُغنِ"
        ])
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["poet"]["name"], "أبو العتاهية")
        self.assertEqual(result["poem"]["meter"], "الوافر")

    @patch.dict(os.environ, {"ALDIWAN_API_KEY": "test-server-key"})
    @patch("poet_identification._aldiwan_get")
    def test_aldiwan_refuses_conflicting_exact_attributions(self, aldiwan_get):
        aldiwan_get.side_effect = [
            {"data": {"poems": [{
                "title": "قصيدة أولى",
                "poet": {"name": "شاعر أول"},
                "match": {"field": "verse", "mode": "exact"}
            }]}},
            {"data": {"poems": [{
                "title": "قصيدة ثانية",
                "poet": {"name": "شاعر ثان"},
                "match": {"field": "verse", "mode": "exact"}
            }]}},
            {"data": {"poems": []}},
            {"data": {"poems": []}},
        ]
        result = module._identify_with_aldiwan([
            "مقطع أول مميز لاختبار نسبة القصيدة",
            "مقطع ثان مميز لاختبار نسبة القصيدة",
            "مقطع ثالث مميز لاختبار نسبة القصيدة",
            "مقطع رابع مميز لاختبار نسبة القصيدة",
        ])
        self.assertEqual(result["status"], "ambiguous")
        self.assertNotIn("poet", result)

    @patch.dict(os.environ, {"ALDIWAN_API_KEY": "test-server-key"})
    @patch("poet_identification._aldiwan_get")
    def test_aldiwan_does_not_claim_verified_if_any_excerpt_lookup_failed(self, aldiwan_get):
        aldiwan_get.side_effect = [
            {"data": {"poems": [{
                "title": "قصيدة",
                "poet": {"name": "شاعر معروف"},
                "match": {"field": "verse", "mode": "exact"}
            }]}},
            module.requests.Timeout("temporary timeout"),
            {"data": {"poems": []}},
            {"data": {"poems": []}},
        ]
        result = module._identify_with_aldiwan([
            "مقطع أول مميز لاختبار نسبة القصيدة",
            "مقطع ثان مميز لاختبار نسبة القصيدة",
            "مقطع ثالث مميز لاختبار نسبة القصيدة",
            "مقطع رابع مميز لاختبار نسبة القصيدة",
        ])
        self.assertEqual(result["status"], "unavailable")
        self.assertNotIn("poet", result)

    @patch.dict(os.environ, {"ALDIWAN_API_KEY": "test-server-key"})
    @patch("poet_identification._aldiwan_get")
    @patch("poet_identification._qaf_get")
    def test_aldiwan_fallback_runs_even_when_qafiyah_is_unavailable(
        self, qaf_get, aldiwan_get
    ):
        qaf_get.side_effect = module.requests.ConnectionError("primary catalogue unavailable")
        aldiwan_get.return_value = {
            "data": {
                "poems": [{
                    "id": 10339,
                    "title": "بكيت على الشباب بدمع عيني",
                    "poet": {"id": 12, "name": "أبو العتاهية", "era": {"name": "عباسي"}},
                    "meter": {"name": "الوافر"},
                    "match": {
                        "field": "verse",
                        "mode": "exact",
                        "text": "…بكيت على الشباب بدمع عيني…"
                    },
                    "attribution": {
                        "text": "AlDiwan",
                        "url": "https://www.aldiwan.net/poem10339.html"
                    }
                }]
            }
        }
        result = module.identify_poet(
            "بكيت على الشباب بدمع عيني فلم يغن البكاء ولا النحيب "
            "فيا أسفا أسفت على شباب نعاه الشيب والرأس الخضيب"
        )
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["poet"]["name"], "أبو العتاهية")
        self.assertEqual(result["catalog"], "AlDiwan")
        self.assertEqual(result["poem"]["meter"], "الوافر")
        self.assertEqual(result["poem"]["source_url"], "https://www.aldiwan.net/poem10339.html")
        self.assertGreaterEqual(aldiwan_get.call_count, 1)

    @patch("poet_identification._qaf_get")
    def test_reuses_catalogue_poem_details_across_repeated_search_results(self, qaf_get):
        def response_for(path, params=None):
            if path == "/search":
                return {"data": {"poems": [{"slug": "same-poem", "title": "نتيجة متكررة"}]}}
            if path == "/poems/same-poem":
                return {"data": {
                    "slug": "same-poem",
                    "title": "نتيجة متكررة",
                    "poet": {"name": "شاعر محتمل", "slug": "POET"},
                    "verses": [["نص لا يطابق أي مقطع من النص المرسل"]]
                }}
            raise AssertionError("Unexpected catalogue request: " + path)

        qaf_get.side_effect = response_for
        result = module.identify_poet(
            "مقطع أول مميز لاختبار نسبة القصيدة "
            "مقطع ثان مميز لاختبار نسبة القصيدة "
            "مقطع ثالث مميز لاختبار نسبة القصيدة "
            "مقطع رابع مميز لاختبار نسبة القصيدة"
        )
        self.assertEqual(result["status"], "not_found")
        detail_calls = [
            call for call in qaf_get.call_args_list
            if call.args and call.args[0] == "/poems/same-poem"
        ]
        self.assertEqual(len(detail_calls), 1)
        self.assertEqual(
            sum(1 for call in qaf_get.call_args_list if call.args and call.args[0] == "/search"),
            4,
        )

    @patch("poet_identification._qaf_get")
    def test_returns_poet_only_after_verbatim_excerpt_is_confirmed(self, qaf_get):
        qaf_get.side_effect = [
            {"data": {"poems": [{"slug": "abcd", "title": "قصيدة معروفة"}]}},
            {"data": {
                "slug": "abcd",
                "title": "قصيدة معروفة",
                "poet": {"name": "شاعر معروف", "slug": "POET"},
                "era": {"name": "عباسي"},
                "verses": [["هذا مقطع شعري مميز جدا للبحث والتحقق"]]
            }},
            {"data": {"name": "شاعر معروف", "era": {"name": "عباسي"}, "biography": "سيرة موثقة"}}
        ]
        result = module.identify_poet("هذا مقطع شعري مميز جدا للبحث والتحقق")
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["poet"]["name"], "شاعر معروف")
        self.assertEqual(result["poet"]["profile"]["biography"], "سيرة موثقة")

    @patch("poet_identification._qaf_get")
    def test_does_not_infer_authorship_from_search_result_alone(self, qaf_get):
        qaf_get.side_effect = [
            {"data": {"poems": [{"slug": "abcd", "title": "نتيجة متشابهة"}]}},
            {"data": {
                "slug": "abcd",
                "title": "نتيجة متشابهة",
                "poet": {"name": "شاعر محتمل", "slug": "POET"},
                "verses": [["هذا نص مختلف لا يطابق المقطع المطلوب"]]
            }}
        ]
        result = module.identify_poet("هذا مقطع شعري مميز جدا للبحث والتحقق")
        self.assertEqual(result["status"], "not_found")


    @patch.dict(os.environ, {"ALDIWAN_API_KEY": ""})
    @patch("poet_identification._excerpt_candidates", return_value=[
        "مقطع أول مميز لاختبار نسبة القصيدة",
        "مقطع ثان مميز لاختبار نسبة القصيدة",
    ])
    @patch("poet_identification._qaf_get")
    def test_qafiyah_refuses_conflicting_exact_poet_attributions(
        self, qaf_get, _excerpts
    ):
        qaf_get.side_effect = [
            {"data": {"poems": [{"slug": "poem-a", "title": "قصيدة أولى"}]}},
            {"data": {
                "slug": "poem-a",
                "poet": {"name": "شاعر أول", "slug": "poet-a"},
                "verses": [["مقطع أول مميز لاختبار نسبة القصيدة"]],
            }},
            {"data": {"poems": [{"slug": "poem-b", "title": "قصيدة ثانية"}]}},
            {"data": {
                "slug": "poem-b",
                "poet": {"name": "شاعر ثان", "slug": "poet-b"},
                "verses": [["مقطع ثان مميز لاختبار نسبة القصيدة"]],
            }},
        ]
        result = module.identify_poet("نص طويل بما يكفي لاختبار تعارض النسبة")
        self.assertEqual(result["status"], "ambiguous")
        self.assertNotIn("poet", result)
        self.assertEqual(qaf_get.call_count, 4)

    @patch.dict(os.environ, {"ALDIWAN_API_KEY": ""})
    @patch("poet_identification._excerpt_candidates", return_value=[
        "مقطع أول مميز لاختبار نسبة القصيدة",
        "مقطع ثان مميز لاختبار نسبة القصيدة",
    ])
    @patch("poet_identification._qaf_get")
    def test_qafiyah_accepts_multiple_exact_matches_for_the_same_poet(
        self, qaf_get, _excerpts
    ):
        qaf_get.side_effect = [
            {"data": {"poems": [{"slug": "poem-a", "title": "قصيدة أولى"}]}},
            {"data": {
                "slug": "poem-a",
                "poet": {"name": "شاعر واحد", "slug": "same-poet"},
                "verses": [["مقطع أول مميز لاختبار نسبة القصيدة"]],
            }},
            {"data": {"poems": [{"slug": "poem-b", "title": "قصيدة ثانية"}]}},
            {"data": {
                "slug": "poem-b",
                "poet": {"name": "شاعر واحد", "slug": "same-poet"},
                "verses": [["مقطع ثان مميز لاختبار نسبة القصيدة"]],
            }},
            {"data": {"name": "شاعر واحد", "era": {"name": "حديث"}}},
        ]
        result = module.identify_poet("نص طويل بما يكفي لاختبار تطابق الشاعر")
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["poet"]["name"], "شاعر واحد")
        self.assertEqual(result["poem"]["title"], "قصيدة أولى")
        profile_calls = [
            call for call in qaf_get.call_args_list
            if call.args and call.args[0] == "/poets/same-poet"
        ]
        self.assertEqual(len(profile_calls), 1)

    @patch.dict(os.environ, {"ALDIWAN_API_KEY": ""})
    @patch("poet_identification._excerpt_candidates", return_value=[
        "مقطع أول مميز لاختبار نسبة القصيدة",
        "مقطع ثان مميز لاختبار نسبة القصيدة",
    ])
    @patch("poet_identification._qaf_get")
    def test_qafiyah_does_not_verify_when_later_excerpt_lookup_fails(
        self, qaf_get, _excerpts
    ):
        qaf_get.side_effect = [
            {"data": {"poems": [{"slug": "poem-a", "title": "قصيدة"}]}},
            {"data": {
                "slug": "poem-a",
                "poet": {"name": "شاعر معروف", "slug": "known-poet"},
                "verses": [["مقطع أول مميز لاختبار نسبة القصيدة"]],
            }},
            module.requests.Timeout("temporary timeout"),
        ]
        result = module.identify_poet("نص طويل بما يكفي لاختبار فشل البحث")
        self.assertEqual(result["status"], "unavailable")
        self.assertNotIn("poet", result)
        self.assertEqual(qaf_get.call_count, 3)


    @patch.dict(os.environ, {"ALDIWAN_API_KEY": ""})
    @patch("poet_identification._excerpt_candidates", return_value=[
        "مقطع أول مميز لاختبار نسبة القصيدة",
        "مقطع ثان مميز لاختبار نسبة القصيدة",
    ])
    @patch("poet_identification._qaf_get")
    def test_qafiyah_distinguishes_different_poet_records_with_same_name(
        self, qaf_get, _excerpts
    ):
        qaf_get.side_effect = [
            {"data": {"poems": [{"slug": "poem-a", "title": "قصيدة أولى"}]}},
            {"data": {
                "slug": "poem-a",
                "poet": {"name": "محمد أحمد", "slug": "poet-record-101"},
                "verses": [["مقطع أول مميز لاختبار نسبة القصيدة"]],
            }},
            {"data": {"poems": [{"slug": "poem-b", "title": "قصيدة ثانية"}]}},
            {"data": {
                "slug": "poem-b",
                "poet": {"name": "محمد أحمد", "slug": "poet-record-202"},
                "verses": [["مقطع ثان مميز لاختبار نسبة القصيدة"]],
            }},
        ]
        result = module.identify_poet("نص طويل لاختبار تشابه أسماء الشعراء")
        self.assertEqual(result["status"], "ambiguous")
        self.assertNotIn("poet", result)
        self.assertEqual(qaf_get.call_count, 4)


if __name__ == "__main__":
    unittest.main()
