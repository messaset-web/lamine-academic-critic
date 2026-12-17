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

poet_identification_bp = Blueprint("poet_identification", __name__)
QAFIYAH_API = "https://api.qafiyah.com/v1"
QAFIYAH_WEB = "https://qafiyah.com"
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
    response = requests.get(
        QAFIYAH_API + path, params=params or {}, headers=headers,
        timeout=REQUEST_TIMEOUT
    )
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
    lines = [re.sub(r"\s+", " ", line).strip(" \t،؛:—-") for line in text.splitlines()]
    lines = [line for line in lines if len(line) >= 20 and len(line.split()) >= 4]
    if not lines:
        compact = re.sub(r"\s+", " ", text).strip()
        if len(compact) >= 20 and len(compact.split()) >= 4:
            lines = [compact[:100]]
    candidates = []
    for line in (lines[:1] + (lines[len(lines) // 2:len(lines) // 2 + 1] if len(lines) > 1 else [])):
        excerpt = line[:100]
        if normalize_arabic(excerpt) not in [normalize_arabic(x) for x in candidates]:
            candidates.append(excerpt)
    return candidates[:2]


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
    for verse in _verse_strings(poem):
        haystack = normalize_arabic(verse)
        if needle in haystack or (len(haystack) >= 18 and haystack in needle):
            return True
    return False


def identify_poet(text):
    excerpts = _excerpt_candidates(text)
    if not excerpts:
        return {
            "status": "insufficient_text",
            "message": "لم يتضمن النص مقطعاً مميزاً كافياً للبحث الحرفي عن مصدره."
        }

    search_errors = []
    for excerpt in excerpts:
        try:
            search_payload = _qaf_get("/search", {"q": excerpt})
        except (requests.RequestException, ValueError) as exc:
            search_errors.append(type(exc).__name__)
            continue

        for candidate in _poem_candidates(search_payload)[:8]:
            if not isinstance(candidate, dict):
                continue
            slug = candidate.get("slug")
            if not slug:
                continue
            try:
                poem_payload = _qaf_get("/poems/" + quote(str(slug), safe=""))
            except (requests.RequestException, ValueError):
                continue
            poem = _payload_data(poem_payload)
            if not isinstance(poem, dict) or not _verified_excerpt_match(excerpt, poem):
                continue

            poet = poem.get("poet") or {}
            if not isinstance(poet, dict) or not poet.get("name") or not poet.get("slug"):
                continue
            poet_data = {}
            try:
                poet_payload = _qaf_get("/poets/" + quote(str(poet["slug"]), safe=""))
                poet_data = _payload_data(poet_payload)
                if not isinstance(poet_data, dict):
                    poet_data = {}
            except (requests.RequestException, ValueError):
                poet_data = {}

            name = poet_data.get("name") or poet.get("name")
            era = (poet_data.get("era") or poem.get("era") or {})
            if isinstance(era, dict):
                era_name = era.get("name")
            else:
                era_name = str(era) if era else None

            profile_fields = {}
            for key in ("biography", "bio", "birth", "death", "birthDate", "deathDate",
                        "birthPlace", "deathPlace", "works", "collections", "description"):
                value = poet_data.get(key)
                if value:
                    profile_fields[key] = value

            poem_slug = poem.get("slug") or slug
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
                    "meter": (poem.get("meter") or {}).get("name") if isinstance(poem.get("meter"), dict) else None,
                    "poem_type": (poem.get("poemType") or {}).get("name") if isinstance(poem.get("poemType"), dict) else None,
                    "source_url": QAFIYAH_API + "/poems/" + quote(str(poem_slug), safe="")
                },
                "match": "exact_excerpt",
                "matched_excerpt": excerpt,
                "catalog": "Qafiyah"
            }

    if search_errors and len(search_errors) == len(excerpts):
        return {
            "status": "unavailable",
            "message": "تعذر الاتصال مؤقتاً بقاعدة الشعر. لم يؤثر ذلك في التحليل النقدي."
        }
    return {
        "status": "not_found",
        "message": "لم نعثر على تطابق حرفي موثوق في قاعدة الشعر المتاحة. لا يمكن تحديد الشاعر من الأسلوب وحده."
    }


@poet_identification_bp.post("/api/poet-identification")
def poet_identification():
    data = request.get_json(silent=True) or {}
    text = str(data.get("text") or "").strip()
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
