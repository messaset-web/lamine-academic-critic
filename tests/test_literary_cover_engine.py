from literary_cover_engine import create_literary_cover


def test_cover_is_self_contained_svg_and_excludes_manuscript_text():
    manuscript = ("تتكرر النافذة والزجاج والانعكاس في هذا النص عن العزلة. " * 12)
    result = create_literary_cover(manuscript, title="اختبار")
    assert result["data_uri"].startswith("data:image/svg+xml;base64,")
    assert result["motif"]
    assert result["concept"]
    assert "تتكرر" not in result["data_uri"]


def test_cover_is_deterministic_for_same_manuscript():
    manuscript = "تتشعب الجذور من أصل واحد، وتتنازع الذاكرة والهوية في هذا العمل. " * 8
    first = create_literary_cover(manuscript, title="الأصل")
    second = create_literary_cover(manuscript, title="الأصل")
    assert first == second


def test_short_manuscript_is_rejected():
    try:
        create_literary_cover("نص قصير")
    except ValueError:
        return
    raise AssertionError("short manuscript should be rejected")
