import unittest

from scripts.automated_quality_review import check_runs_state, extract_gemini_text, extract_patch


class GeminiResponseTests(unittest.TestCase):
    def test_complete_text_response_is_accepted(self):
        data = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "NO_CHANGE"}]}}]}
        self.assertEqual(extract_gemini_text(data), "NO_CHANGE")

    def test_truncated_response_is_rejected(self):
        data = {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "partial"}]}}]}
        with self.assertRaises(ValueError):
            extract_gemini_text(data)

    def test_safety_block_is_rejected(self):
        data = {"promptFeedback": {"blockReason": "SAFETY"}, "candidates": []}
        with self.assertRaises(ValueError):
            extract_gemini_text(data)

    def test_missing_candidate_is_rejected(self):
        with self.assertRaises(ValueError):
            extract_gemini_text({"candidates": []})

    def test_empty_candidate_text_is_rejected(self):
        data = {"candidates": [{"finishReason": "STOP", "content": {"parts": []}}]}
        with self.assertRaises(ValueError):
            extract_gemini_text(data)


class CheckRunsStateTests(unittest.TestCase):
    REQUIRED = ("test (3.10)", "test (3.11)", "test (3.14)",
                "Test and (on schedule/manual run) improve safely")

    def checks(self, *, status="completed", conclusion="success"):
        return [{"name": name, "status": status, "conclusion": conclusion}
                for name in self.REQUIRED]

    def test_empty_checks_remain_pending(self):
        self.assertEqual(check_runs_state([])[0], "pending")

    def test_missing_required_check_remains_pending(self):
        checks = self.checks()[:-1]
        self.assertEqual(check_runs_state(checks)[0], "pending")

    def test_running_required_check_remains_pending(self):
        checks = self.checks()
        checks[0]["status"] = "in_progress"
        self.assertEqual(check_runs_state(checks)[0], "pending")

    def test_all_required_successful_checks_pass(self):
        self.assertEqual(check_runs_state(self.checks())[0], "success")

    def test_failed_or_skipped_required_check_blocks_merge(self):
        checks = self.checks()
        checks[1]["conclusion"] = "skipped"
        self.assertEqual(check_runs_state(checks)[0], "failure")

    def test_duplicate_required_check_blocks_merge(self):
        checks = self.checks()
        checks.append(dict(checks[0]))
        self.assertEqual(check_runs_state(checks)[0], "failure")


class ExtractPatchTests(unittest.TestCase):
    def test_no_change_is_accepted(self):
        self.assertEqual(extract_patch("NO_CHANGE"), "")

    def test_single_allowed_file_diff_is_accepted(self):
        answer = """```diff
--- a/research_quality.py
+++ b/research_quality.py
@@ -1 +1 @@
-old_value = 1
+new_value = 2
```"""
        patch = extract_patch(answer)
        self.assertIn("+new_value = 2", patch)
        self.assertIn("\n", patch)
        self.assertNotIn("\\n", patch)

    def test_unapproved_file_is_rejected(self):
        answer = """```diff
--- a/app.py
+++ b/app.py
@@ -1 +1 @@
-old_value = 1
+new_value = 2
```"""
        with self.assertRaises(ValueError):
            extract_patch(answer)

    def test_mismatched_file_headers_are_rejected(self):
        answer = """```diff
--- a/research_quality.py
+++ b/source_recovery.py
@@ -1 +1 @@
-old_value = 1
+new_value = 2
```"""
        with self.assertRaises(ValueError):
            extract_patch(answer)

    def test_surrounding_prose_around_single_diff_is_accepted(self):
        answer = """Here is the patch:
```diff
--- a/research_quality.py
+++ b/research_quality.py
@@ -1 +1 @@
-old_value = 1
+new_value = 2
```
This is the only proposed change."""
        self.assertIn("+new_value = 2", extract_patch(answer))

    def test_multiple_diff_blocks_are_rejected(self):
        block = """```diff
--- a/research_quality.py
+++ b/research_quality.py
@@ -1 +1 @@
-old_value = 1
+new_value = 2
```"""
        with self.assertRaises(ValueError):
            extract_patch(block + "\n" + block)

    def test_bare_file_headers_are_normalized(self):
        answer = """\x60\x60\x60diff
--- research_quality.py
+++ research_quality.py
@@ -1 +1 @@
-old_value = 1
+new_value = 2
\x60\x60\x60"""
        patch = extract_patch(answer)
        self.assertIn("--- a/research_quality.py", patch)
        self.assertIn("+++ b/research_quality.py", patch)

    def test_b_prefixed_old_and_new_headers_are_normalized(self):
        answer = """\x60\x60\x60diff
--- b/research_quality.py
+++ b/research_quality.py
@@ -1 +1 @@
-old_value = 1
+new_value = 2
\x60\x60\x60"""
        patch = extract_patch(answer)
        self.assertIn("--- a/research_quality.py", patch)
        self.assertIn("+++ b/research_quality.py", patch)

    def test_path_traversal_is_rejected(self):
        answer = """\x60\x60\x60diff
--- ../research_quality.py
+++ ../research_quality.py
@@ -1 +1 @@
-old_value = 1
+new_value = 2
\x60\x60\x60"""
        with self.assertRaises(ValueError):
            extract_patch(answer)

    def test_incomplete_headers_are_rejected(self):
        answer = """```diff
--- a/research_quality.py
@@ -1 +1 @@
-old_value = 1
+new_value = 2
```"""
        with self.assertRaises(ValueError):
            extract_patch(answer)


if __name__ == "__main__":
    unittest.main()
