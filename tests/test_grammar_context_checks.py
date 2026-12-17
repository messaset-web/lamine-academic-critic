import unittest

from arabic_tools import _grammar_context_checks


class GrammarContextChecksTests(unittest.TestCase):
    def test_teach_me_something_flags_second_object_not_verbal_object(self):
        guidance = _grammar_context_checks("علاقتي معك لم تعلّمني شيئاً عن الحياة")
        self.assertIn("مفعول به ثانٍ", guidance)
        self.assertIn("لا تجعل", guidance)

    def test_maa_phrase_flags_companionship_not_necessarily_place(self):
        guidance = _grammar_context_checks("علاقتي معك لم تعلّمني شيئاً")
        self.assertIn("ظرف منصوب يفيد المصاحبة", guidance)
        self.assertIn("ظرف مكان بالضرورة", guidance)

    def test_unrelated_text_does_not_receive_specific_construction_claims(self):
        guidance = _grammar_context_checks("قرأ الطالب الكتاب ثم كتب ملخصاً")
        self.assertNotIn("تنبيه خاص بهذا التركيب", guidance)
        self.assertNotIn("تنبيه خاص بـ(معك)", guidance)


if __name__ == "__main__":
    unittest.main()
