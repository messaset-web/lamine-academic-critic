"""Independent deterministic Arabic prosody endpoint for LAMINE ACADEMIC CRITIC.

The engine performs the metrical decision; Gemini is not asked to guess the meter.
"""
from collections import defaultdict
import re

from flask import Blueprint, current_app, jsonify, request

from pyarud import ArudProcessor, format_poem_report, split_verse_string, tashkeel_ratio
from rate_limit import register_api_rate_limits

prosody_bp = Blueprint("prosody_tools", __name__)
register_api_rate_limits(prosody_bp)

_PROCESSOR = ArudProcessor()
_EXPLICIT_SEPARATORS = (" * ", " ... ", "...", " | ", " — ", " – ", " # ", "\\t")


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
        return [(explicit[0], explicit[1], _PROCESSOR.analyze_verse(*explicit), False)]

    words = line.split()
    candidates = []
    for boundary in range(1, len(words)):
        left = " ".join(words[:boundary])
        right = " ".join(words[boundary:])
        analysis = _PROCESSOR.analyze_verse(left, right)
        candidates.append((left, right, analysis, True))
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

    lines = [re.sub(r"\\s+", " ", line).strip() for line in raw_text.splitlines()]
    lines = [line for line in lines if line and not re.fullmatch(r"[-_=*ـ•\\s]+", line)]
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
            all_candidates = []
            for index, line in enumerate(lines):
                candidates = _candidate_splits(line)
                if not candidates:
                    return jsonify({
                        "error": f"تعذر اقتراح موضع تشطير للبيت رقم {index + 1}. أضف فاصلاً بين الصدر والعجز أو أدخل كل شطر في سطر مستقل."
                    }), 422
                all_candidates.append(candidates)

            # Vote by the strongest candidate for each meter in each verse.
            meter_totals = defaultdict(lambda: [0, 0, 0.0])
            for candidates in all_candidates:
                per_meter = {}
                for item in candidates:
                    key = _meter_key(item[2])
                    if key and key.lower() not in {"unknown", "meterkey.unknown"}:
                        current = per_meter.get(key)
                        rank = (bool(item[2].is_valid), float(item[2].score))
                        if current is None or rank > (bool(current[2].is_valid), float(current[2].score)):
                            per_meter[key] = item
                for key, item in per_meter.items():
                    meter_totals[key][0] += int(bool(item[2].is_valid))
                    meter_totals[key][1] += 1
                    meter_totals[key][2] += float(item[2].score)

            if meter_totals:
                global_meter = max(
                    meter_totals,
                    key=lambda key: tuple(meter_totals[key])
                )
            else:
                global_meter = None

            for index, candidates in enumerate(all_candidates):
                selected = _best_for_meter(candidates, global_meter) if global_meter else None
                if selected is None:
                    selected = max(
                        candidates,
                        key=lambda item: (bool(item[2].is_valid), float(item[2].score))
                    )
                ranked = sorted(
                    candidates,
                    key=lambda item: (bool(item[2].is_valid), float(item[2].score)),
                    reverse=True
                )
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
                    "method": "explicit_separator" if not selected[3] else "meter_scored_auto_split"
                })

        poem = _PROCESSOR.analyze_poem(chosen_pairs)
        report = format_poem_report(poem, lang="ar", style="markdown", color=False)
        ratio = sum(tashkeel_ratio(line) for line in lines) / len(lines)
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
            warnings.append("توجد مؤشرات إلى تفاوت الأوزان بين الأبيات؛ لا يصح فرض بحر واحد على القصيدة كلها.")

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
            "report": report + "\\n" + "\\n".join(split_lines),
            "meter": poem.meter_name_ar,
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
