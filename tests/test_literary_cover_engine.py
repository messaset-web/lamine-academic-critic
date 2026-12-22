import base64
import xml.etree.ElementTree as ET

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


def test_cover_options_are_three_distinct_motifs():
    from literary_cover_engine import create_literary_cover_options
    manuscript = ("تتكرر النافذة والذاكرة والجذور والمرآة في هذا النص عن الهوية والاغتراب. " * 12)
    options = create_literary_cover_options(manuscript, title="اختبار")
    assert len(options) == 3
    assert len({item["motif"] for item in options}) == 3
    assert len({item["data_uri"] for item in options}) == 3
    assert {item["composition"] for item in options} == {"centred", "upper", "lower"}
    assert all(item["data_uri"].startswith("data:image/svg+xml;base64,") for item in options)


def test_generated_cover_svg_is_well_formed_and_contains_engraving():
    from literary_cover_engine import create_literary_cover
    manuscript = ("تتكرر النافذة والزجاج والانعكاس في هذا النص عن العزلة. " * 12)
    result = create_literary_cover(manuscript, title="اختبار", motif_id="window")
    svg = base64.b64decode(result["data_uri"].split(",", 1)[1]).decode("utf-8")
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")
    assert "M585 600" in svg
    assert "M105 110 H895" in svg


def test_cover_svg_has_no_external_resources_or_executable_markup():
    manuscript = ("تتشابك الذاكرة والهوية والمرآة في هذا النص الفلسفي. " * 12)
    result = create_literary_cover(manuscript, motif_id="mirror")
    svg = base64.b64decode(result["data_uri"].split(",", 1)[1]).decode("utf-8")
    root = ET.fromstring(svg)
    forbidden = {"script", "foreignObject", "image", "iframe"}
    for element in root.iter():
        assert element.tag.rsplit("}", 1)[-1] not in forbidden
        for name, value in element.attrib.items():
            assert not name.lower().startswith("on")
            assert "http://" not in value or name == "xmlns"
            assert "https://" not in value
    assert "translate(" in svg and "rotate(" in svg
    assert result["composition"] in {"centred", "upper", "lower"}


def test_composition_layout_is_deterministic_and_reported():
    manuscript = ("تتكرر العزلة والنافذة والظل في صفحات هذا العمل الأدبي. " * 14)
    first = create_literary_cover(manuscript, title="العبور", motif_id="window")
    second = create_literary_cover(manuscript, title="العبور", motif_id="window")
    assert first["composition"] in {"centred", "upper", "lower"}
    assert first["composition"] == second["composition"]
    assert first["data_uri"] == second["data_uri"]



def test_arabic_normalisation_ignores_diacritics_and_alef_variants():
    from literary_cover_engine import _normalise
    assert _normalise("إِنْعِكَاس") == _normalise("انعكاس")
    assert _normalise("آثار") == _normalise("اثار")


def test_title_signal_can_strengthen_a_motif_without_changing_source_text():
    from literary_cover_engine import _motif_score, _sample_sections, _MOTIFS
    manuscript = "هذا نص طويل يتناول الذات والوعي والشك والحقيقة. " * 8
    sections = _sample_sections(manuscript)
    mirror = next(item for item in _MOTIFS if item["id"] == "mirror")
    plain_score = _motif_score(mirror, sections, "", "")
    title_score = _motif_score(mirror, sections, "مرآة الذات", "")
    assert title_score > plain_score



def test_cover_options_have_three_distinct_interpretive_lenses():
    from literary_cover_engine import create_literary_cover_options
    manuscript = (
        "بين الداخل والخارج تتنازع الذاكرة والنسيان، ويختبئ الظاهر خلف قناع من الصمت. "
        "يسأل النص عن الحقيقة والوهم والحرية والقيد، وعن المعنى الذي لا يظهر كاملاً. "
    ) * 10
    first = create_literary_cover_options(manuscript, title="مرآة المعنى")
    second = create_literary_cover_options(manuscript, title="مرآة المعنى")
    assert [item["reading_role"] for item in first] == ["core", "tension", "counter"]
    assert len({item["reading_label"] for item in first}) == 3
    assert all(item["reading_description"] for item in first)
    assert [item["motif"] for item in first] == [item["motif"] for item in second]
    assert [item["data_uri"] for item in first] == [item["data_uri"] for item in second]


def test_reading_roles_change_the_actual_visual_language_not_only_the_label():
    from literary_cover_engine import create_literary_cover_options
    manuscript = ("بين الحقيقة والوهم، يتنازع الداخل والخارج والظاهر والخفي في هذا العمل. " * 10)
    options = create_literary_cover_options(manuscript, title="اختبار القراءة")
    svg_by_role = {
        item["reading_role"]: base64.b64decode(item["data_uri"].split(",", 1)[1]).decode("utf-8")
        for item in options
    }
    assert "ellipse cx=\"500\" cy=\"560\"" in svg_by_role["core"]
    assert "M245 360 C365 420" in svg_by_role["tension"]
    assert "M535 205 C735 245" in svg_by_role["counter"]
    assert len(set(svg_by_role.values())) == 3
    assert all(item["reading_role"] in {"core", "tension", "counter"} for item in options)


def test_semantic_opposition_changes_artwork_and_is_reported_safely():
    from literary_cover_engine import create_literary_cover
    manuscript = ("تتنازع الحقيقة والوهم في الوعي، وتعود الحقيقة أمام الوهم في كل فصل. " * 8)
    result = create_literary_cover(manuscript, title="اختبار")
    svg = base64.b64decode(result["data_uri"].split(",", 1)[1]).decode("utf-8")
    assert result["visual_tension"] == "الحقيقة والوهم"
    assert "M330 300 C650 460 350 650 670 900" in svg
    assert "الحقيقة والوهم" not in svg

def test_semantic_trace_is_absent_when_no_opposition_is_detected():
    from literary_cover_engine import create_literary_cover
    result = create_literary_cover("هذا نص تأملي هادئ يتحدث عن تفاصيل يومية ومشاهد عابرة. " * 8)
    assert result["visual_tension"] == ""



def test_structural_treatment_changes_the_central_motif_geometry():
    from literary_cover_engine import create_literary_cover
    split = ("تتكرر الحقيقة والوهم والحضور والغياب في صراع الوعي. " * 10)
    compressed = ("يتكرر الصمت والكلام والحياة والموت في النص. " * 10)
    first = create_literary_cover(split, title="اختبار", motif_id="mirror")
    second = create_literary_cover(compressed, title="اختبار", motif_id="mirror")
    first_svg = base64.b64decode(first["data_uri"].split(",", 1)[1]).decode("utf-8")
    second_svg = base64.b64decode(second["data_uri"].split(",", 1)[1]).decode("utf-8")
    assert first["structural_treatment"] == "انشطار"
    assert second["structural_treatment"] == "انضغاط"
    assert first_svg != second_svg
    assert "skewX(" in first_svg and "scale(" in first_svg
    assert "الحقيقة والوهم" not in first_svg
    assert "تتكرر" not in first_svg


def test_structural_treatment_is_bounded_and_deterministic():
    from literary_cover_engine import _sample_sections, _structural_deformation
    manuscript = ("تتنازع الحرية والقيد في الداخل والخارج. " * 12)
    first = _structural_deformation(_sample_sections(manuscript))
    second = _structural_deformation(_sample_sections(manuscript))
    assert first == second
    sx, sy, skew, dx, dy, label = first
    assert .85 <= sx <= 1.15
    assert .9 <= sy <= 1.15
    assert -3 <= skew <= 3
    assert -20 <= dx <= 25
    assert -20 <= dy <= 15
    assert label in {"انشطار", "انفتاح", "امتداد", "انضغاط", "توازن"}



def test_motif_specific_engraving_adds_distinct_fine_hatching():
    from literary_cover_engine import create_literary_cover
    manuscript = ("تتكرر النافذة والظل والجذر والمرآة في قراءة الوعي والذاكرة. " * 10)
    outputs = {}
    for motif in ("window", "roots", "vessel", "threshold", "mirror", "seed"):
        result = create_literary_cover(manuscript, motif_id=motif)
        svg = base64.b64decode(result["data_uri"].split(",", 1)[1]).decode("utf-8")
        root = ET.fromstring(svg)
        outputs[motif] = svg
        assert 'stroke-width=".72"' in svg
        assert len(list(root.iter())) > 20
        assert "تتكرر" not in svg
    assert len(set(outputs.values())) == 6


def test_engraving_is_deterministic_and_changes_with_structural_treatment():
    from literary_cover_engine import create_literary_cover
    manuscript_a = ("تتنازع الحقيقة والوهم والحضور والغياب في كل فصل. " * 10)
    manuscript_b = ("يتكرر الصمت والكلام والحياة والموت في كل فصل. " * 10)
    a1 = create_literary_cover(manuscript_a, motif_id="mirror")
    a2 = create_literary_cover(manuscript_a, motif_id="mirror")
    b = create_literary_cover(manuscript_b, motif_id="mirror")
    assert a1["data_uri"] == a2["data_uri"]
    assert a1["data_uri"] != b["data_uri"]


def test_depth_layer_adds_subtle_motif_shadow_and_composition_specific_space():
    from literary_cover_engine import create_literary_cover
    manuscript = ("تتكرر النافذة والظل والعبور والذاكرة في هذا النص التأملي. " * 12)
    centred = create_literary_cover(manuscript, motif_id="window", composition_id="centred")
    upper = create_literary_cover(manuscript, motif_id="window", composition_id="upper")
    centred_svg = base64.b64decode(centred["data_uri"].split(",", 1)[1]).decode("utf-8")
    upper_svg = base64.b64decode(upper["data_uri"].split(",", 1)[1]).decode("utf-8")
    assert 'stroke-width="8"' in centred_svg
    assert 'opacity="0.045"' in centred_svg or 'opacity="0.053"' in centred_svg or 'opacity="0.061"' in centred_svg
    assert "M575 245 C735 330" in centred_svg
    assert "M250 1120 C390 1080" in centred_svg
    assert "M250 1010 C390 970" in upper_svg
    assert centred_svg != upper_svg


def test_depth_layer_is_deterministic_and_uses_only_fixed_svg_geometry():
    from literary_cover_engine import create_literary_cover
    manuscript = ("تتنازع الحقيقة والوهم في الذاكرة والوعي. " * 12)
    first = create_literary_cover(manuscript, motif_id="mirror", composition_id="lower")
    second = create_literary_cover(manuscript, motif_id="mirror", composition_id="lower")
    svg = base64.b64decode(first["data_uri"].split(",", 1)[1]).decode("utf-8")
    ET.fromstring(svg)
    assert first["data_uri"] == second["data_uri"]
    assert "M555 175 C735 250" in svg
    assert "https://" not in svg
    assert "<script" not in svg


def test_reading_lens_focal_geometry_adapts_to_the_selected_motif():
    from literary_cover_engine import create_literary_cover
    manuscript = ("يتكرر السؤال عن الحقيقة والوهم والذاكرة والغياب في هذا النص. " * 12)
    results = {
        role: create_literary_cover(manuscript, motif_id="window", reading_role=role)
        for role in ("core", "tension", "counter")
    }
    svgs = {
        role: base64.b64decode(result["data_uri"].split(",", 1)[1]).decode("utf-8")
        for role, result in results.items()
    }
    for svg in svgs.values():
        ET.fromstring(svg)
        assert "cx=\"610\" cy=\"610\"" in svg
        assert "https://" not in svg
        assert "<script" not in svg
    assert "rx=\"82\" ry=\"112\"" in svgs["core"]
    assert "M505 532 L715 688" in svgs["tension"]
    assert "M638 492 C760 555 755 705 630 740" in svgs["counter"]
    assert len(set(svgs.values())) == 3
