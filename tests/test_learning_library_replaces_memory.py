from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_critical_memory_feature_is_removed_from_interface_and_client():
    html = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    app_js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")

    for obsolete in ("criticalMemory", "ذاكرتي النقدية", "memoryList", "saveReport", "exportMemory"):
        assert obsolete not in html
        assert obsolete not in app_js

    assert ".critical-memory" not in css
    assert ".memory-compare" not in css


def test_curriculum_library_replaces_archive_and_is_not_duplicated():
    html = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")

    assert html.count('id="arabicLibrary"') == 1
    assert html.index('id="resultSection"') < html.index('id="arabicLibrary"')
    assert html.index('id="arabicLibrary"') < html.index('id="researchLab"')
    for lesson_control in (
        'id="nahwLessonSelect"',
        'id="sarfLessonSelect"',
        'id="otherArabicLessonSelect"',
        'id="nahwLessonView"',
        'id="sarfLessonView"',
        'id="otherArabicLessonView"',
    ):
        assert html.count(lesson_control) == 1


def test_quick_access_opens_the_curriculum_instead_of_archive():
    app_js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")

    assert "فتح مكتبة الدروس" in app_js
    assert 'section:"arabicLibrary"' in app_js
    assert "فتح ذاكرتي النقدية" not in app_js
    assert "مقارنة نصين نقدياً" not in app_js
