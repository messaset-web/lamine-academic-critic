"""Tavily-mediated source extraction and bounded recovery for unavailable pages.

The application never fetches arbitrary publisher URLs itself. Tavily performs extraction,
which avoids turning the app server into an open URL-fetching/SSRF endpoint.
"""
import os
import re
import ipaddress
from difflib import SequenceMatcher
from urllib.parse import urlsplit

import requests
from concurrent.futures import ThreadPoolExecutor

from http_safety import reject_redirect

TAVILY_EXTRACT_URL = "https://api.tavily.com/extract"
TAVILY_SEARCH_URL = "https://api.tavily.com/search"


class SourceRecoveryError(Exception):
    def __init__(self, message, status_code=502):
        super().__init__(message)
        self.status_code = status_code


def _safe_source_url(value):
    if not isinstance(value, str):
        return ""
    try:
        parsed = urlsplit(value.strip())
        host = (parsed.hostname or "").rstrip(".").casefold()
        if (
            parsed.scheme != "https"
            or not host
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
            or host == "localhost"
            or host.endswith((".localhost", ".local", ".internal", ".test"))
        ):
            return ""
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address is not None and not address.is_global:
            return ""
        return value.strip()
    except ValueError:
        return ""


def _url_key(value):
    return _safe_source_url(value).rstrip("/").casefold()


def _title_key(value):
    value = str(value or "").casefold()
    value = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", value)
    value = value.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه"}))
    return " ".join(re.findall(r"[\w]+", value, flags=re.UNICODE))


def _title_similarity(left, right):
    a, b = _title_key(left), _title_key(right)
    if not a or not b:
        return 0.0
    a_words, b_words = set(a.split()), set(b.split())
    overlap = len(a_words & b_words) / max(1, max(len(a_words), len(b_words)))
    containment = len(a_words & b_words) / max(1, len(a_words))
    return max(SequenceMatcher(None, a, b).ratio(), overlap, containment)


def _content_supports_title(title, content):
    """Require meaningful title terms in the extracted alternative, not title similarity alone."""
    title_words = {
        word for word in _title_key(title).split()
        if len(word) >= 4 and word not in {"حول", "دراسة", "قراءة", "بحث", "مقال"}
    }
    if not title_words:
        return False
    content_words = set(_title_key(content).split())
    matched = len(title_words & content_words)
    required = 2 if len(title_words) >= 3 else 1
    return matched >= required and matched / len(title_words) >= 0.45


def _api_post(url, api_key, payload, timeout=45):
    try:
        response = reject_redirect(requests.post(
            url,
            headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
            allow_redirects=False,
        ))
    except requests.RequestException as exc:
        raise SourceRecoveryError("تعذر الاتصال بخدمة التحقق من صفحات المصادر عبر Tavily.") from exc

    if response.status_code == 429:
        raise SourceRecoveryError(
            "وصل حساب Tavily إلى حد الاستخدام أثناء فحص صفحات المصادر. لم تُفعّل أي فوترة؛ أعد المحاولة بعد تجدد الرصيد.",
            429,
        )
    if response.status_code in (401, 403):
        raise SourceRecoveryError("رفض Tavily طلب فحص صفحات المصادر؛ تحقق من صلاحية المفتاح.", 503)
    if response.status_code >= 400:
        raise SourceRecoveryError("تعذر فحص صفحات المصادر عبر Tavily حالياً.")
    try:
        payload = response.json()
    except (ValueError, AttributeError) as exc:
        raise SourceRecoveryError("وصل رد غير مفهوم من خدمة فحص المصادر.") from exc
    if not isinstance(payload, dict):
        raise SourceRecoveryError("أعادت خدمة فحص المصادر بنية بيانات غير متوقعة.")
    return payload


def _extract_pages(urls, api_key):
    urls = list(dict.fromkeys(url for url in (_safe_source_url(item) for item in urls) if url))
    if not urls:
        return {}
    payload = _api_post(
        TAVILY_EXTRACT_URL,
        api_key,
        {"urls": urls, "extract_depth": "basic", "format": "markdown"},
    )
    results = payload.get("results")
    if not isinstance(results, list):
        return {}
    extracted = {}
    for item in results:
        if not isinstance(item, dict):
            continue
        key = _url_key(item.get("url"))
        content_value = item.get("raw_content")
        if not isinstance(content_value, str) or not content_value.strip():
            content_value = item.get("content")
        if not isinstance(content_value, str):
            continue
        content = content_value.strip()
        if key and len(content) >= 120:
            extracted[key] = content[:7000]
    return extracted


def _scrape_one_with_firecrawl(url, api_key):
    """Scrape one already-validated URL; failures stay isolated to that source."""
    try:
        response = reject_redirect(requests.post(
            "https://api.firecrawl.dev/v2/scrape",
            headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"},
            json={"url": url, "formats": ["markdown"], "onlyMainContent": True},
            timeout=15,
            allow_redirects=False,
        ))
        if response.status_code >= 400:
            return None
        payload = response.json()
        data = payload.get("data") if isinstance(payload, dict) else None
        content = data.get("markdown") if isinstance(data, dict) else ""
        if isinstance(content, str) and len(content.strip()) >= 120:
            return content.strip()[:7000]
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        return None
    return None


def _extract_pages_firecrawl(urls):
    """Use Firecrawl as an optional fallback with bounded parallel requests."""
    api_key = os.getenv("FIRECRAWL_API_KEY", "").strip()
    if not api_key:
        return {}
    urls = list(dict.fromkeys(url for url in (_safe_source_url(item) for item in urls) if url))[:8]
    if not urls:
        return {}
    # Keep concurrency low for the free allowance while avoiding serial 15s waits.
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="firecrawl") as executor:
        contents = list(executor.map(lambda url: _scrape_one_with_firecrawl(url, api_key), urls))
    return {
        _url_key(url): content
        for url, content in zip(urls, contents)
        if content
    }


def enrich_sources_with_recovery(sources, api_key):
    """Attach readable page content; try at most two exact-title alternatives."""
    enriched = [dict(source) for source in sources]
    source_urls = [item.get("url") for item in enriched]
    tavily_extract_failed = False
    try:
        original_pages = _extract_pages(source_urls, api_key)
    except SourceRecoveryError:
        tavily_extract_failed = True
        original_pages = _extract_pages_firecrawl(source_urls)
        if not original_pages:
            raise
    firecrawl_originals = set(original_pages) if tavily_extract_failed else set()
    if not tavily_extract_failed:
        missing_urls = [
            item.get("url") for item in enriched
            if _url_key(item.get("url")) not in original_pages
        ]
        fallback_pages = _extract_pages_firecrawl(missing_urls)
        firecrawl_originals = set(fallback_pages)
        original_pages.update(fallback_pages)

    failed = []
    for source in enriched:
        page = original_pages.get(_url_key(source.get("url")))
        if page:
            source["page_content"] = page
            source["page_status"] = "accessible"
            source["page_provider"] = "firecrawl" if _url_key(source.get("url")) in firecrawl_originals else "tavily"
            source["alternate_url"] = ""
        else:
            source["page_content"] = ""
            source["page_status"] = "unavailable"
            source["alternate_url"] = ""
            failed.append(source)

    # Recovery is intentionally bounded to avoid burning the free search allowance.
    def find_candidate(source):
        title = str(source.get("title") or "").strip()
        if not title:
            return None
        search_payload = _api_post(
            TAVILY_SEARCH_URL,
            api_key,
            {
                "query": (title + (" " + str(source.get("author") or "") if source.get("author") else ""))[:320],
                "search_depth": "basic",
                "topic": "general",
                "max_results": 4,
                "include_answer": False,
                "include_raw_content": False,
                "include_published_date": True,
                "include_images": False,
            },
        )
        search_results = search_payload.get("results")
        if not isinstance(search_results, list):
            return None
        best = None
        best_score = 0.0
        seen_candidate_urls = set()
        for result in search_results:
            if not isinstance(result, dict):
                continue
            candidate_url = _safe_source_url(result.get("url"))
            candidate_key = _url_key(candidate_url)
            if (
                not candidate_url
                or candidate_key == _url_key(source.get("url"))
                or candidate_key in seen_candidate_urls
            ):
                continue
            seen_candidate_urls.add(candidate_key)
            score = _title_similarity(title, result.get("title"))
            if score < 0.76:
                continue
            snippet = result.get("content")
            if isinstance(snippet, str) and snippet.strip() and not _content_supports_title(title, snippet):
                continue
            if score > best_score:
                best = result
                best_score = score
        if not best:
            return None
        return {
            "source": source,
            "url": _safe_source_url(best.get("url")),
            "title": str(best.get("title") or "").strip()[:240],
            "score": best_score,
        }

    # Keep the recovery budget capped at three title searches. Independent
    # lookups run concurrently; executor.map preserves input order for stable
    # ranking and citation numbering. Validation and extraction remain unchanged.
    recovery_sources = [] if tavily_extract_failed else failed[:3]
    if len(recovery_sources) > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=len(recovery_sources)) as executor:
            candidates = [candidate for candidate in executor.map(find_candidate, recovery_sources) if candidate]
    else:
        candidates = [candidate for candidate in (find_candidate(source) for source in recovery_sources) if candidate]

    try:
        alternate_pages = _extract_pages([item["url"] for item in candidates], api_key)
    except SourceRecoveryError:
        alternate_pages = _extract_pages_firecrawl([item["url"] for item in candidates])
    for candidate in candidates:
        page = alternate_pages.get(_url_key(candidate["url"]))
        if not page or not _content_supports_title(candidate["source"].get("title"), page):
            continue
        source = candidate["source"]
        source["page_content"] = page
        source["page_status"] = "recovered_alternative"
        source["alternate_url"] = candidate["url"]
        source["alternate_title"] = candidate["title"]

    for source in enriched:
        if source["page_status"] == "accessible":
            provider = source.get("page_provider", "tavily")
            source["verification_note"] = (
                "أمكن فتح محتوى الصفحة الأصلية عبر Firecrawl كخدمة استخراج احتياطية."
                if provider == "firecrawl"
                else "أمكن فتح محتوى الصفحة الأصلية عبر خدمة استخراج المصادر."
            )
        elif source["page_status"] == "recovered_alternative":
            source["verification_note"] = "تعذر استخراج الأصل؛ عُثر على صفحة بديلة ذات عنوان شديد التقارب، وظهرت مصطلحات العنوان في محتواها. هذا تطابق نصي أولي وليس إثباتاً ببليوغرافياً مستقلاً."
        else:
            source["verification_note"] = "تعذر الوصول إلى محتوى الصفحة الأصلية ولم نعثر على نسخة بديلة أمكن قراءتها."

    return enriched
