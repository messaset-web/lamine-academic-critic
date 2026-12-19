import unittest
from unittest.mock import patch

import app as app_module
import prosody_tools


class ProsodyToolsTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()

    def test_requires_a_poem(self):
        response = self.client.post("/api/prosody", json={"text": "قصير"})
        self.assertEqual(response.status_code, 400)

    def test_requires_explicit_or_line_based_hemistichs(self):
        response = self.client.post("/api/prosody", json={"text": "هذا بيت واحد في سطر واحد"})
        self.assertEqual(response.status_code, 400)

    def test_explicit_tashteer_is_parsed_without_guessing(self):
        structure, error = prosody_tools._prosody_preflight(
            "قَدْ أَتَى | وَفِي الْقَلْبِ نُورٌ"
        )
        self.assertIsNone(error)
        self.assertEqual(structure["bayt_count"], 1)
        self.assertEqual(structure["pairs"][0]["boundary"], "explicit")
        self.assertEqual(structure["pairs"][0]["sadr"], "قَدْ أَتَى")
        self.assertEqual(structure["pairs"][0]["ajuz"], "وَفِي الْقَلْبِ نُورٌ")

    def test_malformed_explicit_hemistich_is_rejected_not_dropped(self):
        structure, warnings = prosody_tools._prosody_structure(
            "صدر صحيح | عجز صحيح\nسطر بلا فاصل"
        )
        self.assertEqual(structure, [])
        self.assertTrue(warnings)

    def test_two_lines_are_paired_as_hemistichs_with_warning(self):
        structure, error = prosody_tools._prosody_preflight(
            "قَدْ أَتَى شِعْرٌ\nوَفِي الْقَلْبِ نُورٌ"
        )
        self.assertIsNone(error)
        self.assertEqual(structure["bayt_count"], 1)
        self.assertEqual(structure["pairs"][0]["boundary"], "paired_lines")
        self.assertTrue(structure["warnings"])

    def test_odd_number_of_lines_is_flagged(self):
        structure, error = prosody_tools._prosody_preflight(
            "قَدْ أَتَى شِعْرٌ\nوَفِي الْقَلْبِ نُورٌ\nشَطْرٌ زَائِدٌ"
        )
        self.assertIsNone(structure)
        self.assertIn("فردي", error["error"])

    def test_vocalization_audit_does_not_claim_unvocalized_text_is_certain(self):
        audit = prosody_tools._prosody_vocalization_audit("هذا شعر")
        self.assertFalse(audit["fully_vocalized"])
        self.assertFalse(audit["complete_diacritic_coverage"])

    def test_vocalization_audit_recognizes_fully_marked_simple_word(self):
        audit = prosody_tools._prosody_vocalization_audit("قَدْ")
        self.assertTrue(audit["fully_vocalized"])
        self.assertEqual(audit["vocalization_coverage"], 1.0)

    def test_syllable_pattern_distinguishes_short_and_closed_syllables(self):
        self.assertEqual(
            prosody_tools._prosody_syllable_pattern("كَتَبَ")["pattern"],
            "⏑⏑⏑"
        )
        self.assertEqual(
            prosody_tools._prosody_syllable_pattern("قَدْ")["pattern"],
            "–"
        )

    def test_syllable_pattern_recognizes_long_vowel(self):
        self.assertEqual(
            prosody_tools._prosody_syllable_pattern("قَالَ")["pattern"],
            "–⏑"
        )
        audit = prosody_tools._prosody_vocalization_audit("قَالَ")
        self.assertEqual(audit["inferred_long_vowel_letters"], [2])
        self.assertEqual(audit["unresolved_unmarked_letters"], [])
        self.assertEqual(audit["vocalization_coverage"], 1.0)

    def test_vocalization_audit_lists_unresolved_unmarked_letters(self):
        audit = prosody_tools._prosody_vocalization_audit("قَالَ كتب")
        self.assertEqual(
            audit["unresolved_unmarked_letters"],
            [
                {"index": 4, "letter": "ك"},
                {"index": 5, "letter": "ت"},
                {"index": 6, "letter": "ب"},
            ]
        )

    def test_long_vowel_inference_requires_matching_vowel_and_word_adjacency(self):
        for word, expected_index in (("قُولَ", 2), ("قِيلَ", 2), ("فَتَى", 3)):
            audit = prosody_tools._prosody_vocalization_audit(word)
            self.assertIn(expected_index, audit["inferred_long_vowel_letters"])
        separated = prosody_tools._prosody_vocalization_audit("قَ ا")
        self.assertEqual(separated["inferred_long_vowel_letters"], [])
        self.assertEqual(separated["unresolved_unmarked_letters"], [{"index": 2, "letter": "ا"}])

    def test_pattern_consistency_compares_sadr_and_ajuz_separately(self):
        audit = [
            {"bayt": 1, "sadr": {"syllable_pattern": "⏑–⏑"}, "ajuz": {"syllable_pattern": "–⏑"}},
            {"bayt": 2, "sadr": {"syllable_pattern": "⏑–⏑"}, "ajuz": {"syllable_pattern": "–⏑"}},
            {"bayt": 3, "sadr": {"syllable_pattern": "⏑⏑–"}, "ajuz": {"syllable_pattern": None}},
        ]
        result = prosody_tools._prosody_pattern_consistency(audit)
        self.assertEqual(result["sadr"]["dominant_pattern"], "⏑–⏑")
        self.assertEqual(result["sadr"]["irregular_bayts"], [3])
        self.assertEqual(result["ajuz"]["comparable_count"], 2)
        self.assertEqual(result["ajuz"]["regularity_ratio"], 1.0)
        self.assertIn("ليس تعييناً للبحر", result["interpretation"])

    @patch("prosody_tools._call_gemini")
    def test_prosody_requires_two_passes_and_returns_reviewed_report(self, gemini):
        gemini.side_effect = [
            ("مسودة التقطيع.", "primary-model", None),
            ("التقطيع بعد المراجعة.", "primary-model", None),
        ]
        response = self.client.post(
            "/api/prosody",
            json={"text": "ألا ليت الشباب يعود يوماً | فأخبره بما فعل المشيب\nبيت ثان طويل بما يكفي | عجز ثان طويل بما يكفي"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(gemini.call_count, 2)
        data = response.get_json()
        self.assertTrue(data["reviewed"])
        self.assertEqual(data["report"], "التقطيع بعد المراجعة.")
        self.assertIn("pattern_consistency", data["preflight"])
        self.assertEqual(data["preflight"]["pattern_consistency"]["sadr"]["comparable_count"], 0)
        self.assertIn("لا تبدأ بافتراض البحر", gemini.call_args_list[0].args[0])
        self.assertIn("ضبطاً آلياً للكلمات غير المشكولة", gemini.call_args_list[0].args[0])
        self.assertIn("لا تستخدم البحر لفرض الحركات", gemini.call_args_list[0].args[0])
        self.assertIn("جدول الكلمات الملتبسة", gemini.call_args_list[0].args[1])
        self.assertIn("### الضبط الآلي المقترح", gemini.call_args_list[0].args[1])
        self.assertIn("### الكلمات الملتبسة وبدائلها", gemini.call_args_list[0].args[1])
        self.assertIn("القالب والعناوين الثابتة لكل شطر", gemini.call_args_list[1].args[1])
        self.assertIn("دقّق أولاً الضبط الآلي المقترح", gemini.call_args_list[1].args[1])
        self.assertIn("أعد فحص كل شطر", gemini.call_args_list[1].args[0])

    @patch("prosody_tools._call_gemini")
    def test_does_not_return_unreviewed_draft_when_second_pass_fails(self, gemini):
        gemini.side_effect = [
            ("مسودة أولية غير مدققة.", "primary-model", None),
            (None, "primary-model", {"status": 503, "error": "تعذر الاتصال"}),
        ]
        response = self.client.post(
            "/api/prosody",
            json={"text": "ألا ليت الشباب يعود يوماً | فأخبره بما فعل المشيب"}
        )
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("مسودة أولية", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
