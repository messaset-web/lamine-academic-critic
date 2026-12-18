import unittest
from unittest.mock import patch

import longform_critic as critic


class SplitTextTests(unittest.TestCase):
    def test_preserves_every_character(self):
        source = ("مقطع أول.\n\n" + "سطر ثانٍ، " * 9000 + "\nالخاتمة.")
        chunks = critic.split_text(source, target=7000)
        self.assertGreater(len(chunks), 1)
        self.assertEqual("".join(chunks), source)

    def test_empty_input(self):
        self.assertEqual(critic.split_text("   "), [])

    def test_short_text_is_one_chunk(self):
        source = "نص قصير يحتفظ بعلامات الترقيم.\n"
        self.assertEqual(critic.split_text(source), [source])

    def test_preserves_whitespace_and_arabic_punctuation_at_many_sizes(self):
        source = "  بداية؟\n\n" + ("حوار، وصف؛ انتقال!\t" * 800) + "  نهاية.  "
        for target in (1, 17, 64, 257, 1000):
            with self.subTest(target=target):
                self.assertEqual("".join(critic.split_text(source, target)), source)


class LongWorkPipelineTests(unittest.TestCase):
    def setUp(self):
        self.common = dict(
            kind="رواية",
            depth="مفصل",
            api_key="test-key",
            model="gemini-test",
            system_prompt="system",
        )

    @patch.object(critic, "MAX_TEXT_CHARS", 20)
    def test_rejects_text_over_limit_before_model_call(self):
        with patch.object(critic, "_call_gemini") as call:
            with self.assertRaises(critic.LongFormAnalysisError):
                critic.analyze_long_work("ا" * 21, **self.common)
            call.assert_not_called()

    def test_short_text_uses_existing_single_pass_path(self):
        with patch.object(critic, "_call_gemini") as call:
            result = critic.analyze_long_work("نص قصير", **self.common)
        self.assertIsNone(result)
        call.assert_not_called()

    def test_all_chunks_are_synthesized_in_source_order(self):
        source = "أ" * 40
        with patch.object(critic, "CHUNK_TARGET", 10), \
             patch.object(critic, "MAX_PARALLEL_CHUNKS", 2), \
             patch.object(critic, "MAX_REDUCE_GROUP", 5), \
             patch.object(critic, "_call_gemini") as call:
            def fake_call(_key, _model, _system, prompt, _tokens):
                if "هذا الجزء رقم" in prompt:
                    import re
                    index = int(re.search(r"هذا الجزء رقم (\\d+)", prompt).group(1))
                    return f"NOTE-{index}"
                return "FINAL-MAP"
            call.side_effect = fake_call
            result = critic.analyze_long_work(source, **self.common)

        self.assertEqual(result, "FINAL-MAP")
        final_prompt = call.call_args.args[3]
        positions = [final_prompt.index(f"NOTE-{i}") for i in range(1, 5)]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(sum("هذا الجزء رقم" in c.args[3] for c in call.call_args_list), 4)

    def test_failure_in_any_chunk_prevents_partial_report(self):
        source = "ب" * 40
        with patch.object(critic, "CHUNK_TARGET", 10), \
             patch.object(critic, "MAX_PARALLEL_CHUNKS", 2), \
             patch.object(critic, "_call_gemini", side_effect=critic.LongFormAnalysisError("rate limit")):
            with self.assertRaises(critic.LongFormAnalysisError):
                critic.analyze_long_work(source, **self.common)


if __name__ == "__main__":
    unittest.main()
