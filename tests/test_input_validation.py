import unittest
from unittest.mock import patch

import app as app_module
import rate_limit


class ApiInputValidationTests(unittest.TestCase):
    def setUp(self):
        self._original_rate_limiter = rate_limit.rate_limiter
        rate_limit.rate_limiter = rate_limit.SlidingWindowRateLimiter()
        self.client = app_module.app.test_client()

    def tearDown(self):
        rate_limit.rate_limiter = self._original_rate_limiter

    @patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"})
    @patch("app.requests.post")
    def test_critique_client_does_not_follow_redirects(self, post):
        post.return_value.status_code = 302
        response = self.client.post(
            "/api/critique",
            json={"text": "هذا نص طويل بما يكفي لاختبار منع التحويل.", "kind": "تحديد النوع تلقائياً", "depth": "شامل"},
        )
        self.assertEqual(response.status_code, 502)
        self.assertFalse(post.call_args.kwargs["allow_redirects"])

    @patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"})
    @patch("app.analyze_long_work", return_value=None)
    @patch("app.requests.post")
    def test_critique_appends_final_quote_audit(self, post, _longform):
        from unittest.mock import Mock
        provider_response = Mock(status_code=200)
        provider_response.json.return_value = {
            "steps": [{
                "type": "model_output",
                "content": [{
                    "type": "text",
                    "text": "يستند التحليل إلى «شاهد مطابق» ويذكر «عنوان غير موجود»."
                }],
            }]
        }
        post.return_value = provider_response
        response = self.client.post(
            "/api/critique",
            json={
                "text": "هذا نص اختباري يحتوي على «شاهد مطابق» ضمن عباراته.",
                "kind": "تحديد النوع تلقائياً",
                "depth": "شامل",
            },
        )
        self.assertEqual(response.status_code, 200)
        report = response.get_json()["report"]
        self.assertIn("فحص اكتمال بنية التقرير", report)
        self.assertIn("فحص الشواهد الحرفية", report)
        self.assertIn("مقاطع مطابقة حرفياً: 1", report)
        self.assertIn("مقاطع لم تطابق النص حرفياً: 1", report)


    @patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"})
    @patch("app.analyze_long_work", return_value="خريطة أدلة كاملة")
    @patch("app.requests.post")
    def test_long_work_uses_same_twenty_axis_final_report_prompt(self, post, _longform):
        from unittest.mock import Mock
        provider_response = Mock(status_code=200)
        provider_response.json.return_value = {"output_text": "تقرير نقدي"}
        post.return_value = provider_response
        response = self.client.post(
            "/api/critique",
            json={
                "text": "هذا نص طويل بما يكفي لاختبار مسار الأعمال الممتدة.",
                "kind": "مقطع روائي",
                "depth": "بحثي موسع",
            },
        )
        self.assertEqual(response.status_code, 200)
        prompt = post.call_args.kwargs["json"]["input"]
        self.assertIn("التشريح التفصيلي للمحاور العشرين", prompt)
        self.assertIn("الإيقاع والتنظيم الصوتي", prompt)
        self.assertIn("القراءات الثلاث", prompt)
        self.assertNotIn("الوزن", prompt)

    def test_system_prompt_requires_independent_post_academic_reading(self):
        from app import SYSTEM_PROMPT
        self.assertIn("طبقة النقد المستقل وما بعد القوالب المدرسية", SYSTEM_PROMPT)
        self.assertIn("نقداً للنقد نفسه", SYSTEM_PROMPT)
        self.assertIn("القراءة التي يفرضها النص", SYSTEM_PROMPT)
        self.assertIn("لا تجعل المحاور العشرين سقفاً للقراءة", SYSTEM_PROMPT)

    def test_critique_rejects_non_object_json(self):
        response = self.client.post("/api/critique", json=["not", "an", "object"])
        self.assertEqual(response.status_code, 400)

    def test_critique_rejects_non_string_fields(self):
        response = self.client.post(
            "/api/critique",
            json={"text": "x" * 25, "kind": ["unexpected"], "depth": "شامل"},
        )
        self.assertEqual(response.status_code, 400)

    def test_critique_rejects_unrecognized_options(self):
        response = self.client.post(
            "/api/critique",
            json={"text": "x" * 25, "kind": "custom", "depth": "شامل"},
        )
        self.assertEqual(response.status_code, 400)

    def test_poet_lookup_rejects_non_string_text(self):
        response = self.client.post("/api/poet-identification", json={"text": {"x": 1}})
        self.assertEqual(response.status_code, 400)

    def test_dictionary_rejects_non_string_fields(self):
        response = self.client.post("/api/dictionary", json={"word": 123, "context": ""})
        self.assertEqual(response.status_code, 400)

    def test_grammar_rejects_non_string_text(self):
        response = self.client.post("/api/grammar", json={"text": ["قرأ", "الطالب"]})
        self.assertEqual(response.status_code, 400)

    def test_security_headers_are_present_on_pages(self):
        response = self.client.get("/")
        self.assertEqual(response.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(response.headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(response.headers.get("Referrer-Policy"), "strict-origin-when-cross-origin")
        self.assertIn("camera=()", response.headers.get("Permissions-Policy", ""))

    def test_api_responses_are_not_cached(self):
        response = self.client.post("/api/dictionary", json={"word": "", "context": ""})
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")


class RateLimiterCapacityTests(unittest.TestCase):
    def test_capacity_refuses_only_new_clients_without_merging_identities(self):
        limiter = rate_limit.SlidingWindowRateLimiter(
            {"/api/grammar": ((60, 2), (3600, 10))},
            max_tracked_buckets=4,
        )
        self.assertIsNone(limiter.check("/api/grammar", "client-a", now=100))
        self.assertIsNone(limiter.check("/api/grammar", "client-b", now=101))
        refused = limiter.check("/api/grammar", "client-c", now=102)
        self.assertTrue(refused["capacity_limited"])
        self.assertLessEqual(len(limiter._events), 4)
        self.assertNotIn(("/api/grammar", "__rate_limit_overflow__", 60), limiter._events)
        # Existing clients retain independent counters even at capacity.
        self.assertIsNone(limiter.check("/api/grammar", "client-a", now=103))
        self.assertEqual(len(limiter._events[("/api/grammar", "client-a", 60)]), 2)

    def test_system_prompt_requires_falsification_of_the_central_critical_thesis(self):
        from app import SYSTEM_PROMPT
        self.assertIn("محرك اختبار الأطروحة المضاد", SYSTEM_PROMPT)
        self.assertIn("أقوى شاهد مضاد", SYSTEM_PROMPT)
        self.assertIn("عدّلها إلى صيغة أضيق", SYSTEM_PROMPT)
        self.assertIn("لا تصطنع اعتراضاً", SYSTEM_PROMPT)

    def test_system_prompt_requires_claim_evidence_warrant_and_cross_axis_consistency(self):
        from app import SYSTEM_PROMPT
        self.assertIn("اختبار سلسلة الاستدلال والاتساق بين المحاور", SYSTEM_PROMPT)
        self.assertIn("هل يثبت الشاهد هذا الحكم، أم ينسجم معه فقط؟", SYSTEM_PROMPT)
        self.assertIn("لا تعتبر اختلاف الأوصاف تناقضاً تلقائياً", SYSTEM_PROMPT)
        self.assertIn("اتساق الأحكام وقوة الاستدلال", SYSTEM_PROMPT)

    def test_system_prompt_requires_hidden_assumption_and_epistemic_tension_analysis(self):
        from app import SYSTEM_PROMPT
        self.assertIn("محرك كشف الافتراضات والتوترات المعرفية", SYSTEM_PROMPT)
        self.assertIn("صريح يعلنه النص، أو ضمني", SYSTEM_PROMPT)
        self.assertIn("ميّز التناقض المنطقي الحقيقي من تعدد الأصوات", SYSTEM_PROMPT)
        self.assertIn("لا تصف كل ما لم يقله النص بأنه نقص", SYSTEM_PROMPT)
        self.assertIn("إعادة بناء الرؤية", SYSTEM_PROMPT)




    def test_report_docx_export_preserves_headings_lists_and_tables(self):
        from io import BytesIO
        from docx import Document

        response = app_module.app.test_client().post(
            "/api/export-report-docx",
            json={
                "title": "تقرير اختباري",
                "report": (
                    "# عنوان التقرير\n\n"
                    "فقرة عربية **بارزة**.\n\n"
                    "- نقطة أولى\n"
                    "1. نقطة مرقمة\n\n"
                    "| المحور | الحكم |\n|---|---|\n| اللغة | متماسكة |"
                ),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("wordprocessingml.document", response.mimetype)
        document = Document(BytesIO(response.data))
        text = "\n".join(paragraph.text for paragraph in document.paragraphs)
        self.assertIn("عنوان التقرير", text)
        self.assertIn("فقرة عربية", text)
        self.assertEqual(len(document.tables), 1)
        self.assertEqual(document.tables[0].cell(1, 0).text, "اللغة")

    def test_report_docx_export_rejects_invalid_or_oversized_input(self):
        invalid = app_module.app.test_client().post("/api/export-report-docx", json={"report": 12, "title": "عنوان"})
        self.assertEqual(invalid.status_code, 400)
        oversized = app_module.app.test_client().post(
            "/api/export-report-docx",
            json={"report": "س" * 450_001, "title": "تقرير"},
        )
        self.assertEqual(oversized.status_code, 413)


if __name__ == "__main__":
    unittest.main()
