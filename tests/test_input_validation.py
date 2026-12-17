import unittest

import app as app_module
import rate_limit


class ApiInputValidationTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()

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


class RateLimiterCapacityTests(unittest.TestCase):
    def test_unique_client_keys_cannot_grow_state_without_bound(self):
        limiter = rate_limit.SlidingWindowRateLimiter(
            {"/api/grammar": ((60, 2), (3600, 10))},
            max_tracked_buckets=4,
        )
        limiter.check("/api/grammar", "client-a", now=100)
        limiter.check("/api/grammar", "client-b", now=101)
        limiter.check("/api/grammar", "client-c", now=102)
        self.assertLessEqual(len(limiter._events), 4)
        overflow_short = ("/api/grammar", "__rate_limit_overflow__", 60)
        overflow_long = ("/api/grammar", "__rate_limit_overflow__", 3600)
        self.assertIn(overflow_short, limiter._events)
        self.assertIn(overflow_long, limiter._events)


if __name__ == "__main__":
    unittest.main()
