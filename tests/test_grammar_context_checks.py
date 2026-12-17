import unittest

from arabic_tools import _grammar_context_checks, _grammar_word_inventory


class GrammarContextChecksTests(unittest.TestCase):
    def test_teach_me_something_flags_second_object_and_correct_mood(self):
        guidance = _grammar_context_checks("علاقتي معك لم تعلّمني شيئاً عن الحياة")
        self.assertIn("مفعول به ثانٍ", guidance)
        self.assertIn("مفعول به أول", guidance)
        self.assertIn("مجزوم بـ(لم)", guidance)
        self.assertIn("وليس مبنياً", guidance)
        self.assertIn("حرف مبني على الكسر لا محل له من الإعراب", guidance)
        self.assertIn("نون الوقاية في نحو (أكرمني/تعلّمني) حرف مبني على الكسر", guidance)
        self.assertIn("لا تصفها بأنها مبنية على الفتح", guidance)
        self.assertIn("لا تجعل (شيئاً) مفعولاً مطلقاً", guidance)

    def test_maa_phrase_flags_companionship_without_forcing_case_role(self):
        guidance = _grammar_context_checks("علاقتي معك لم تعلّمني شيئاً")
        self.assertIn("اسم ظرف منصوب يفيد المصاحبة", guidance)
        self.assertIn("لا تجزم بأن شبه الجملة حال", guidance)
        self.assertIn("ولا ترفض تعدد الخبر", guidance)

    def test_general_mood_rule_distinguishes_inflection_from_building(self):
        guidance = _grammar_context_checks("لم يكتب الطالب الدرس")
        self.assertIn("الفعل المضارع بعد (لم) معرب مجزوم", guidance)
        self.assertIn("ليس مبنياً على السكون", guidance)

    def test_word_inventory_preserves_original_arabic_forms_and_order(self):
        words = _grammar_word_inventory("علاقتي معك لم تعلّمني شيئاً عن الحياة")
        self.assertEqual(words, ["علاقتي", "معك", "لم", "تعلّمني", "شيئاً", "عن", "الحياة"])

    def test_morphology_guidance_correctly_identifies_teaching_verb(self):
        guidance = _grammar_context_checks("علاقتي معك لم تعلّمني شيئاً عن الحياة")
        self.assertIn("فعل ثلاثي مزيد بالتضعيف، لا فعل رباعي", guidance)
        self.assertIn("ينتهي الفعل بالميم", guidance)
        self.assertNotIn("آخره الدال", guidance)

    def test_unrelated_text_does_not_receive_specific_construction_claims(self):
        guidance = _grammar_context_checks("قرأ الطالب الكتاب ثم كتب ملخصاً")
        self.assertNotIn("تنبيه خاص بالتركيب", guidance)
        self.assertNotIn("تنبيه خاص بتركيب (علاقتي معك)", guidance)


if __name__ == "__main__":
    unittest.main()
