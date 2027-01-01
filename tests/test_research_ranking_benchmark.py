"""Small deterministic regression benchmark for local literary source ranking.

The corpus is synthetic and intentionally bilingual. It guards ranking behavior
without making network calls or consuming Tavily/Gemini quota. It is not a
claim about real-world search-engine precision.
"""
import unittest

from research_engine import _rank_sources_by_relevance


CASES = [
    {
        "query": "الرواية الجزائرية",
        "relevant": {"dz-novel-1", "dz-novel-2"},
        "sources": [
            {"id": "dz-novel-1", "title": "دراسات الرواية الجزائرية المعاصرة", "content": "تحليل السرد الجزائري"},
            {"id": "dz-novel-2", "title": "الرواية الجزائرية: تحولات الشكل", "content": "قراءة في النص الروائي"},
            {"id": "pal-poetry", "title": "الشعر الفلسطيني الحديث", "content": "الرواية الجزائرية"},
            {"id": "arabic-novel-history", "title": "تاريخ الرواية العربية", "content": "مقارنة الرواية المغربية"},
            {"id": "criticism", "title": "النقد الأدبي المعاصر", "content": "الرواية في الجزائر"},
        ],
    },
    {
        "query": "الشعر الفلسطيني",
        "relevant": {"pal-poetry-1", "pal-poetry-2"},
        "sources": [
            {"id": "pal-poetry-1", "title": "الشعر الفلسطيني الحديث", "content": "تحولات القصيدة الفلسطينية"},
            {"id": "pal-poetry-2", "title": "دراسات في الشعر الفلسطيني المقاوم", "content": "تحليل قصائد"},
            {"id": "dz-novel", "title": "الرواية الجزائرية المعاصرة", "content": "الشعر الفلسطيني"},
            {"id": "arabic-poetry", "title": "الشعر العربي الحديث", "content": "تاريخ القصيدة"},
            {"id": "pal-criticism", "title": "النقد الأدبي الفلسطيني", "content": "دراسات في الشعر"},
        ],
    },
    {
        "query": "littérature algérienne contemporaine",
        "relevant": {"fr-dz-literature-1", "fr-dz-literature-2"},
        "sources": [
            {"id": "fr-dz-literature-1", "title": "Études sur la littérature algérienne contemporaine", "content": "Histoire littéraire et romans algériens"},
            {"id": "fr-dz-literature-2", "title": "La poésie algérienne moderne", "content": "Analyse de la littérature en Algérie"},
            {"id": "fr-paris-novel", "title": "Le roman français contemporain", "content": "Littérature française"},
            {"id": "ar-dz-literature", "title": "الأدب الجزائري المعاصر", "content": "الرواية والشعر في الجزائر"},
            {"id": "fr-general", "title": "Introduction à la critique littéraire", "content": "Théorie et analyse"},
        ],
    },
    {
        "query": "modern Arabic poetry",
        "relevant": {"modern-poetry-1", "modern-poetry-2"},
        "sources": [
            {"id": "modern-poetry-1", "title": "Modern Arabic poetry and its transformations", "content": "A study of contemporary verse"},
            {"id": "modern-poetry-2", "title": "Modern Arabic poetry: forms and voices", "content": "Poets and poetic movements"},
            {"id": "arabic-novels", "title": "Contemporary Arabic novels", "content": "Modern Arabic poetry"},
            {"id": "arabic-criticism", "title": "Arabic literary criticism", "content": "Modern prose and poetry"},
            {"id": "translation", "title": "Poetry in translation", "content": "Modern English poetry"},
        ],
    },
]


def precision_at_k(ranked_ids, relevant_ids, k):
    if k <= 0:
        raise ValueError("k must be positive")
    return sum(item_id in relevant_ids for item_id in ranked_ids[:k]) / k


def reciprocal_rank(ranked_ids, relevant_ids):
    for index, item_id in enumerate(ranked_ids, start=1):
        if item_id in relevant_ids:
            return 1 / index
    return 0.0


class LiteraryRankingBenchmarkTests(unittest.TestCase):
    def test_french_query_matches_french_and_arabic_evidence(self):
        case = next(item for item in CASES if item["query"] == "littérature algérienne contemporaine")
        ranked_ids = [item["id"] for item in _rank_sources_by_relevance(case["query"], case["sources"])]
        self.assertIn(ranked_ids[0], case["relevant"])
        self.assertGreaterEqual(precision_at_k(ranked_ids, case["relevant"], 3), 2 / 3)

    def test_synthetic_multilingual_corpus_meets_precision_and_reciprocal_rank_floor(self):
        precisions = []
        reciprocal_ranks = []

        for case in CASES:
            ranked = _rank_sources_by_relevance(case["query"], case["sources"])
            ranked_ids = [item["id"] for item in ranked]
            precisions.append(precision_at_k(ranked_ids, case["relevant"], 3))
            reciprocal_ranks.append(reciprocal_rank(ranked_ids, case["relevant"]))

        mean_precision_at_3 = sum(precisions) / len(precisions)
        mean_reciprocal_rank = sum(reciprocal_ranks) / len(reciprocal_ranks)

        self.assertGreaterEqual(mean_precision_at_3, 2 / 3)
        self.assertGreaterEqual(mean_reciprocal_rank, 0.75)


if __name__ == "__main__":
    unittest.main()
