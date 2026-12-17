"""Independent deterministic Arabic prosody endpoint for LAMINE ACADEMIC CRITIC.

The engine performs the metrical decision; Gemini is not asked to guess the meter.
"""
from collections import Counter, defaultdict
import re

from flask import Blueprint, current_app, jsonify, request

from pyarud import ArudProcessor, MeterKey, MeterVariation, PoemAnalysis, format_poem_report, split_verse_string, tashkeel_ratio
from rate_limit import register_api_rate_limits

prosody_bp = Blueprint("prosody_tools", __name__)
register_api_rate_limits(prosody_bp)

_PROCESSOR = ArudProcessor()
_EXPLICIT_SEPARATORS = (" * ", " ... ", "...", " | ", " — ", " – ", " # ")


def _meter_key(analysis):
    key = analysis.meter_key
    return str(getattr(key, "value", key))


def _explicit_split(line):
    for separator in _EXPLICIT_SEPARATORS:
        if separator in line:
            left, right = line.split(separator, 1)
            if left.strip() and right.strip():
                return left.strip(), right.strip()
    left, right = split_verse_string(line)
    if right.strip():
        return left.strip(), right.strip()
    return None


def _candidate_splits(line):
    explicit = _explicit_split(line)
    if explicit:
        return [(explicit[0], explicit[1], _PROCESSOR.analyze_verse(*explicit), "explicit_separator")]

    words = line.split()
    candidates = []
    for boundary in range(1, len(words)):
        left = " ".join(words[:boundary])
        right = " ".join(words[boundary:])
        analysis = _PROCESSOR.analyze_verse(left, right)
        candidates.append((left, right, analysis, "meter_scored_auto_split"))
    return candidates


def _best_for_meter(candidates, meter):
    matching = [item for item in candidates if _meter_key(item[2]) == meter]
    if not matching:
        return None
    return max(matching, key=lambda item: (bool(item[2].is_valid), float(item[2].score)))


@prosody_bp.post("/api/prosody")
def prosody_analysis():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("text"), str):
        return jsonify({"error": "أرسل القصيدة في حقل نصي صحيح."}), 400

    raw_text = data["text"].strip()
    mode = data.get("mode", "auto")
    if mode not in {"auto", "hemistichs"}:
        return jsonify({"error": "طريقة إدخال الأبيات غير معتمدة."}), 400
    if len(raw_text) < 8:
        return jsonify({"error": "أدخل بيتاً أو قصيدة أطول قليلاً."}), 400
    if len(raw_text) > 24000:
        return jsonify({"error": "القصيدة طويلة جداً؛ الحد الأقصى 24 ألف حرف."}), 400

    lines = [line.strip() for line in raw_text.splitlines()]
    lines = [line for line in lines if line and not re.fullmatch(r"[-_=*ـ•]+", line)]
    if not lines:
        return jsonify({"error": "لم أعثر على أبيات قابلة للتحليل."}), 400

    try:
        chosen_pairs = []
        split_notes = []
        ambiguous_count = 0

        if mode == "hemistichs":
            if len(lines) % 2:
                return jsonify({
                    "error": "عدد الأسطر فردي. عند اختيار (كل شطر في سطر)، يجب إدخال الصدر ثم العجز في سطرين متتاليين."
                }), 400
            chosen_pairs = [(lines[i], lines[i + 1]) for i in range(0, len(lines), 2)]
            split_notes = [
                {"verse": i + 1, "sadr": pair[0], "ajuz": pair[1], "method": "paired_lines"}
                for i, pair in enumerate(chosen_pairs)
            ]
        else:
            # Preserve blank-line stanza boundaries. A stanza may contain two
            # hemistich lines, or three display lines when one hemistich wrapped.
            paragraphs = [
                [part.strip() for part in block.splitlines() if part.strip()]
                for block in re.split(r"\n\s*\n", raw_text)
            ]
            paragraphs = [part for part in paragraphs if part]
            all_candidates = []
            verse_number = 0

            for paragraph in paragraphs:
                groups = []
                if len(paragraph) == 1 or all(_explicit_split(line) for line in paragraph):
                    # Explicitly marked full verses take precedence over stanza pairing.
                    groups = [_candidate_splits(line) for line in paragraph]
                elif len(paragraph) == 2:
                    left, right = paragraph
                    groups = [[(left, right, _PROCESSOR.analyze_verse(left, right), "paired_lines")]]
                elif len(paragraph) == 3:
                    # Test both possible joins; never decide by line length alone.
                    a, b, c = paragraph
                    groups = [[
                        (a + " " + b, c, _PROCESSOR.analyze_verse(a + " " + b, c), "joined_wrapped_lines"),
                        (a, b + " " + c, _PROCESSOR.analyze_verse(a, b + " " + c), "joined_wrapped_lines"),
                    ]]
                elif len(paragraph) % 2 == 0:
                    for offset in range(0, len(paragraph), 2):
                        left, right = paragraph[offset:offset + 2]
                        groups.append([(left, right, _PROCESSOR.analyze_verse(left, right), "paired_lines")])
                else:
                    return jsonify({
                        "error": "تعذر فهم توزيع الأسطر في إحدى الفقرات. افصل كل بيت بسطرين واضحين، أو ضع علامة * بين الصدر والعجز."
                    }), 422

                for candidates in groups:
                    verse_number += 1
                    if not candidates:
                        return jsonify({
                            "error": f"تعذر اقتراح موضع تشطير للبيت رقم {verse_number}. أضف فاصلاً بين الصدر والعجز أو أدخل كل شطر في سطر مستقل."
                        }), 422
                    all_candidates.append(candidates)

            # Select the best split independently for each verse. Do not force a
            # poem-wide meter onto lines that the engine does not independently validate.
            for index, candidates in enumerate(all_candidates):
                ranked = sorted(
                    candidates,
                    key=lambda item: (bool(item[2].is_valid), float(item[2].score)),
                    reverse=True
                )
                selected = ranked[0]
                if len(ranked) > 1:
                    first_rank = (bool(ranked[0][2].is_valid), float(ranked[0][2].score))
                    second_rank = (bool(ranked[1][2].is_valid), float(ranked[1][2].score))
                    if first_rank[0] == second_rank[0] and abs(first_rank[1] - second_rank[1]) <= 0.015:
                        ambiguous_count += 1
                chosen_pairs.append((selected[0], selected[1]))
                split_notes.append({
                    "verse": index + 1,
                    "sadr": selected[0],
                    "ajuz": selected[1],
                    "method": selected[3]
                })



        verse_analyses = [
            _PROCESSOR.analyze_verse(sadr, ajuz, verse_index=index)
            for index, (sadr, ajuz) in enumerate(chosen_pairs)
        ]
        ratio = sum(tashkeel_ratio(line) for line in lines) / len(lines)
        unknown_key = str(MeterKey.UNKNOWN)
        meter_keys = [str(item.meter_key) for item in verse_analyses]
        recognized_keys = {key for key in meter_keys if key not in {unknown_key, "unknown", "MeterKey.UNKNOWN"}}
        valid_count = sum(1 for item in verse_analyses if item.is_valid)
        # A meter is confirmed only when every verse independently scans,
        # all verses agree, and the input has sufficient diacritics.
        homogeneous = (
            len(recognized_keys) == 1
            and all(key in recognized_keys for key in meter_keys)
            and valid_count == len(verse_analyses)
            and ratio >= 0.35
        )
        average_score = (
            sum(float(item.score) for item in verse_analyses) / len(verse_analyses)
            if verse_analyses else 0.0
        )
        rawi_counts = Counter(
            item.qafiyah.rawi for item in verse_analyses
            if item.qafiyah and item.qafiyah.rawi
        )
        representative = verse_analyses[0] if homogeneous and verse_analyses else None
        poem = PoemAnalysis(
            meter_key=representative.meter_key if representative else MeterKey.UNKNOWN,
            meter_name_ar=representative.meter_name_ar if representative else "غير متجانس / غير محسوم",
            meter_name_en=representative.meter_name_en if representative else "Mixed / undetermined",
            bahr_type=representative.bahr_type if representative else MeterVariation.UNKNOWN,
            verses=verse_analyses,
            average_score=average_score,
            is_homogeneous=homogeneous,
            dominant_rawi=rawi_counts.most_common(1)[0][0] if rawi_counts else None,
            total_verses=len(verse_analyses),
            valid_verses_count=valid_count,
            rhyme_faults=_PROCESSOR.qafiyah_analyzer.detect_rhyme_faults(
                [item.qafiyah for item in verse_analyses]
            ),
            has_tasri=bool(verse_analyses and verse_analyses[0].is_tasri),
        )
        report = format_poem_report(poem, lang="ar", style="markdown", color=False)
        warnings = []
        if ratio < 0.35:
            warnings.append(
                "النص قليل التشكيل. الحركات غير المكتوبة قد تغيّر التقطيع؛ لذلك يلزم ضبط الكلمات الملتبسة قبل اعتماد النتيجة."
            )
        if ambiguous_count:
            warnings.append(
                f"تعذّر ترجيح موضع تشطير وحيد بثقة في {ambiguous_count} بيت/أبيات؛ راجع الشطرين المقترحين أدناه."
            )
        if not poem.is_homogeneous:
            warnings.append("لم يتفق التحليل المستقل للأبيات على بحر واحد؛ لذلك لم يُفرض بحر موحد على القصيدة.")
        if poem.valid_verses_count < poem.total_verses:
            warnings.append(f"لم يثبت الوزن على صورته الصحيحة إلا في {poem.valid_verses_count} من {poem.total_verses} بيتاً وفق التقطيع الحالي؛ راجع التشكيل والتشطير قبل اعتماد الحكم.")

        split_lines = ["", "### التشطير الذي اعتمده المحرك"]
        for item in split_notes:
            split_lines.append(
                f"{item['verse']}. **الصدر:** {item['sadr']}  \n   **العجز:** {item['ajuz']}"
            )
        split_lines.extend([
            "",
            "تنبيه: درجة التوافق التي يعرضها المحرك ليست احتمالاً إحصائياً، والتقطيع الآلي لا يغني عن مراجعة التشكيل والسياق الصوتي."
        ])
        if warnings:
            split_lines.extend(["", "### تنبيهات الدقة"])
            split_lines.extend(f"- {warning}" for warning in warnings)

        return jsonify({
            "report": report + "\n" + "\n".join(split_lines),
            "meter": poem.meter_name_ar,
            "meter_status": "confirmed" if poem.is_homogeneous else ("needs_tashkeel" if ratio < 0.35 else "mixed_or_unconfirmed"),
            "valid_verses": poem.valid_verses_count,
            "total_verses": poem.total_verses,
            "homogeneous": poem.is_homogeneous,
            "tashkeel_ratio": round(ratio, 3),
            "warnings": warnings,
            "splits": split_notes,
            "engine": "PyArud deterministic prosody engine"
        })
    except Exception as exc:
        current_app.logger.exception("Arabic prosody analysis failed")
        return jsonify({
            "error": "تعذر إكمال التقطيع العروضي. لم نصدر حكماً تخمينياً؛ أعد المحاولة أو راجع طريقة إدخال الأبيات."
        }), 500
