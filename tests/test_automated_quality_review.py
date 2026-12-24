import unittest

from scripts.automated_quality_review import extract_patch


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
        self.assertIn("+new_value = 2", extract_patch(answer))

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

    def test_extra_prose_outside_diff_is_rejected(self):
        answer = """Here is the patch:
```diff
--- a/research_quality.py
+++ b/research_quality.py
@@ -1 +1 @@
-old_value = 1
+new_value = 2
```"""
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
