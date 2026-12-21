import unittest

from flask import Blueprint, Flask, jsonify

import rate_limit


class SlidingWindowRateLimiterTests(unittest.TestCase):
    def test_limits_are_per_client_and_per_endpoint(self):
        limiter = rate_limit.SlidingWindowRateLimiter({
            "/api/grammar": ((60, 2),),
            "/api/dictionary": ((60, 5),),
        })
        self.assertIsNone(limiter.check("/api/grammar", "client-a", now=100))
        self.assertIsNone(limiter.check("/api/grammar", "client-a", now=101))
        blocked = limiter.check("/api/grammar", "client-a", now=102)
        self.assertEqual(blocked["retry_after"], 58)
        self.assertIsNone(limiter.check("/api/grammar", "client-b", now=102))
        self.assertIsNone(limiter.check("/api/dictionary", "client-a", now=102))

    def test_expired_requests_leave_the_window(self):
        limiter = rate_limit.SlidingWindowRateLimiter({
            "/api/grammar": ((10, 1),),
        })
        self.assertIsNone(limiter.check("/api/grammar", "client-a", now=1))
        self.assertIsNotNone(limiter.check("/api/grammar", "client-a", now=2))
        self.assertIsNone(limiter.check("/api/grammar", "client-a", now=11))

    def test_flask_hook_returns_429_and_retry_after(self):
        original_limiter = rate_limit.rate_limiter
        rate_limit.rate_limiter = rate_limit.SlidingWindowRateLimiter({
            "/api/critique": ((60, 2),),
        })
        try:
            app = Flask(__name__)
            blueprint = Blueprint("test_limits", __name__)
            rate_limit.register_api_rate_limits(blueprint)

            @app.post("/api/critique")
            def critique():
                return jsonify({"ok": True})

            app.register_blueprint(blueprint)
            client = app.test_client()
            headers = {"CF-Connecting-IP": "203.0.113.7"}
            self.assertEqual(client.post("/api/critique", headers=headers).status_code, 200)
            self.assertEqual(client.post("/api/critique", headers=headers).status_code, 200)
            blocked = client.post("/api/critique", headers=headers)
            self.assertEqual(blocked.status_code, 429)
            self.assertEqual(blocked.headers.get("Retry-After"), "60")
            self.assertIn("retry_after_seconds", blocked.get_json())
            other_client = client.post(
                "/api/critique", headers={"CF-Connecting-IP": "203.0.113.8"}
            )
            self.assertEqual(other_client.status_code, 200)
        finally:
            rate_limit.rate_limiter = original_limiter


    def test_real_application_enforces_expensive_api_limits(self):
        from app import app as production_app

        original_limiter = rate_limit.rate_limiter
        rate_limit.rate_limiter = rate_limit.SlidingWindowRateLimiter({
            "/api/literary-research": ((60, 2),),
            "/api/extract-document": ((60, 1),),
        })
        try:
            client = production_app.test_client()

            research_headers = {"CF-Connecting-IP": "203.0.113.21"}
            first = client.post("/api/literary-research", json={"query": ""}, headers=research_headers)
            second = client.post("/api/literary-research", json={"query": ""}, headers=research_headers)
            blocked_research = client.post("/api/literary-research", json={"query": ""}, headers=research_headers)
            self.assertEqual(first.status_code, 400)
            self.assertEqual(second.status_code, 400)
            self.assertEqual(blocked_research.status_code, 429)
            self.assertEqual(blocked_research.headers.get("Retry-After"), "60")

            upload_headers = {"CF-Connecting-IP": "203.0.113.22"}
            first_upload = client.post("/api/extract-document", data={}, headers=upload_headers)
            blocked_upload = client.post("/api/extract-document", data={}, headers=upload_headers)
            self.assertEqual(first_upload.status_code, 400)
            self.assertEqual(blocked_upload.status_code, 429)
        finally:
            rate_limit.rate_limiter = original_limiter

if __name__ == "__main__":
    unittest.main()
