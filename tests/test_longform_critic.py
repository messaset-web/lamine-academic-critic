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
                    index = int(re.search(r"هذا الجزء رقم (\d+)", prompt).group(1))
                    return f"NOTE-{index}"
                return "FINAL-MAP"
            call.side_effect = fake_call
            result = critic.analyze_long_work(source, **self.common)

        self.assertIn("أنت تجمع مذكرات موثقة", result)
        positions = [result.index(f"NOTE-{i}") for i in range(1, 5)]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(sum("هذا الجزء رقم" in entry.args[3] for entry in call.call_args_list), 4)

    def test_hierarchical_reduction_retains_every_group(self):
        source = "ج" * 60
        with patch.object(critic, "CHUNK_TARGET", 10), \
             patch.object(critic, "MAX_PARALLEL_CHUNKS", 2), \
             patch.object(critic, "MAX_REDUCE_GROUP", 2), \
             patch.object(critic, "_call_gemini") as call:
            def fake_call(_key, _model, _system, prompt, _tokens):
                if "هذا الجزء رقم" in prompt:
                    import re
                    index = int(re.search(r"هذا الجزء رقم (\d+)", prompt).group(1))
                    return f"NOTE-{index}"
                return "REDUCED[" + prompt.split("هذه مجموعة ", 1)[-1].split(" في عملية", 1)[0] + "]"
            call.side_effect = fake_call
            result = critic.analyze_long_work(source, **self.common)

        self.assertIsInstance(result, str)
        self.assertIn("REDUCED", result)
        # Six chunk analyses + three first-level reductions + two second-level reductions.
        self.assertEqual(call.call_count, 11)
        all_prompts = [entry.args[3] for entry in call.call_args_list]
        for index in range(1, 7):
            self.assertTrue(any(f"NOTE-{index}" in prompt for prompt in all_prompts))

    def test_failure_in_any_chunk_prevents_partial_report(self):
        source = "ب" * 40
        with patch.object(critic, "CHUNK_TARGET", 10), \
             patch.object(critic, "MAX_PARALLEL_CHUNKS", 2), \
             patch.object(critic, "_call_gemini", side_effect=critic.LongFormAnalysisError("rate limit")):
            with self.assertRaises(critic.LongFormAnalysisError):
                critic.analyze_long_work(source, **self.common)


class EvidenceAuditTests(unittest.TestCase):
    def test_only_exact_quotes_from_their_source_chunk_are_verified(self):
        source = "مطلع النص. «البحر يفتح نافذته» ثم ينتهي."
        chunks = [source]
        notes = ['شاهدان: «مطلع النص» و«البحر يفتح نافذته» و«عبارة مختلقة»']
        result = critic.audit_quoted_evidence(source, chunks, notes)
        self.assertIn("عدد الشواهد المطابقة حرفياً: 2", result)
        self.assertIn("عدد المقاطع الموضوعة بين علامتي اقتباس ولم تطابق النص الأصلي: 1", result)
        self.assertIn("«البحر يفتح نافذته»", result)
        self.assertNotIn("«عبارة مختلقة»", result)

    def test_quote_in_another_chunk_is_not_misattributed(self):
        source = "مقطع أول. مقطع ثانٍ."
        chunks = ["مقطع أول. ", "مقطع ثانٍ."]
        notes = ['«مقطع ثانٍ»', ""]
        result = critic.audit_quoted_evidence(source, chunks, notes)
        self.assertIn("عدد الشواهد المطابقة حرفياً: 0", result)
        self.assertIn("عدد المقاطع الموضوعة بين علامتي اقتباس ولم تطابق النص الأصلي: 1", result)

    def test_refuses_absolute_offsets_when_chunks_do_not_reconstruct_source(self):
        source = "مقطع أول. مقطع ثانٍ."
        chunks = ["مقطع أول.", "مقطع ثانٍ."]
        notes = ['«مقطع أول»', '«مقطع ثانٍ»']
        result = critic.audit_quoted_evidence(source, chunks, notes)
        self.assertIn("تعذر التحقق من مواضع الشواهد", result)
        self.assertNotIn("موضع الأحرف", result)

    def test_reports_absolute_offsets_from_exact_source_chunks(self):
        source = "أول. «شاهد دقيق» ثم آخر."
        chunks = ["أول. ", "«شاهد دقيق» ثم آخر."]
        notes = ["", "«شاهد دقيق»"]
        result = critic.audit_quoted_evidence(source, chunks, notes)
        self.assertIn("موضع الأحرف 7–15", result)

class ReportAxisDepthAuditTests(unittest.TestCase):
    def _report(self):
        sections = []
        for index, title in enumerate(critic._CRITIQUE_AXIS_TITLES, 1):
            sections.extend([
                f"{index}. {title}",
                "الحكم: حكم محدد.",
                "الشاهد: «شاهد نصي واضح»",
                "التحليل: يفسر الشاهد الحكم.",
                "الأثر: يوضح أثر الاختيار.",
            ])
        return "\n".join(sections)

    def test_detects_four_explicit_elements_in_all_twenty_axes(self):
        result = critic.audit_report_axis_depth(self._report())
        self.assertIn("المحاور الفريدة التي عُثر على عناوينها: 20 من 20", result)
        self.assertIn("محاور ظهرت فيها العناصر الأربعة صراحة: 20", result)
        self.assertNotIn("محاور تحتاج مراجعة اكتمال عناصرها", result)

    def test_flags_missing_evidence_and_effect_labels_per_axis(self):
        report = self._report().replace("الشاهد: «شاهد نصي واضح»", "", 1).replace("الأثر: يوضح أثر الاختيار.", "", 1)
        result = critic.audit_report_axis_depth(report)
        self.assertIn("المعجم والدقة الدلالية: ينقص ظهور الشاهد، الأثر", result)

    def test_accepts_explicit_non_applicability_without_forcing_analysis(self):
        report = self._report().replace(
            "الحكم: حكم محدد.\nالشاهد: «شاهد نصي واضح»\nالتحليل: يفسر الشاهد الحكم.\nالأثر: يوضح أثر الاختيار.",
            "لا ينطبق هذا المحور على جنس النص، لسبب محدد.",
            1,
        )
        result = critic.audit_report_axis_depth(report)
        self.assertIn("محاور صرّح التقرير بعدم انطباقها: 1", result)

    def test_does_not_claim_that_label_presence_proves_quality(self):
        result = critic.audit_report_axis_depth(self._report())
        self.assertIn("لا يقيس وحده صحة الاستدلال أو قوته", result)

    def test_duplicate_axis_heading_is_not_counted_as_an_extra_axis(self):
        report = self._report() + "\n1. " + critic._CRITIQUE_AXIS_TITLES[0] + "\nنص مكرر."
        result = critic.audit_report_axis_depth(report)
        self.assertIn("المحاور الفريدة التي عُثر على عناوينها: 20 من 20", result)
        self.assertIn("عناوين محاور مكررة لم تُحتسب مرتين: 1", result)


class ReportStructureAuditTests(unittest.TestCase):
    def test_detects_all_twenty_named_axes_and_three_voices(self):
        report = "\n".join(
            f"{index}. {title}"
            for index, title in enumerate(critic._CRITIQUE_AXIS_TITLES, 1)
        )
        report += "\nالناقد الأكاديمي\nالناقد المبدع\nالناقد الخصم"
        result = critic.audit_report_structure(report)
        self.assertIn("عناوين المحاور التي عُثر عليها: 20 من 20", result)
        self.assertIn("ظهرت إشارات الأصوات النقدية الثلاثة", result)

    def test_reports_missing_axis_titles_without_claiming_content_is_absent(self):
        report = "\n".join(critic._CRITIQUE_AXIS_TITLES[:-1])
        result = critic.audit_report_structure(report)
        self.assertIn("عناوين المحاور التي عُثر عليها: 19 من 20", result)
        self.assertIn("التفرد وما يميز النص فعلياً", result)
        self.assertIn("ليست حكماً بأن المحتوى غائب", result)

    def test_normalizes_arabic_diacritics_and_heading_numbering(self):
        report = "## ١- المُعْجَم والدِّقّة الدلالية"
        result = critic.audit_report_structure(report)
        self.assertIn("عناوين المحاور التي عُثر عليها: 1 من 20", result)


class LongFormFinalPromptTests(unittest.TestCase):
    def test_final_prompt_requires_the_same_twenty_axes_and_report_sections(self):
        prompt = critic.build_longform_final_prompt("رواية", "بحثي موسع", "خريطة أدلة")
        for title in critic._CRITIQUE_AXIS_TITLES:
            self.assertIn(title, prompt)
        self.assertIn("القراءات الثلاث", prompt)
        self.assertIn("المواجهة والتركيب", prompt)
        self.assertIn("خريطة أدلة", prompt)
        self.assertIn("شاهداً دقيقاً", prompt)

    def test_rhythm_axis_does_not_include_meter_classification(self):
        prompt = critic.build_longform_final_prompt("قصيدة نثر", "شامل", "مذكرة")
        self.assertIn("الإيقاع والتنظيم الصوتي", prompt)
        self.assertNotIn("الوزن", prompt)
        self.assertNotIn("البحر الشعري", prompt)



class FinalReportEvidenceAuditTests(unittest.TestCase):
    def test_marks_exact_source_quotes_as_verified_with_offsets(self):
        source = "مطلع النص، ثم «نافذة مفتوحة» في آخر السطر."
        report = "يرتكز التحليل على «نافذة مفتوحة»."
        result = critic.audit_report_quoted_evidence(source, report)
        self.assertIn("مقاطع مطابقة حرفياً: 1", result)
        self.assertIn("موضع الأحرف", result)
        self.assertNotIn("لم تطابق النص حرفياً: 1", result)

    def test_flags_unmatched_quotes_for_review_without_calling_them_fabricated(self):
        source = "هذا هو النص الأصلي."
        report = "تظهر عبارة «المعنى المفقود» في القراءة."
        result = critic.audit_report_quoted_evidence(source, report)
        self.assertIn("مقاطع لم تطابق النص حرفياً: 1", result)
        self.assertIn("تحتاج المقاطع التالية إلى مراجعة", result)
        self.assertNotIn("مختلقة", result)

    def test_deduplicates_repeated_quote_spans(self):
        source = "تتكرر عبارة «صوت بعيد» في النص."
        report = "«صوت بعيد» ثم «صوت بعيد»."
        result = critic.audit_report_quoted_evidence(source, report)
        self.assertIn("مقاطع مطابقة حرفياً: 1", result)

    def test_handles_reports_without_quoted_passages(self):
        result = critic.audit_report_quoted_evidence("نص أصلي", "قراءة بلا اقتباسات.")
        self.assertIn("لم يتضمن التقرير مقاطع مقتبسة صريحة", result)



class CrossTextualTransformationPromptTests(unittest.TestCase):
    def test_chunk_prompt_tracks_transformation_seeds_not_only_repetition(self):
        prompt = critic._chunk_prompt("رواية", "شامل", 1, 3, "نص")
        self.assertIn("بذور التحول لا مجرد التكرار", prompt)
        self.assertIn("تكرار لفظي عابر، ولازمة مقصودة، وصورة متحولة", prompt)
        self.assertIn("بين قول الشخصية وفعلها", prompt)

    def test_reduction_prompt_preserves_transformation_paths_across_groups(self):
        prompt = critic._reduce_prompt("رواية", "شامل", ["مذكرة"], 1, 2)
        self.assertIn("مسارات التحول", prompt)
        self.assertIn("نقطة الظهور الأولى", prompt)
        self.assertIn("لا تسقط معلومة فريدة", prompt)

    def test_final_prompt_distinguishes_repetition_from_transformed_image(self):
        prompt = critic.build_longform_final_prompt("رواية", "بحثي موسع", "خريطة")
        self.assertIn("مسارات التحول داخل النص", prompt)
        self.assertIn("عودة لفظية", prompt)
        self.assertIn("لازمة بنائية", prompt)
        self.assertIn("صورة أو فكرة متحولة", prompt)
        self.assertIn("الفجوات والتوترات المنتجة", prompt)
        self.assertIn("لا تنسب التحول إلى نية الكاتب", prompt)


class GeminiResponseTests(unittest.TestCase):
    def test_extracts_text_from_model_output_steps(self):
        payload = {
            "steps": [
                {"type": "other", "content": [{"type": "text", "text": "ignore"}]},
                {"type": "model_output", "content": [
                    {"type": "text", "text": "مذكرة أولى"},
                    {"type": "image", "text": "ignore"},
                    {"type": "text", "text": "مذكرة ثانية"},
                ]},
            ]
        }
        self.assertEqual(
            critic._extract_text(payload),
            "مذكرة أولى\n\nمذكرة ثانية"
        )

    def test_uses_output_text_fallback(self):
        self.assertEqual(
            critic._extract_text({"output_text": "نتيجة بديلة"}),
            "نتيجة بديلة"
        )

    def test_ignores_malformed_steps_and_content_items(self):
        payload = {
            "steps": [
                None,
                "not-an-object",
                {"type": "model_output", "content": [None, "bad", {"type": "text", "text": "نتيجة سليمة"}]},
            ]
        }
        self.assertEqual(critic._extract_text(payload), "نتيجة سليمة")

    def test_non_object_response_has_no_extractable_text(self):
        self.assertEqual(critic._extract_text(["unexpected"]), "")

    @patch.object(critic.requests, "post")
    def test_retries_rate_limit_then_returns_success(self, post):
        first = unittest.mock.Mock(status_code=429)
        second = unittest.mock.Mock(status_code=200)
        second.json.return_value = {"output_text": "نجاح"}
        post.side_effect = [first, second]
        with patch.object(critic.time, "sleep"):
            result = critic._call_gemini("key", "gemini-test", "system", "prompt")
        self.assertEqual(result, "نجاح")
        self.assertEqual(post.call_count, 2)

    @patch.object(critic.requests, "post")
    def test_falls_back_after_service_unavailable(self, post):
        unavailable = unittest.mock.Mock(status_code=503)
        unavailable.json.return_value = {"error": {"message": "busy"}}
        success = unittest.mock.Mock(status_code=200)
        success.json.return_value = {"output_text": "fallback result"}
        post.side_effect = [unavailable, unavailable, success]
        with patch.object(critic.time, "sleep"):
            result = critic._call_gemini("key", "gemini-test", "system", "prompt")
        self.assertEqual(result, "fallback result")
        self.assertEqual(post.call_count, 3)
        self.assertEqual(post.call_args.kwargs["json"]["model"], "gemini-3.1-flash-lite")

    @patch.object(critic.requests, "post")
    def test_invalid_json_response_is_rejected_cleanly(self, post):
        response = unittest.mock.Mock(status_code=200)
        response.json.side_effect = ValueError("invalid json")
        post.return_value = response
        with self.assertRaisesRegex(critic.LongFormAnalysisError, "JSON"):
            critic._call_gemini("key", "gemini-test", "system", "prompt")

    @patch.object(critic.requests, "post")
    def test_non_object_json_response_is_rejected_cleanly(self, post):
        response = unittest.mock.Mock(status_code=200)
        response.json.return_value = ["unexpected"]
        post.return_value = response
        with self.assertRaisesRegex(critic.LongFormAnalysisError, "غير متوقعة"):
            critic._call_gemini("key", "gemini-test", "system", "prompt")

    @patch.object(critic.requests, "post")
    def test_empty_model_response_is_rejected(self, post):
        response = unittest.mock.Mock(status_code=200)
        response.json.return_value = {"steps": []}
        post.return_value = response
        with self.assertRaises(critic.LongFormAnalysisError):
            critic._call_gemini("key", "gemini-test", "system", "prompt")




class CreativeFingerprintPromptTests(unittest.TestCase):
    def test_chunk_prompt_collects_converging_specificity_clues(self):
        prompt = critic._chunk_prompt("قصيدة", "شامل", 1, 2, "نص")
        self.assertIn("مؤشرات الخصوصية النصية", prompt)
        self.assertIn("لا تعلن التفرد من شاهد منفرد", prompt)

    def test_reduction_preserves_familiar_vs_distinctive_combinations(self):
        prompt = critic._reduce_prompt("قصيدة", "شامل", ["مذكرة"], 1, 1)
        self.assertIn("مميزاً في طريقة تركيبه", prompt)
        self.assertIn("لا تحوّل فرضية مبكرة إلى حكم ثابت", prompt)

    def test_final_prompt_requires_evidence_based_relative_fingerprint_not_absolute_novelty(self):
        prompt = critic.build_longform_final_prompt("رواية", "بحثي موسع", "خريطة")
        self.assertIn("البصمة الإبداعية للنص", prompt)
        self.assertIn("اختبار الاستبدال", prompt)
        self.assertIn("ليس إثباتاً للجدة المطلقة", prompt)
        self.assertIn("لا تمنح درجات رقمية للأصالة", prompt)


class ArgumentTraceabilityPromptTests(unittest.TestCase):
    def test_chunk_prompt_captures_warrant_scope_and_counterevidence(self):
        prompt = critic._chunk_prompt("رواية", "شامل", 1, 3, "نص")
        self.assertIn("سلسلة الاستدلال", prompt)
        self.assertIn("المعيار الذي يربطه بالحكم", prompt)
        self.assertIn("أوسع من دليله", prompt)

    def test_reduction_preserves_cross_axis_conflicts_and_reasoning_links(self):
        prompt = critic._reduce_prompt("رواية", "شامل", ["مذكرة"], 1, 2)
        self.assertIn("سلاسل الاستدلال للأحكام الجوهرية", prompt)
        self.assertIn("الأحكام المتقاربة أو المتعارضة بين المحاور", prompt)
        self.assertIn("اختلاف الوظيفة أو الزمن أو المنظور", prompt)

    def test_final_prompt_audits_evidence_to_claim_links_without_forced_contradictions(self):
        prompt = critic.build_longform_final_prompt("رواية", "بحثي موسع", "خريطة")
        self.assertIn("سلسلة الاستدلال واتساق الأحكام", prompt)
        self.assertIn("ما يثبت الحكم من شاهد ينسجم معه فحسب", prompt)
        self.assertIn("لا تنتج قائمة آلية بكل اختلاف", prompt)
        self.assertIn("لا تمنح درجات رقمية لقوة الاستدلال", prompt)


class ThesisFalsificationPromptTests(unittest.TestCase):
    def test_chunk_prompt_preserves_local_counterevidence(self):
        prompt = critic._chunk_prompt("رواية", "شامل", 1, 3, "نص")
        self.assertIn("أقوى شاهد قد يحدّ أو ينقض", prompt)
        self.assertIn("لا تنتقِ اعتراضاً ضعيفاً", prompt)

    def test_reduction_prompt_retains_counterevidence_and_scope_limits(self):
        prompt = critic._reduce_prompt("رواية", "شامل", ["مذكرة"], 1, 2)
        self.assertIn("الشواهد المضادة للأطروحات الأولية", prompt)
        self.assertIn("ينقض الحكم أو يضيّق نطاقه", prompt)

    def test_final_prompt_requires_a_real_falsification_test(self):
        prompt = critic.build_longform_final_prompt("رواية", "بحثي موسع", "خريطة أدلة")
        self.assertIn("اختبار الأطروحة المضاد", prompt)
        self.assertIn("أقوى شاهد قد ينقضها", prompt)
        self.assertIn("عدّلها أو اتركها غير محسومة", prompt)
        self.assertIn("لا تصطنع شاهداً مضاداً", prompt)

    def test_chunk_prompt_tracks_assumptions_and_epistemic_tensions(self):
        prompt = critic._chunk_prompt("رواية", "شامل", 1, 3, "نص")
        self.assertIn("الافتراضات الفكرية", prompt)
        self.assertIn("التوترات المعرفية", prompt)
        self.assertIn("لا تصنف الصمت أو الغياب دلالة", prompt)

    def test_reduction_prompt_preserves_assumptions_and_alternative_tests(self):
        prompt = critic._reduce_prompt("رواية", "شامل", ["مذكرة"], 1, 2)
        self.assertIn("الافتراضات الفكرية الصريحة والضمنية", prompt)
        self.assertIn("القراءات البديلة التي قد تضعف الافتراضات", prompt)
        self.assertIn("الرؤية الفكرية المتكونة", prompt)

    def test_final_prompt_requires_assumption_and_epistemic_tension_analysis(self):
        prompt = critic.build_longform_final_prompt("رواية", "بحثي موسع", "خريطة أدلة")
        self.assertIn("الافتراضات الفكرية الخفية", prompt)
        self.assertIn("التوترات المعرفية", prompt)
        self.assertIn("الرؤية التي ينتجها النص", prompt)
        self.assertIn("لا تجعل كل ما لم يذكره النص نقصاً", prompt)





if __name__ == "__main__":
    unittest.main()
