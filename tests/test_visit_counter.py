import os
import tempfile
import unittest
from unittest.mock import patch

import app as app_module
from visit_counter import get_visit_count


class VisitCounterTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.env = patch.dict(
            os.environ,
            {"VISIT_COUNTER_DB": os.path.join(self.temp_dir.name, "visits.sqlite3")},
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = app_module.app.test_client()

    def test_homepage_counts_one_visit_and_refresh_does_not_increment(self):
        first = self.client.get("/")
        self.assertEqual(first.status_code, 200)
        self.assertIn("الزيارات:", first.get_data(as_text=True))
        self.assertEqual(get_visit_count(), 1)

        second = self.client.get("/")
        self.assertEqual(second.status_code, 200)
        self.assertEqual(get_visit_count(), 1)

    def test_new_browser_counts_as_another_visit(self):
        self.client.get("/")
        another_browser = app_module.app.test_client()
        another_browser.get("/")
        self.assertEqual(get_visit_count(), 2)

    def test_head_health_check_does_not_count_as_a_visit(self):
        response = self.client.head("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(get_visit_count(), 0)

    def test_automated_render_check_does_not_count_as_a_visit(self):
        response = self.client.get("/", headers={"User-Agent": "Go-http-client/2.0"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(get_visit_count(), 0)

    def test_visit_cookie_is_http_only_and_limited_to_thirty_minutes(self):
        response = self.client.get("/")
        cookie = response.headers.get("Set-Cookie", "")
        self.assertIn("lamine_visit_seen=1", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("Max-Age=1800", cookie)
