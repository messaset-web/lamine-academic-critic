"""Conservative attribution lookup against the Qafiyah Arabic poetry catalogue.

This module is deliberately isolated from the critique, dictionary, and grammar
pipelines. It never infers authorship from style: a poet is returned only when
a distinctive supplied excerpt is found verbatim in a catalogue poem.
"""
import os
import re
import unicodedata
from urllib.parse import quote

import requests
from flask import Blueprint, jsonify, request
from http_safety import reject_redirect

poet_identification_bp = Blueprint("poet_identification", __name__)
QAFIYAH_API = "https://api.qafiyah.com/v1"
QAFIYAH_WEB = "https://qafiyah.com"
ALDIWAN_API = "https://api.aldiwan.net/v1"
REQUEST_TIMEOUT = 8
MAX_TEXT_LENGTH = 30000


def normalize_arabic(value):
    value = unicodedata.normalize("NFKC", str(value or ""))
    value = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", value)
    value = value.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    value = value.replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي")
    value = value.replace("ة", "ه")
    value = re.sub(r"[^\w\s]", " ", value, flags=re.UNICODE)
    return re.sub(r"\s+", " ", value).strip().casefold()


def _qaf_get(path, params=None):
    headers = {"Accept": "application/json", "User-Agent": "LamineAcademicCritic/1.0"}
    api_key = os.getenv("QAFIYAH_API_KEY", "").strip()
    if api_key:
        headers["x-api-key"] = api_key
    response = reject_redirect(requests.get(
        QAFIYAH_API + path, params=params or {}, headers=headers,
        timeout=REQUEST_TIMEOUT, allow_redirects=False
    ))
    response.raise_for_status()
    return response.json()


def _payload_data(payload):
    if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
        return payload["data"]
    return payload if isinstance(payload, dict) else {}


def _poem_candidates(payload):
    data = _payload_data(payload)
    for key in ("poems", "results", "items"):
        value = data.get(key) if isinstance(data, dict) else None
        if isinstance(value, list):
            return value
    if isinstance(data, list):
        return data
    return []


def _excerpt_candidates(text):
    """Choose short, distinctive excerpts spread across the supplied text.

    A pasted poem often arrives as one long paragraph. Searching its first
    hundred characters can span several poetic lines and fail to match any
    catalogue verse. Seven-word windows keep queries searchable while
    sampling the beginning, middle, and end of the poem.
    """
    candidates = []
    lines = [
        re.sub(r"\s+", " ", line).strip(" \t،؛:—-")
        for line in text.splitlines()
    ]
    for line in lines:
        words = re.findall(r"[\w\u0600-\u06FF]+", line, flags=re.UNICODE)
        if 4 <= len(words) <= 10:
            candidates.append(" ".join(words))

    words = re.findall(r"[\w\u0600-\u06FF]+", text, flags=re.UNICODE)
    if len(words) >= 4:
        window = min(7, len(words))
        last_start = max(0, len(words) - window)
        starts = sorted({
            0,
            round(last_start / 3),
            round(2 * last_start / 3),
            last_start,
        })
        candidates.extend(" ".join(words[start:start + window]) for start in starts)

    unique = []
    seen = set()
    for excerpt in candidates:
        normalized = normalize_arabic(excerpt)
        if len(normalized) >= 18 and len(normalized.split()) >= 4 and normalized not in seen:
            seen.add(normalized)
            unique.append(excerpt)
        if len(unique) == 4:
            break
    return unique

def _verse_strings(poem):
    verses = poem.get("verses") or []
    found = []
    for verse in verses:
        if isinstance(verse, str):
            found.append(verse)
        elif isinstance(verse, (list, tuple)):
            found.append(" ".join(str(part) for part in verse if part))
        elif isinstance(verse, dict):
            found.append(" ".join(str(verse.get(k) or "") for k in ("text", "first", "second", "hemistich") if verse.get(k)))
    for key in ("text", "sample"):
        if poem.get(key):
            found.append(str(poem[key]))
    return found


def _verified_excerpt_match(excerpt, poem):
    needle = normalize_arabic(excerpt)
    if len(needle) < 18 or len(needle.split()) < 4:
        return False

    verses = _verse_strings(poem)
    # Some catalogues store each hemistich separately. Check both individual
    # verses and the complete ordered poem so a phrase crossing a verse break
    # can still be verified without relaxing the exact-text requirement.
    haystacks = [normalize_arabic(verse) for verse in verses]
    haystacks.append(normalize_arabic(" ".join(verses)))
    return any(
        needle in haystack or (len(haystack) >= 18 and haystack in needle)
        for haystack in haystacks if haystack
    )


def _aldiwan_get(path, params=None):
    """Query AlDiwan using a server-side API key; never expose the key to clients."""
    api_key = os.getenv("ALDIWAN_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("ALDIWAN_API_KEY is not configured")
    response = reject_redirect(requests.get(
        ALDIWAN_API + path,
        params=params or {},
        headers={
            "Accept": "application/json",
            "Authorization": "Bearer " + api_key,
            "User-Agent": "LamineAcademicCritic/1.0",
        },
        timeout=REQUEST_TIMEOUT,
        allow_redirects=False,
    ))
    response.raise_for_status()
    return response.json()


def _normalize_aldiwan_text(value):
    """Mirror the Arabic normalization documented by AlDiwan search."""
    value = unicodedata.normalize("NFKC", str(value or ""))
    value = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", value)
    value = value.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ٱ", "ا")
    value = value.replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي")
    value = re.sub(r"[^\w\s]", " ", value, flags=re.UNICODE)
    return re.sub(r"\s+", " ", value).strip().casefold()


def _aldiwan_match_confirms_excerpt(excerpt, match):
    """Require a verse match; verify relaxed all-terms results as a contiguous phrase."""
    if not isinstance(match, dict) or match.get("field") != "verse":
        return False
    mode = match.get("mode")
    if mode == "exact":
        return True
    if mode != "all_terms":
        return False

    matched_text = match.get("text")
    if not isinstance(matched_text, str) or not matched_text.strip():
        return False
    needle = _normalize_aldiwan_text(excerpt)
    haystack = _normalize_aldiwan_text(matched_text)
    return bool(needle and haystack and needle in haystack)


def _identify_with_aldiwan(excerpts):
    """Accept only exact verse matches; refuse conflicting or incomplete attribution."""
    if not os.getenv("ALDIWAN_API_KEY", "").strip():
        return None

    verified_by_poet = {}
    lookup_errors = []

    for excerpt in excerpts:
        try:
            payload = _aldiwan_get("/search", {
                "q": excerpt,
                "type": "poems",
                "in": "verses",
                "include": "match",
                "per_page": 5,
            })
        except (requests.RequestException, ValueError) as exc:
            lookup_errors.append(type(exc).__name__)
            continue

        data = payload.get("data", {}) if isinstance(payload, dict) else {}
        poems = data.get("poems", []) if isinstance(data, dict) else []
        for poem in poems[:5] if isinstance(poems, list) else []:
            if not isinstance(poem, dict):
                continue
            match = poem.get("match") or {}
            if not isinstance(match, dict):
                continue
            if not _aldiwan_match_confirms_excerpt(excerpt, match):
                continue

            poet = poem.get("poet") or {}
            if not isinstance(poet, dict) or not poet.get("name"):
                continue

            poet_name = str(poet["name"]).strip()
            # Catalogue slugs identify records; names alone can collide
            # when different poets share a name or a spelling variant.
            poet_key = str(poet["slug"]).strip().casefold()
            if not poet_key:
                continue

            era = poet.get("era") or poem.get("era") or ""
            era_name = era.get("name") if isinstance(era, dict) else str(era or "")
            meter = poem.get("meter")
            meter_name = meter.get("name") if isinstance(meter, dict) else meter
            attribution = poem.get("attribution") or {}
            source_url = attribution.get("url") if isinstance(attribution, dict) else None

            verified_by_poet.setdefault(poet_key, {
                "status": "verified",
                "poet": {
                    "name": poet_name,
                    "era": era_name or None,
                    "profile": {},
                    "source_url": None,
                },
                "poem": {
                    "title": poem.get("title"),
                    "source": attribution.get("text") if isinstance(attribution, dict) else None,
                    "meter": str(meter_name).strip() if meter_name else None,
                    "poem_type": None,
                    "source_url": source_url,
                },
                "match": "exact_excerpt",
                "matched_excerpt": excerpt,
                "catalog": "AlDiwan",
            })

    if len(verified_by_poet) > 1:
        return {
            "status": "ambiguous",
            "message": "عُثر على مقاطع مطابقة منسوبة إلى أكثر من شاعر؛ لذلك لم يُثبت اسم واحد للنص."
        }

    if lookup_errors:
        return {
            "status": "unavailable",
            "message": "تعذر استكمال التحقق من جميع المقاطع في قاعدة الديوان. لم يُعرض اسم شاعر قبل اكتمال الفحص."
        }

    if verified_by_poet:
        return next(iter(verified_by_poet.values()))
    return None

def identify_poet(text):
    excerpts = _excerpt_candidates(text)
    if not excerpts:
        return {
            "status": "insufficient_text",
            "message": "لم يتضمن النص مقطعاً مميزاً كافياً للبحث الحرفي عن مصدره."
        }

    lookup_errors = []
    seen_poem_slugs = set()
    verified_matches = {}

    for excerpt in excerpts:
        try:
            search_payload = _qaf_get("/search", {"q": excerpt})
        except (requests.RequestException, ValueError) as exc:
            lookup_errors.append(type(exc).__name__)
            continue

        for candidate in _poem_candidates(search_payload)[:5]:
            if not isinstance(candidate, dict):
                continue
            slug = candidate.get("slug")
            slug_key = str(slug or "").strip().casefold()
            if not slug_key or slug_key in seen_poem_slugs:
                continue
            try:
                poem_payload = _qaf_get("/poems/" + quote(str(slug), safe=""))
            except (requests.RequestException, ValueError) as exc:
                lookup_errors.append(type(exc).__name__)
                continue
            # Mark only successfully fetched details as seen, so transient
            # failures can be retried if the same slug appears again.
            seen_poem_slugs.add(slug_key)
            poem = _payload_data(poem_payload)
            if not isinstance(poem, dict) or not _verified_excerpt_match(excerpt, poem):
                continue

            poet = poem.get("poet") or {}
            if not isinstance(poet, dict) or not poet.get("name") or not poet.get("slug"):
                continue
            poet_name = str(poet["name"]).strip()
            poet_key = normalize_arabic(poet_name)
            if not poet_key:
                continue

            # Keep only lightweight evidence while checking every excerpt.
            # Poet profile is fetched once, after conflicts have been ruled out.
            verified_matches.setdefault(poet_key, {
                "poet": poet,
                "poem": poem,
                "candidate": candidate,
                "excerpt": excerpt,
            })

    if len(verified_matches) > 1:
        return {
            "status": "ambiguous",
            "message": "عُثر على مقاطع مطابقة منسوبة إلى أكثر من شاعر؛ لذلك لم يُثبت اسم واحد للنص."
        }

    # Always check the independent catalogue before returning an incomplete
    # primary-catalogue result. It may provide a complete, independently
    # verified attribution without adding any new provider or API key.
    aldiwan_result = (
        None if verified_matches and not lookup_errors
        else _identify_with_aldiwan(excerpts)
    )
    if aldiwan_result is not None:
        if aldiwan_result.get("status") in ("verified", "ambiguous", "unavailable"):
            return aldiwan_result

    if lookup_errors:
        return {
            "status": "unavailable",
            "message": "تعذر استكمال التحقق من جميع المقاطع في قواعد الشعر المتاحة. لم يُثبت اسم شاعر قبل اكتمال الفحص."
        }

    if verified_matches:
        match = next(iter(verified_matches.values()))
        poet = match["poet"]
        poem = match["poem"]
        candidate = match["candidate"]
        excerpt = match["excerpt"]

        poet_data = {}
        try:
            poet_payload = _qaf_get("/poets/" + quote(str(poet["slug"]), safe=""))
            poet_data = _payload_data(poet_payload)
            if not isinstance(poet_data, dict):
                poet_data = {}
        except (requests.RequestException, ValueError):
            poet_data = {}

        name = poet_data.get("name") or poet.get("name")
        era = poet_data.get("era") or poem.get("era") or {}
        era_name = era.get("name") if isinstance(era, dict) else (str(era) if era else None)

        profile_fields = {}
        for key in ("biography", "bio", "birth", "death", "birthDate", "deathDate",
                    "birthPlace", "deathPlace", "works", "collections", "description"):
            value = poet_data.get(key)
            if value:
                profile_fields[key] = value

        poem_slug = poem.get("slug") or candidate.get("slug")
        meter = poem.get("meter")
        poem_type = poem.get("poemType")
        return {
            "status": "verified",
            "poet": {
                "name": name,
                "era": era_name,
                "profile": profile_fields,
                "slug": poet.get("slug"),
                "source_url": QAFIYAH_API + "/poets/" + quote(str(poet["slug"]), safe="")
            },
            "poem": {
                "title": poem.get("title") or candidate.get("title"),
                "source": poem.get("source"),
                "meter": meter.get("name") if isinstance(meter, dict) else None,
                "poem_type": poem_type.get("name") if isinstance(poem_type, dict) else None,
                "source_url": QAFIYAH_API + "/poems/" + quote(str(poem_slug), safe="")
            },
            "match": "exact_excerpt",
            "matched_excerpt": excerpt,
            "catalog": "Qafiyah"
        }

    return {
        "status": "not_found",
        "message": "لم نعثر على تطابق حرفي موثوق في قواعد الشعر المتاحة. لا يمكن تحديد الشاعر من الأسلوب وحده."
    }



@poet_identification_bp.post("/api/poet-identification")
def poet_identification():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("text"), str):
        return jsonify({"error": "أرسل النص في حقل نصي صحيح بصيغة JSON."}), 400
    text = data["text"].strip()
    if len(text) < 20:
        return jsonify({"error": "أدخل نصاً لا يقل عن 20 حرفاً."}), 400
    if len(text) > MAX_TEXT_LENGTH:
        return jsonify({"error": "النص أطول من الحد المسموح."}), 400
    try:
        result = identify_poet(text)
    except (requests.RequestException, ValueError):
        return jsonify({
            "status": "unavailable",
            "message": "تعذر الاتصال بمصدر الشعر حالياً. يمكنك إعادة المحاولة لاحقاً."
        }), 200
    return jsonify(result)
