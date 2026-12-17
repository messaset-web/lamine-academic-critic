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
