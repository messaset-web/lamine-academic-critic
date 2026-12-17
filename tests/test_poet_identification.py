import unittest
from unittest.mock import patch

import poet_identification as module


class PoetIdentificationTests(unittest.TestCase):
    def test_normalize_arabic_ignores_diacritics_and_common_alef_forms(self):
        self.assertEqual(module.normalize_arabic("أَلا يا صَبا نَجْدٍ"), module.normalize_arabic("الا يا صبا نجد"))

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


if __name__ == "__main__":
    unittest.main()
