import rate_limit
from app import app


def _reset_rate_limiter():
    # Keep each endpoint test independent while exercising production limits.
    with rate_limit.rate_limiter._lock:
        rate_limit.rate_limiter._events.clear()
        rate_limit.rate_limiter._checks = 0


def test_prosody_auto_splits_full_verse_lines():
    _reset_rate_limiter()
    client = app.test_client()
    poem = (
        "قِفَا نَبْكِ مِنْ ذِكْرَى حَبِيبٍ وَمَنْزِلِ * بِسِقْطِ اللِّوَى بَيْنَ الدَّخُولِ فَحَوْمَلِ\n"
        "فَتُوضِحَ فَالْمِقْرَاةِ لَمْ يَعْفُ رَسْمُهَا * لِمَا نَسَجَتْهَا مِنْ جَنُوبٍ وَشَمْأَلِ"
    )
    response = client.post("/api/prosody", json={"text": poem, "mode": "auto"})
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["total_verses"] == 2
    assert len(payload["splits"]) == 2
    assert all(item["sadr"] and item["ajuz"] for item in payload["splits"])
    assert "البحر المكتشف" in payload["report"]


def test_prosody_pairs_separate_hemistich_lines():
    _reset_rate_limiter()
    client = app.test_client()
    poem = (
        "قِفَا نَبْكِ مِنْ ذِكْرَى حَبِيبٍ وَمَنْزِلِ\n"
        "بِسِقْطِ اللِّوَى بَيْنَ الدَّخُولِ فَحَوْمَلِ"
    )
    response = client.post("/api/prosody", json={"text": poem, "mode": "hemistichs"})
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["total_verses"] == 1
    assert payload["splits"][0]["sadr"].startswith("قِفَا")


def test_prosody_rejects_odd_number_of_hemistichs():
    _reset_rate_limiter()
    client = app.test_client()
    response = client.post(
        "/api/prosody",
        json={"text": "هذا صدر بيت\nوهذا عجزه\nوهذا شطر زائد", "mode": "hemistichs"},
    )
    assert response.status_code == 400


def test_reference_poem_reports_meter_and_scansion_for_manual_review():
    _reset_rate_limiter()
    client = app.test_client()
    poem = """وكبرتُ قبل أوانِ عمري فجأةً
حتى غدوتُ أبًا لرعشةِ بالي

لا تكبرُ الأنثى بمرِّ سنينها
بل حين تلتحفُ السُّكوتَ كشالِ

يُتمُ النِّساءِ الرَّاشداتِ مضاعفٌ
فالنُّاسُ تحسبهنَّ في استقلالِ

تمشي الفتاةُ على رصيفِ نهارها
وبصدرها نعشٌ بلا حمَّالِ

إن البيوتَ بغيرِ خطوِ أبٍ بها
خِيمٌ تغالبُ عصفَ كلِّ شِمالِ

كم فرحةٍ جاءت لتطرقَ بابنا
فتراجعت خجلاً من الإقبالِ

حلوى المدينةِ بعد كفِّ أبٍ غدت
ملحًا
فأنَّى الشَّهدُ دونَ دلالِ؟

الموتُ ليس نهايةً،
لكنه سفرٌ يقيمُ بنا بلا ترحالِ

من قال إن الوقتَ يشفي جرحنا؟
بل يجعلُ النقصانَ شبهَ كمالِ

لا يصغرُ الفقدُ القديمُ،
وإنِّما نُخلي له غُرفًا بغيرِ جدالِ

وحدي أشدُّ على يدي في وحشتي
وأعيدُ ترتيبَ الفراغِ حيالي

أمسيتُ للباقين حضنًا دافئًا
صرتُ الملاذَ،
ومن يكونُ ظلالي؟

قاومتُ حتى بتُّ أشبهُ والدي
وأراه يسري في دمي وخصالي

ما عاد يكسرني الغيابُ،
وإنَّما
يبكي ثباتي سائلٌ عن حالي ..."""
    response = client.post("/api/prosody", json={"text": poem, "mode": "auto"})
    assert response.status_code == 200, response.get_json()
    payload = response.get_json()
    assert payload["total_verses"] == 14
    assert payload["homogeneous"] is False
    assert payload["meter"] == "غير متجانس / غير محسوم"
    assert any("لم يتفق التحليل المستقل" in warning for warning in payload["warnings"])

    from prosody_tools import _PROCESSOR
    details = []
    for index, item in enumerate(payload["splits"]):
        result = _PROCESSOR.analyze_verse(item["sadr"], item["ajuz"], verse_index=index)
        details.append({
            "verse": index + 1,
            "sadr": item["sadr"],
            "ajuz": item["ajuz"],
            "meter": result.meter_name_ar,
            "score": result.score,
            "valid": result.is_valid,
            "sadr_pattern": result.sadr.pattern if result.sadr else None,
            "ajuz_pattern": result.ajuz.pattern if result.ajuz else None,
            "errors": result.errors,
            "sadr_arudi": result.sadr.arudi_text if result.sadr else None,
            "ajuz_arudi": result.ajuz.arudi_text if result.ajuz else None,
            "sadr_feet": [foot.to_dict() for foot in result.sadr.feet] if result.sadr else [],
            "ajuz_feet": [foot.to_dict() for foot in result.ajuz.feet] if result.ajuz else [],
            "alternatives": [candidate.to_dict() for candidate in result.alternatives[:5]],
            "forced_kamel": {
                "meter": _PROCESSOR.analyze_verse(item["sadr"], item["ajuz"], forced_meter="kamel", verse_index=index).meter_name_ar,
                "score": _PROCESSOR.analyze_verse(item["sadr"], item["ajuz"], forced_meter="kamel", verse_index=index).score,
                "valid": _PROCESSOR.analyze_verse(item["sadr"], item["ajuz"], forced_meter="kamel", verse_index=index).is_valid,
                "errors": _PROCESSOR.analyze_verse(item["sadr"], item["ajuz"], forced_meter="kamel", verse_index=index).errors,
                "sadr_feet": [foot.to_dict() for foot in _PROCESSOR.analyze_verse(item["sadr"], item["ajuz"], forced_meter="kamel", verse_index=index).sadr.feet] if _PROCESSOR.analyze_verse(item["sadr"], item["ajuz"], forced_meter="kamel", verse_index=index).sadr else [],
                "ajuz_feet": [foot.to_dict() for foot in _PROCESSOR.analyze_verse(item["sadr"], item["ajuz"], forced_meter="kamel", verse_index=index).ajuz.feet] if _PROCESSOR.analyze_verse(item["sadr"], item["ajuz"], forced_meter="kamel", verse_index=index).ajuz else [],
            },
        })
    print("REFERENCE_DIAGNOSTIC", details)
