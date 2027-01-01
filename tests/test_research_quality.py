import unittest

from research_quality import classify_research_source, rank_research_sources


class EvidenceRoleTests(unittest.TestCase):
    def test_primary_text_is_distinguished_from_secondary_discussion(self):
        result = classify_research_source({
            "title": "ديوان الشاعر: النص الكامل للقصائد",
            "page_content": "النص الكامل للديوان في طبعة محققة.",
            "page_status": "accessible",
        })
        self.assertEqual(result["evidence_role"], "نص أصلي أو طبعة محققة محتملة")
        self.assertIn("فحص الطبعة", result["evidence_use_note"])

    def test_research_article_requires_document_signals_not_domain_name(self):
        result = classify_research_source({
            "title": "تحولات الرمز في الشعر الحديث",
            "page_content": "الملخص. الكلمات المفتاحية. منهجية البحث. نتائج الدراسة. المراجع.",
            "domain": "ordinary.example",
            "page_status": "accessible",
        })
        self.assertEqual(result["evidence_role"], "دراسة أو مقالة بحثية محتملة")
        self.assertIn("لا تُعدّ الدورية محكّمة", result["evidence_use_note"])

    def test_thesis_and_journal_metadata_are_distinguished(self):
        thesis = classify_research_source({
            "title": "أطروحة حول الفلسفة",
            "page_content": "رسالة دكتوراه مقدمة إلى الجامعة.",
            "page_status": "accessible",
        })
        article = classify_research_source({
            "title": "مقالة",
            "page_content": "نص الدراسة",
            "journal": "مجلة الدراسات الإنسانية",
            "volume": "12",
            "page_status": "accessible",
        })
        self.assertEqual(thesis["evidence_priority"], 1)
        self.assertEqual(article["evidence_priority"], 2)

    def test_doi_and_educational_domain_do_not_prove_peer_review(self):
        result = classify_research_source({
            "title": "مادة عن الفلسفة",
            "page_content": "نص عام.",
            "domain": "philosophy.edu",
            "doi": "10.1234/example",
            "page_status": "accessible",
        })
        self.assertEqual(result["peer_review_status"], "التحكيم غير مثبت في البيانات المتاحة")

    def test_explicit_peer_review_claim_is_attributed_not_independently_verified(self):
        result = classify_research_source({
            "title": "مقالة في مجلة محكمة",
            "page_content": "تصرح المجلة بأنها peer-reviewed.",
            "page_status": "accessible",
        })
        self.assertIn("يذكر النص", result["peer_review_status"])
        self.assertIn("لم يُتحقق منها مستقلاً", result["peer_review_status"])

    def test_unreadable_source_cannot_support_attribution(self):
        result = classify_research_source({
            "title": "بحث",
            "author": "اسم وارد في الفهرس",
            "page_status": "unavailable",
        })
        self.assertIn("تعذر فحص المحتوى", result["attribution_status"])

    def test_current_research_prioritizes_readable_journalism_for_current_updates(self):
        sources = [
            {"title": "دراسة أكاديمية", "page_content": "الملخص والمنهجية والنتائج", "page_status": "accessible"},
            {"title": "خبر ثقافي", "page_content": "خبر ثقافي عن معرض الكتاب", "page_status": "accessible"},
        ]
        ranked = rank_research_sources("أحدث أخبار معرض الكتاب اليوم", sources)
        self.assertEqual(ranked[0]["evidence_role"], "مادة صحفية أو خبرية")

    def test_bibliography_research_prioritizes_books(self):
        sources = [
            {"title": "دراسة", "page_content": "الملخص والمنهجية والنتائج", "page_status": "accessible"},
            {"title": "كتاب", "page_content": "ISBN 978-0-306-40615-7", "isbn": "9780306406157", "page_status": "accessible"},
        ]
        ranked = rank_research_sources("ببليوغرافيا كتب الفلسفة", sources)
        self.assertEqual(ranked[0]["evidence_role"], "كتاب أو فصل من كتاب محتمل")

    def test_ranking_prioritizes_readable_role_not_domain_or_raw_relevance(self):
        sources = [
            {
                "title": "مقال عام",
                "page_content": "رأي",
                "page_status": "accessible",
                "_relevance_score": 99,
            },
            {
                "title": "نص أصلي",
                "page_content": "النص الكامل للديوان في طبعة محققة",
                "page_status": "accessible",
                "_relevance_score": 20,
            },
            {
                "title": "دراسة غير مقروءة",
                "page_content": "",
                "page_status": "unavailable",
                "journal": "مجلة",
                "_relevance_score": 100,
            },
        ]
        ranked = rank_research_sources("الشعر", sources)
        self.assertEqual(ranked[0]["evidence_role"], "نص أصلي أو طبعة محققة محتملة")
        self.assertEqual(ranked[-1]["page_status"], "unavailable")




    def test_criticism_queries_prioritize_research_over_primary_texts(self):
        sources = [
            {
                "title": "النص الكامل للديوان",
                "page_content": "النص الكامل للقصائد في طبعة محققة",
                "page_status": "accessible",
            },
            {
                "title": "دراسة نقدية في بنية الديوان",
                "page_content": "الملخص والمنهجية ونتائج الدراسة والمراجع",
                "page_status": "accessible",
            },
        ]
        ranked = rank_research_sources("دراسة نقدية وتحليل أدبي للديوان", sources)
        self.assertEqual(ranked[0]["evidence_role"], "دراسة أو مقالة بحثية محتملة")

    def test_primary_text_queries_prioritize_original_texts(self):
        sources = [
            {
                "title": "دراسة نقدية",
                "page_content": "الملخص والمنهجية ونتائج الدراسة والمراجع",
                "page_status": "accessible",
            },
            {
                "title": "النص الكامل للقصيدة",
                "page_content": "النص الكامل للقصيدة في طبعة محققة",
                "page_status": "accessible",
            },
        ]
        ranked = rank_research_sources("أريد النص الكامل للقصيدة", sources)
        self.assertEqual(ranked[0]["evidence_role"], "نص أصلي أو طبعة محققة محتملة")

    def test_concept_queries_prioritize_reference_sources(self):
        sources = [
            {
                "title": "دراسة بحثية",
                "page_content": "الملخص والمنهجية ونتائج الدراسة والمراجع",
                "page_status": "accessible",
            },
            {
                "title": "معجم المصطلحات الأدبية",
                "page_content": "معجم يشرح المصطلحات والمفاهيم",
                "page_status": "accessible",
            },
        ]
        ranked = rank_research_sources("تعريف مفهوم التناص", sources)
        self.assertEqual(ranked[0]["evidence_role"], "مرجع أو مادة موسوعية محتملة")


    def test_secondary_article_body_mention_does_not_make_it_primary(self):
        result = classify_research_source({
            "title": "دراسة نقدية في الرواية الجزائرية",
            "page_content": (
                "تتناول الدراسة النص الكامل للرواية بوصفه موضوعاً للتحليل، "
                "وتناقش بنيته السردية وشخصياته ومنهج قراءته. "
                "الملخص والمنهجية ونتائج الدراسة والمراجع."
            ),
            "page_status": "accessible",
        })
        self.assertEqual(result["evidence_role"], "دراسة أو مقالة بحثية محتملة")

    def test_explicit_document_type_can_identify_primary_text(self):
        result = classify_research_source({
            "title": "مختارات شعرية",
            "document_type": "نص أصلي",
            "page_content": "مادة شعرية.",
            "page_status": "accessible",
        })
        self.assertEqual(result["evidence_role"], "نص أصلي أو طبعة محققة محتملة")

    def test_secondary_article_mentioning_critical_edition_is_not_primary(self):
        result = classify_research_source({
            "title": "دراسة في تحقيق النصوص التراثية",
            "page_content": (
                "تشرح الدراسة أهمية الطبعة المحققة في ضبط الروايات، "
                "وتقارن مناهج المحققين. الملخص والمنهجية ونتائج الدراسة."
            ),
            "page_status": "accessible",
        })
        self.assertEqual(result["evidence_role"], "دراسة أو مقالة بحثية محتملة")


    def test_french_academic_article_is_classified_from_document_signals(self):
        result = classify_research_source({
            "title": "Étude de la littérature algérienne contemporaine",
            "page_content": (
                "Résumé. Mots-clés. Méthodologie. Résultats de l'étude. "
                "Références bibliographiques."
            ),
            "page_status": "accessible",
        })
        self.assertEqual(result["evidence_role"], "دراسة أو مقالة بحثية محتملة")

    def test_string_evidence_priority_is_normalized_before_ranking(self):
        ranked = rank_research_sources("دراسة نقدية في الشعر", [
            {
                "title": "مقال عام",
                "page_content": "تعليق عام",
                "page_status": "accessible",
                "evidence_role": "مادة ويب عامة؛ طبيعتها غير محسومة",
                "evidence_priority": "7",
            },
            {
                "title": "دراسة نقدية",
                "page_content": "الملخص والمنهجية ونتائج الدراسة والمراجع",
                "page_status": "accessible",
                "evidence_role": "دراسة أو مقالة بحثية محتملة",
                "evidence_priority": "2",
            },
        ])
        self.assertEqual(ranked[0]["title"], "دراسة نقدية")
        self.assertEqual(ranked[0]["evidence_priority"], 2)

    def test_incomplete_cached_classification_is_rebuilt(self):
        ranked = rank_research_sources("دراسة نقدية في الشعر", [
            {
                "title": "دراسة نقدية",
                "page_content": "الملخص والمنهجية ونتائج الدراسة والمراجع",
                "page_status": "accessible",
                "evidence_role": "تصنيف قديم بلا أولوية",
            },
        ])
        self.assertEqual(ranked[0]["evidence_priority"], 2)
        self.assertEqual(ranked[0]["evidence_role"], "دراسة أو مقالة بحثية محتملة")

    def test_non_finite_relevance_score_does_not_break_stable_ranking(self):
        ranked = rank_research_sources("الشعر", [
            {
                "title": "مادة عامة",
                "page_content": "مادة عامة",
                "page_status": "accessible",
                "_relevance_score": float("nan"),
            },
            {
                "title": "نص أصلي",
                "page_content": "النص الكامل للديوان في طبعة محققة",
                "page_status": "accessible",
                "_relevance_score": 20,
            },
        ])
        self.assertEqual(ranked[0]["title"], "نص أصلي")

    def test_french_peer_review_claim_is_not_treated_as_independently_verified(self):
        result = classify_research_source({
            "title": "Article scientifique",
            "page_content": "Cette revue est une revue à comité de lecture.",
            "page_status": "accessible",
        })
        self.assertIn("لم يُتحقق منها مستقلاً", result["peer_review_status"])


if __name__ == "__main__":
    unittest.main()


    def test_author_queries_prioritize_biographical_and_career_evidence(self):
        sources = [
            {
                "title": "دراسة نقدية في أعمال الروائي",
                "page_content": "الملخص والمنهجية ونتائج الدراسة والمراجع.",
                "page_status": "accessible",
            },
            {
                "title": "السيرة الذاتية والمسيرة الأدبية للروائي",
                "page_content": "Biography and literary career.",
                "page_status": "accessible",
            },
        ]
        ranked = rank_research_sources("سيرة ومسيرة الروائي وأعماله", sources)
        self.assertIn("السيرة الذاتية", ranked[0]["title"])

    def test_movement_queries_prioritize_sources_about_the_movement(self):
        sources = [
            {
                "title": "نص أدبي أصلي",
                "page_content": "النص الكامل للديوان في طبعة محققة.",
                "page_status": "accessible",
            },
            {
                "title": "تاريخ الحركة الرمزية ومدرستها الأدبية",
                "page_content": "دراسة في literary movement والسياق التاريخي.",
                "page_status": "accessible",
            },
        ]
        ranked = rank_research_sources("تاريخ الحركة الرمزية ومدرستها الأدبية", sources)
        self.assertIn("الحركة الرمزية", ranked[0]["title"])

    def test_translation_queries_prioritize_translation_and_reception_sources(self):
        sources = [
            {
                "title": "النص الأصلي للرواية",
                "page_content": "النص الكامل للرواية في طبعة محققة.",
                "page_status": "accessible",
            },
            {
                "title": "ترجمة الرواية وتلقيها في الثقافة العربية",
                "page_content": "دراسة في الترجمة واستقبال العمل.",
                "page_status": "accessible",
            },
        ]
        ranked = rank_research_sources("دراسات الترجمة الأدبية والتلقي", sources)
        self.assertIn("ترجمة الرواية", ranked[0]["title"])

    def test_purpose_matching_never_promotes_unreadable_sources(self):
        sources = [
            {
                "title": "السيرة الذاتية للمؤلف",
                "page_content": "",
                "page_status": "unavailable",
            },
            {
                "title": "دراسة نقدية في المؤلف",
                "page_content": "الملخص والمنهجية ونتائج الدراسة والمراجع.",
                "page_status": "accessible",
            },
        ]
        ranked = rank_research_sources("سيرة المؤلف", sources)
        self.assertEqual(ranked[0]["page_status"], "accessible")
