import unittest

from longform_critic import split_text


class SplitTextTests(unittest.TestCase):
    def test_preserves_every_character(self):
        source = ("مقطع أول.\n\n" + "سطر ثانٍ، " * 9000 + "\nالخاتمة.")
        chunks = split_text(source, target=7000)
        self.assertGreater(len(chunks), 1)
        self.assertEqual("".join(chunks), source)

    def test_empty_input(self):
        self.assertEqual(split_text("   "), [])

    def test_short_text_is_one_chunk(self):
        source = "نص قصير يحتفظ بعلامات الترقيم.\n"
        self.assertEqual(split_text(source), [source])


if __name__ == "__main__":
    unittest.main()
