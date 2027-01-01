"""Conservative evidence-role classification for the literary observatory.

This module ranks *how a source can be used*, not the reputation of its host.
No domain, DOI, ISBN, or search-engine relevance score is treated as proof
of peer review, authorship, or factual correctness.
"""
import math
import re
import unicodedata


def _normalise(value):
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    value = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", value)
    value = value.translate(str.maketrans({
        "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه",
    }))
    folded = []
    for char in value:
        if unicodedata.name(char, "").startswith("LATIN"):
            folded.extend(
                part for part in unicodedata.normalize("NFKD", char)
                if not unicodedata.combining(part)
            )
        else:
            folded.append(char)
    value = "".join(folded)
    return re.sub(r"\s+", " ", value).strip()


def classify_research_source(source):
    """Return a cautious role, confidence and verification state for one source."""
    source = source if isinstance(source, dict) else {}
    title = _normalise(source.get("title"))
    body = _normalise(source.get("page_content") or source.get("content"))
    text = (title + " " + body[:9000]).strip()
    document_type = _normalise(source.get("document_type"))
    # Primary-work labels must come from title or explicit document metadata.
    # Body-only mentions are common in reviews and research articles and are
    # not evidence that the page itself contains the original literary work.
    primary_identity = " ".join((title, document_type))
    has_journal_metadata = any(
        str(source.get(key) or "").strip()
        for key in ("journal", "volume", "issue", "pages", "institution")
    )
    has_identifier = bool(source.get("doi") or source.get("isbn"))
    has_isbn = bool(source.get("isbn"))

    # A primary text requires explicit evidence that the page presents the work,
    # not merely an article discussing the work.
    primary_markers = (
        "النص الكامل للروايه", "النص الكامل للديوان", "النص الكامل للقصيده", "النص الكامل للقصائد",
        "النص الكامل للمسرحيه", "طبعه محققه",
        "روايه كامله", "مسرحيه كامله", "full text of the novel",
        "critical edition of", "complete text of", "texte integral", "texte complet",
    )
    scholarly_strong_markers = (
        "ملخص", "الكلمات المفتاحيه", "منهجيه البحث", "نتائج الدراسه",
        "journal article", "abstract", "methodology", "research paper",
        "resume", "mots cles", "methodologie", "resultats de l etude",
        "article scientifique", "revue scientifique", "recherche universitaire",
    )
    scholarly_supporting_markers = ("المراجع", "المجلد", "العدد", "references", "volume", "issue")
    strong_scholarly_signals = sum(marker in text for marker in scholarly_strong_markers)
    supporting_scholarly_signals = sum(marker in text for marker in scholarly_supporting_markers)
    thesis_markers = (
        "رساله ماجستير", "رساله دكتوراه", "اطروحه", "doctoral thesis",
        "phd thesis", "dissertation", "these de doctorat", "memoire de master",
    )
    book_markers = ("isbn", "دار النشر", "الطبعه", "book chapter", "monograph", "ouvrage", "maison d edition", "monographie")
    reference_markers = ("موسوعه", "معجم", "قاموس", "encyclopedia", "dictionary", "lexicon", "dictionnaire", "encyclopedie")
    journalism_markers = (
        "خبر ثقافي", "اخبار ثقافيه", "مراسل", "وكاله انباء", "بيان صحفي",
        "press release", "news report", "خبر اليوم",
        "communique de presse", "article de presse", "actualites culturelles", "actualite culturelle",
    )
    opinion_markers = ("مقال راي", "وجهه نظر", "رأي الكاتب", "opinion", "commentary", "مدونه", "tribune", "chronique", "point de vue")

    explicit_primary_types = (
        "نص اصلي", "متن ادبي", "ديوان شعر", "النص الكامل للديوان", "روايه كامله",
        "مسرحيه كامله", "قصيده كامله", "طبعه محققه",
    )
    if (
        any(marker in primary_identity for marker in primary_markers)
        or any(marker in primary_identity for marker in explicit_primary_types)
    ):
        role, priority, confidence = "نص أصلي أو طبعة محققة محتملة", 0, "قرائن صريحة في العنوان أو بيانات الوثيقة"
    elif any(marker in text for marker in thesis_markers) or "رساله جامعيه" in document_type:
        role, priority, confidence = "رسالة جامعية أو أطروحة محتملة", 1, "قرائن نصية صريحة"
    elif (
        "مقاله في دوريه" in document_type
        or (strong_scholarly_signals >= 2)
        or (strong_scholarly_signals >= 1 and supporting_scholarly_signals >= 1)
        or has_journal_metadata
    ):
        role, priority, confidence = "دراسة أو مقالة بحثية محتملة", 2, "قرائن ببليوغرافية أو بنيوية ظاهرة"
    elif "كتاب" in document_type or has_isbn or any(marker in text for marker in book_markers):
        role, priority, confidence = "كتاب أو فصل من كتاب محتمل", 3, "قرائن ببليوغرافية ظاهرة"
    elif any(marker in text for marker in reference_markers):
        role, priority, confidence = "مرجع أو مادة موسوعية محتملة", 4, "قرائن وصفية ظاهرة"
    elif any(marker in text for marker in journalism_markers):
        role, priority, confidence = "مادة صحفية أو خبرية", 5, "قرائن تحريرية ظاهرة"
    elif any(marker in text for marker in opinion_markers):
        role, priority, confidence = "مقال رأي أو تعليق عام", 6, "قرائن وصفية ظاهرة"
    else:
        role, priority, confidence = "مادة ويب عامة؛ طبيعتها غير محسومة", 7, "قرائن غير كافية"

    peer_review_text = _normalise(" ".join((
        str(source.get("peer_review_status") or ""),
        str(source.get("journal") or ""),
        body[:5000],
    )))
    if any(term in peer_review_text for term in (
        "مجله محكمه", "محكمه علميا", "peer reviewed", "peer-reviewed",
        "refereed journal", "comite de lecture", "revue a comite de lecture",
    )):
        peer_review = "يذكر النص أو البيانات صفة التحكيم؛ لم يُتحقق منها مستقلاً"
    else:
        peer_review = "التحكيم غير مثبت في البيانات المتاحة"

    readable = source.get("page_status") in ("accessible", "recovered_alternative") and bool(
        source.get("page_content")
    )
    if not readable:
        attribution = "تعذر فحص المحتوى؛ لا تعتمد عليه لإثبات نسبة أو اقتباس"
    elif source.get("author"):
        attribution = "اسم المؤلف وارد في بيانات الفهرسة؛ النسبة لم تُتحقق مستقلاً"
    else:
        attribution = "لم يظهر مؤلف مثبت في بيانات المصدر المتاحة"

    notes = {
        0: "يُقدّم بوصفه مادة أولية محتملة عند دراسة النص نفسه؛ يلزم فحص الطبعة والنسبة.",
        1: "مادة جامعية محتملة؛ وجودها لا يثبت جودة المنهج أو التحكيم.",
        2: "مرشح بحثي؛ لا تُعدّ الدورية محكّمة إلا بتحقق مستقل.",
        3: "مرجع كتابي محتمل؛ يلزم التحقق من الطبعة والناشر والبيانات.",
        4: "مفيد لضبط المصطلحات والخلفية؛ ليس بديلاً عن النصوص والدراسات المتخصصة.",
        5: "مناسب لرصد الخبر والسياق؛ لا يُعامل وحده كسند أكاديمي.",
        6: "يمثل رأياً منسوباً إلى صاحبه، لا حقيقة محايدة.",
        7: "يُستخدم للاستكشاف فقط، ولا يُمنح وزناً بحثياً مرتفعاً.",
    }
    return {
        "evidence_role": role,
        "evidence_priority": priority,
        "evidence_confidence": confidence,
        "peer_review_status": peer_review,
        "attribution_status": attribution,
        "evidence_use_note": notes[priority],
        "has_bibliographic_metadata": bool(has_journal_metadata or has_identifier),
    }


def rank_research_sources(query, sources):
    """Order evidence by query purpose and documented role, never domain prestige."""
    query_text = _normalise(query)
    current_query = any(term in query_text for term in (
        "احدث", "اخر", "اليوم", "حاليا", "مؤخرا", "هذا العام", "فعاليات", "جوائز",
        "actualite", "aujourdhui", "dernier", "derniere", "recent", "recemment",
        "cette annee", "evenement", "prix litteraire",
    ))
    bibliography_query = any(term in query_text for term in (
        "isbn", "ببليوغرافيا", "فهرس", "دار النشر", "الطبعه", "اصدارات", "مؤلفات", "كتب",
        "bibliographie", "editeur", "edition", "ouvrage", "catalogue",
    ))
    criticism_query = any(term in query_text for term in (
        "نقد", "دراسه نقديه", "تحليل ادبي", "قراءات نقديه", "مقاربه نقديه",
        "مدارس النقد", "نظريه ادبيه", "literary criticism", "critical analysis",
        "critique litteraire", "analyse litteraire", "analyse textuelle", "theorie litteraire",
    ))
    primary_text_query = any(term in query_text for term in (
        "النص الكامل", "النص الاصلي", "القصيده كامله", "الروايه كامله",
        "اقرا القصيده", "متن القصيده", "full text", "original text",
        "texte integral", "texte original", "poeme integral",
    ))
    conceptual_query = any(term in query_text for term in (
        "تعريف", "ما معنى", "مفهوم", "مصطلح", "معجم", "قاموس",
        "definition", "meaning of", "concept of", "definition de", "notion de", "concept de", "dictionnaire",
    ))
    # Detect narrower literary research purposes so matching evidence rises
    # without treating a keyword hit as proof of authority or correctness.
    author_query = any(term in query_text for term in (
        "سيره", "مسيره", "حياه", "اعماله", "مؤلفاته", "ببليوغرافيا المؤلف",
        "biography", "bibliography of", "works by", "biographie", "bibliographie", "parcours litteraire", "oeuvres de",
    ))
    movement_query = any(term in query_text for term in (
        "حركه", "تيار", "مدرسه", "مذهب",
        "literary movement", "literary school", "manifesto", "mouvement litteraire", "courant litteraire", "ecole litteraire",
    ))
    translation_query = any(term in query_text for term in (
        "ترجمه", "مترجم", "التلقي", "استقبال", "translation", "reception",
    ))

    # Match evidence roles to the research task, not one universal hierarchy:
    # current reporting, bibliography, criticism, primary texts and definitions
    # require different evidence mixes.
    if current_query:
        priority_order = {5: 0, 2: 1, 1: 2, 0: 3, 3: 4, 4: 5, 6: 6, 7: 7}
    elif bibliography_query:
        priority_order = {3: 0, 0: 1, 2: 2, 1: 3, 4: 4, 5: 5, 6: 6, 7: 7}
    elif criticism_query:
        priority_order = {2: 0, 1: 1, 0: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7}
    elif primary_text_query:
        priority_order = {0: 0, 3: 1, 1: 2, 2: 3, 4: 4, 5: 5, 6: 6, 7: 7}
    elif conceptual_query:
        priority_order = {4: 0, 2: 1, 1: 2, 3: 3, 0: 4, 5: 5, 6: 6, 7: 7}
    else:
        priority_order = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7}
    indexed = []
    for index, source in enumerate(sources if isinstance(sources, list) else []):
        item = dict(source)
        # Search providers and older cached records may serialize the priority
        # as a string, or carry a role without its numeric priority. Rebuild
        # incomplete classifications instead of silently ranking them last.
        raw_priority = item.get("evidence_priority")
        try:
            evidence_priority = int(raw_priority)
        except (TypeError, ValueError, OverflowError):
            evidence_priority = None
        if evidence_priority not in range(8):
            item.update(classify_research_source(item))
            evidence_priority = item.get("evidence_priority", 7)
        else:
            item["evidence_priority"] = evidence_priority
        readable = item.get("page_status") in ("accessible", "recovered_alternative") and bool(
            item.get("page_content")
        )
        relevance = item.get("_relevance_score", 0)
        try:
            relevance = float(relevance)
            if not math.isfinite(relevance):
                relevance = 0.0
        except (TypeError, ValueError, OverflowError):
            relevance = 0.0
        priority = priority_order.get(evidence_priority, 99)
        searchable = _normalise(" ".join((
            str(item.get("title") or ""),
            str(item.get("page_content") or item.get("content") or "")[:9000],
            str(item.get("document_type") or ""),
        )))
        purpose_score = 0
        if author_query:
            purpose_score += sum(term in searchable for term in (
                "سيره ذاتيه", "السيره", "حياه المؤلف", "مسيره ادبيه",
                "اعماله", "مؤلفاته", "biography", "bibliography", "career",
            ))
        if movement_query:
            purpose_score += sum(term in searchable for term in (
                "حركه ادبيه", "تيار ادبي", "مدرسه ادبيه", "بيان ادبي",
                "literary movement", "literary school", "manifesto", "historical context",
            ))
        if translation_query:
            purpose_score += sum(term in searchable for term in (
                "ترجمه", "المترجم", "التلقي", "استقبال", "translation",
                "translator", "reception", "translated", "traduction", "traducteur", "reception critique",
            ))
        indexed.append((index, item, readable, relevance, priority, purpose_score))
    indexed.sort(key=lambda row: (
        not row[2],
        -row[5],
        row[4],
        -row[3],
        row[0],
    ))
    return [row[1] for row in indexed]
