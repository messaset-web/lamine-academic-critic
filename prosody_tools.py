"""Specialized classical Arabic prosody analysis with an adversarial review pass.

The language model proposes vocalization and scansion; the second pass audits every
hemistich independently. The endpoint deliberately refuses to force a meter when
the supplied spelling or evidence is insufficient.
"""
import json
import re
import unicodedata

from flask import Blueprint, jsonify, request
from rate_limit import register_api_rate_limits
from arabic_tools import _call_gemini

prosody_bp = Blueprint("prosody", __name__)
register_api_rate_limits(prosody_bp)

TANWEEN = set("ًٌٍ")
SHORT_VOWELS = set("َُِ")
SUKUN = "ْ"
SHADDA = "ّ"


def _prosody_structure(text):
    """Parse explicit hemistich boundaries and reject mixed ambiguous layouts."""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    pairs = []
    warnings = []
    if any("|" in line for line in lines):
        for index, line in enumerate(lines, 1):
            if "|" not in line:
                return [], ["تنسيق القصيدة مختلط: بعض الأسطر تستخدم | وبعضها لا. استخدم الفاصل في جميع الأبيات أو ضع كل شطر في سطر مستقل."]
            parts = [part.strip() for part in line.split("|")]
            if len(parts) != 2 or not all(parts):
                return [], [f"السطر {index}: يجب أن يحتوي فاصل تشطير واحداً بين شطرين غير فارغين."]
            pairs.append({"line": index, "sadr": parts[0], "ajuz": parts[1], "boundary": "explicit"})
    else:
        if len(lines) % 2:
            return [], ["عدد الأسطر فردي؛ أضف الشطر الناقص أو استخدم | لتحديد كل بيت."]
        for offset in range(0, len(lines), 2):
            pairs.append({
                "line": offset // 2 + 1,
                "sadr": lines[offset],
                "ajuz": lines[offset + 1],
                "boundary": "paired_lines"
            })
        if pairs:
            warnings.append("اعتُبر كل سطر شطراً مستقلاً، واقترنت الأسطر المتتالية لتكوين الأبيات؛ راجع هذا التقسيم.")
    return pairs, warnings
def _prosody_syllable_pattern(hemistich):
    """Derive a cautious syllable-weight sequence from explicitly vocalized Arabic.

    This is a phonetic aid, not a meter classifier. Ambiguous or incompletely
    vocalized material returns no pattern rather than an invented reading.
    """
    normalized = unicodedata.normalize("NFC", hemistich or "")
    matches = list(re.finditer(
        r"([\u0621-\u063A\u0641-\u064A])([\u064B-\u065F\u0670]*)",
        normalized
    ))
    tokens = [(match.group(1), match.group(2)) for match in matches]
    if not tokens:
        return {"pattern": None, "syllables": [], "reason": "لا توجد حروف عربية قابلة للتقطيع."}

    phonemes = []
    for index, (letter, marks) in enumerate(tokens):
        same_word = index > 0 and normalized[matches[index - 1].end():matches[index].start()] == ""
        if letter in "اىوي" and not marks and same_word and phonemes and phonemes[-1] == "V":
            previous = tokens[index - 1][1] if index else ""
            compatible = (
                (letter in "اى" and "َ" in previous)
                or (letter == "و" and "ُ" in previous)
                or (letter == "ي" and "ِ" in previous)
            )
            if compatible:
                phonemes[-1] = "L"
                continue

        has_short = any(mark in marks for mark in SHORT_VOWELS)
        has_tanween = any(mark in marks for mark in TANWEEN)
        has_sukun = SUKUN in marks
        if not (has_short or has_tanween or has_sukun):
            return {"pattern": None, "syllables": [], "reason": "توجد حروف لا يظهر ضبطها؛ لا يمكن تثبيت القراءة الصوتية."}

        phonemes.append("C")
        if SHADDA in marks:
            phonemes.append("C")
        if has_short or has_tanween:
            phonemes.append("V")
        if has_tanween:
            phonemes.append("C")

    syllables = []
    index = 0
    while index < len(phonemes):
        if phonemes[index] != "C" or index + 1 >= len(phonemes) or phonemes[index + 1] not in ("V", "L"):
            if index == len(phonemes) - 1 and phonemes[index] == "C" and syllables:
                syllables[-1] = "–"
                break
            return {"pattern": None, "syllables": [], "reason": "تعذر تقسيم السلسلة الصوتية إلى مقاطع عربية سليمة."}
        nucleus = phonemes[index + 1]
        if nucleus == "L":
            syllables.append("–")
            index += 2
        else:
            syllables.append("⏑")
            index += 2
            if index < len(phonemes) and phonemes[index] == "C":
                next_is_onset = index + 1 < len(phonemes) and phonemes[index + 1] in ("V", "L")
                if not next_is_onset:
                    syllables[-1] = "–"
                    index += 1
                    if index == len(phonemes) - 1 and phonemes[index] == "C":
                        syllables[-1] = "–"
                        index += 1

    return {"pattern": "".join(syllables), "syllables": syllables, "reason": None}


def _prosody_vocalization_audit(hemistich):
    """Audit diacritic coverage and expose a pattern only when parsing is safe."""
    tokens = re.findall(
        r"([\u0621-\u063A\u0641-\u064A])([\u064B-\u065F\u0670]*)",
        unicodedata.normalize("NFC", hemistich or "")
    )
    syllabification = _prosody_syllable_pattern(hemistich)
    shaddas = sum(SHADDA in marks for _, marks in tokens)
    sukun = sum(SUKUN in marks for _, marks in tokens)
    tanween = sum(any(mark in marks for mark in TANWEEN) for _, marks in tokens)
    marked = sum(
        any(mark in marks for mark in SHORT_VOWELS) or SUKUN in marks
        or any(mark in marks for mark in TANWEEN)
        for _, marks in tokens
    )
    letters = len(tokens)
    # A bare ا/و/ي can function as a long-vowel letter only when it is
    # adjacent to a compatible short vowel in the same written word.
    inferred_long_vowels = []
    for index, (letter, marks) in enumerate(tokens):
        if letter not in "اوى" or marks or index == 0:
            continue
        previous_letter, previous_marks = tokens[index - 1]
        previous_match_end = None
        current_match_start = None
        # Re-check spans so whitespace/punctuation cannot be crossed.
        span_matches = list(re.finditer(
            r"([\\u0621-\\u063A\\u0641-\\u064A])([\\u064B-\\u065F\\u0670]*)",
            unicodedata.normalize("NFC", hemistich or "")
        ))
        previous_match_end = span_matches[index - 1].end()
        current_match_start = span_matches[index].start()
        adjacent = previous_match_end == current_match_start
        compatible = (
            (letter == "ا" and "َ" in previous_marks)
            or (letter == "و" and "ُ" in previous_marks)
            or (letter == "ي" and "ِ" in previous_marks)
        )
        if adjacent and compatible:
            inferred_long_vowels.append(index + 1)

    unmarked_letters = [
        {"index": index + 1, "letter": letter}
        for index, (letter, marks) in enumerate(tokens)
        if not (
            any(mark in marks for mark in SHORT_VOWELS)
            or SUKUN in marks
            or any(mark in marks for mark in TANWEEN)
        )
    ]
    inferred_set = set(inferred_long_vowels)
    unresolved_unmarked_letters = [
        item for item in unmarked_letters if item["index"] not in inferred_set
    ]
    effective_marked = marked + len(inferred_long_vowels)
    ratio = round(effective_marked / letters, 3) if letters else 0.0
    complete = syllabification["pattern"] is not None
    return {
        "arabic_letters": letters,
        "explicitly_vocalized_letters": marked,
        "inferred_long_vowel_letters": inferred_long_vowels,
        "unmarked_letters": unmarked_letters,
        "unresolved_unmarked_letters": unresolved_unmarked_letters,
        "vocalization_coverage": ratio,
        "shadda_count": shaddas,
        "sukun_count": sukun,
        "tanween_count": tanween,
        "fully_vocalized": complete,
        "complete_diacritic_coverage": complete,
        "syllable_pattern": syllabification["pattern"],
        "syllables": syllabification["syllables"],
        "syllabification_reason": syllabification["reason"],
        "pattern_assumption": "المقاطع بحسب الحركات المكتوبة؛ لا يحسم هذا النمط وحده أثر الوقف في نهاية الشطر."
    }


def _prosody_pattern_consistency(audit):
    """Compare repeated fully derived hemistich patterns across the poem."""
    result = {}
    for side in ("sadr", "ajuz"):
        available = [
            (item["bayt"], item[side]["syllable_pattern"])
            for item in audit if item.get(side, {}).get("syllable_pattern")
        ]
        counts = {}
        for _, pattern in available:
            counts[pattern] = counts.get(pattern, 0) + 1
        dominant = max(counts, key=counts.get) if counts else None
        matching = counts.get(dominant, 0) if dominant else 0
        result[side] = {
            "comparable_count": len(available),
            "distinct_patterns": len(counts),
            "dominant_pattern": dominant,
            "dominant_count": matching,
            "matching_bayts": [bayt for bayt, pattern in available if pattern == dominant] if dominant else [],
            "irregular_bayts": [bayt for bayt, pattern in available if pattern != dominant] if dominant else [],
            "regularity_ratio": round(matching / len(available), 3) if available else None
        }
    result["interpretation"] = (
        "انتظام النمط المكتوب قرينة أولية فقط، وليس تعييناً للبحر؛ "
        "قد تغيّر الزحافات والعلل والوقف والوصل صورة المقاطع."
    )
    return result


def _prosody_preflight(text):
    pairs, warnings = _prosody_structure(text)
    if not pairs:
        detail = " ".join(warnings)
        return None, {"error": detail or "تعذر تحديد الشطرين. افصل الصدر عن العجز بالرمز |، أو ضع كل شطر في سطر مستقل."}
    audit = []
    for pair in pairs:
        sadr_audit = _prosody_vocalization_audit(pair["sadr"])
        ajuz_audit = _prosody_vocalization_audit(pair["ajuz"])
        audit.append({
            "bayt": pair["line"],
            "boundary": pair["boundary"],
            "sadr": sadr_audit,
            "ajuz": ajuz_audit,
            "both_fully_vocalized": sadr_audit["fully_vocalized"] and ajuz_audit["fully_vocalized"]
        })
    return {
        "bayt_count": len(pairs),
        "pairs": pairs,
        "audit": audit,
        "warnings": warnings,
        "all_fully_vocalized": bool(audit) and all(item["both_fully_vocalized"] for item in audit),
        "pattern_consistency": _prosody_pattern_consistency(audit)
    }, None


PROSODY_SYSTEM = r"""
أنت خبير متخصص في علم العروض العربي الخليلي، لا ناقد انطباعي ولا مولّد أسماء بحور.
مهمتك تقطيع القصيدة العمودية وفق نظام الشطرين، وتعيين البحر بعد فحص الوزن لا قبله.

قواعد صارمة:
1. لا تستنتج البحر من نغمة النص أو قافيته أو عدد كلماته. لا بد من تقطيع صوتي لكل شطر.
2. البيت العمودي يتكون من صدر وعجز. افحص كل شطر مستقلاً، ثم افحص انتظام الأبيات كلها.
3. ميّز بين الكتابة العروضية والنحوية: احذف ما لا ينطق، وأثبت ما ينطق، وفك الإدغام عند الحاجة، وراعِ الوصل والوقف، والتنوين، وهمزة الوصل، والحروف المشددة.
4. قبل التقطيع، نفّذ ضبطاً آلياً للكلمات غير المشكولة اعتماداً على النحو والسياق والمعنى، واعرض نسخة مضبوطة مستقلة لكل شطر. لا تجعل الوزن وحده دليلاً لاختيار الحركة، ولا تغيّر حركة نحوية أو صرفية لمجرد إنقاذ الوزن. علّم المواضع متعددة القراءة بـ(؟)، واعرض البدائل المؤثرة في الوزن. إذا تعذّر الضبط بثقة، صرّح بذلك ولا تخترع يقيناً.
5. اكتب التقطيع إلى مقاطع صوتية قصيرة وطويلة، ثم التفعيلات، ثم قابلها بوزن البحر. لا تكتفِ بذكر التفعيلات النهائية.
5 مكرر. إذا وُجد نمط مقاطع صوتية آلي في بيانات الفحص الأولي، فاعرضه كما هو ثم افحصه عروضياً. هذا النمط مساعد صوتي وليس حكماً بالبحر؛ لا تغيّره لمجاراة البحر المفترض، ولا تستنتج منه تفعيلات لا تطابقه. النمط الآلي مبني على الحركات المكتوبة ولا يحسم أثر الوقف في نهاية الشطر؛ افحص صورة الوصل والوقف عند الحاجة. إذا كان النمط غير متاح فاذكر سبب عدم الحسم ولا تخترع نمطاً.
6. استخدم أسماء البحور الخليلية الستة عشر: الطويل، المديد، البسيط، الوافر، الكامل، الهزج، الرجز، الرمل، السريع، المنسرح، الخفيف، المضارع، المقتضب، المجتث، المتقارب، المتدارك.
7. راعِ الزحافات والعلل المعروفة ومواضعها، ولا تسمّ كل اختلاف كسرًا. وفي المقابل لا تبرر خللاً حقيقياً بزحاف لا يجوز في ذلك الموضع.
8. افحص الصدر والعجز معاً. قد يوافق أحدهما وزناً ويختل الآخر؛ لا تصنّف البيت موزوناً إذا لم يستقم شطراه.
9. ميّز بين: بحر مرجّح، وزن محتمل يحتاج ضبطاً، شطر مستقيم وآخر مكسور، كسر صريح، وعدم كفاية النص للحسم.
10. لا تفرض أقرب بحر إذا لم يطابق الوزن. اذكر أن الوزن غير محسوم أو خارج الأوزان التي أمكن إثباتها.
11. لا تخترع بيتاً أو كلمة أو حركة من النص. كل شاهد يجب أن يكون من النص المدخل.
12. لا تخلط بين التفعيلة الشعرية وبين التفعيلة النحوية أو الإيقاع الحر. ولا تسمِّ قصيدة التفعيلة عمودية لمجرد تكرار تفعيلة.
13. لا تعدّل النص. أي اقتراح ضبط أو كتابة عروضية يوضع في عمود منفصل ولا يستبدل الأصل.
14. إذا أُدخل كل بيت في سطر واحد ولم يفصل الصدر عن العجز، اقترح موضع الفصل وصرّح أنه استنتاج يحتاج مراجعة. إذا استُخدم الرمز | فاعتبره فاصل الشطرين ولا تنقله إلى التقطيع.
15. لا تساوِ بين صحة البحر وصحة القصيدة فنياً؛ هذا الفحص عروضي فقط.

في كل شطر اعرض القالب التالي بالترتيب نفسه، ولا تدمج مراحله في فقرة واحدة:
### النص الأصلي
### الضبط الآلي المقترح
### الكلمات الملتبسة وبدائلها
### الكتابة العروضية
### المقاطع والتفعيلات
### الحكم على الشطر
تحت عنوان الضبط الآلي المقترح، اكتب الشطر كاملاً مضبوطاً لا كلمات متفرقة فقط. إذا كان الشطر مضبوطاً أصلاً فاذكر أن الضبط الأصلي هو المعتمد. لا تضع علامة (؟) على كلمة إلا إذا كانت لها قراءتان لغويتان معتبرتان؛ وفسّر موضع العلامة في جدول الالتباس.
في كل شطر اعرض:
- النص الأصلي كما ورد دون أي تعديل.
- النص بعد الضبط الكامل المقترح، مع وضع (؟) فوق/بعد المواضع التي لا يمكن حسم حركتها من السياق وحده.
- جدول الكلمات الملتبسة: الكلمة، أوجه الضبط الممكنة، العامل النحوي أو الصرفي، وأثر كل وجه في الوزن. لا تعرض بديلاً غير صحيح لغوياً لمجرد أنه يوافق البحر.
- الضبط الصوتي المقترح، مع التنبيه إلى الاحتمال.
- الكتابة العروضية.
- المقاطع الصوتية (قصير/طويل) مع توضيح الرمز.
- التفعيلات مع بيان موضع الزحاف أو العلة إن وجدا.
- الحكم: مستقيم، محتمل، مكسور، أو غير قابل للحسم.
ثم اختم بجدول الأبيات، والبحر الأرجح أو عدم ثبوته، ومواضع الكسر المحددة إن وجدت.
"""

FIRST_PROMPT = r"""
حلّل القصيدة التالية تحليلاً عروضياً مستقلاً من الصفر. لا تبدأ بافتراض البحر.
نفّذ أولاً ضبطاً آلياً للكلمات غير المشكولة اعتماداً على النحو والسياق والمعنى، واعرض نسخة مضبوطة لكل شطر. لا تستخدم البحر لفرض الحركات. عند تعدد القراءة، اعرض البدائل التي تغيّر الوزن واحتفظ بالحكم العروضي مشروطاً بها. بعد ذلك فقط ابدأ الكتابة العروضية والتقطيع.
أولاً حدّد هل النص عمودي فعلاً. ثم افصل كل بيت إلى صدر وعجز. إذا لم يضع المستخدم
الفاصل | فاستنتج موضع الفصل بحذر، واذكر أن هذا الاستنتاج غير مؤكد. بعد ذلك قطّع
كل شطر، واكتب المقاطع والتفعيلات، وافحص الزحافات والعلل، وقارن جميع الأبيات.
لا تستخدم عبارة "على بحر..." قبل عرض أدلة التقطيع.

النص:
<poem>
{poem}
</poem>

أخرج تقريراً منظماً بهذه العناوين الثابتة وبالترتيب:
# تشخيص الشكل
# منهج الرموز والضبط
# التقطيع التفصيلي بيتاً بيتاً
داخل كل شطر استخدم العناوين الفرعية الثابتة المذكورة أعلاه. لا تحذف مرحلة الضبط حتى إذا كان النص مشكولاً؛ في هذه الحالة اذكر أن الضبط الأصلي صالح مبدئياً ولا تعِد تشكيله بلا داعٍ.
# جدول انتظام الصدور والأعجاز
# البحر أو البحور المحتملة مع سبب الترجيح
# مواضع الكسر وأثرها الوزني
# الحكم العروضي النهائي وحدود اليقين
"""

REVIEW_SYSTEM = r"""
أنت محكّم عروض خليلي مستقل، ومهمتك تدقيق تقرير التقطيع لا تحسين أسلوبه.
دقّق أولاً الضبط الآلي المقترح كلمةً كلمةً من جهة النحو والصرف والسياق، ولا تقبل حركة أُضيفت فقط لتوافق البحر. إذا كانت للكلمة قراءتان صحيحتان، فاحتفظ بالاحتمالين وبيّن أثر كل منهما في الوزن.
أعد تقطيع النص الأصلي بنفسك، ولا تثق بالمسودة. دقق خصوصاً:
- صحة الفصل بين الصدر والعجز.
- مطابقة الكتابة العروضية للنطق العربي.
- عدّ المقاطع القصيرة والطويلة.
- صحة التفعيلات وترتيبها.
- جواز الزحاف أو العلة في الموضع المحدد.
- ثبات البحر في جميع الأبيات وعدم التسرع في إعلان بحر من بيت واحد.
- عدم الخلط بين التفعيلات المتشابهة في أكثر من بحر.
إذا لم تكن الحركات أو حدود الشطر محسومة، لا تصطنع اليقين.
احذف أي تقطيع أو تعليل لا تستطيع إثباته. أخرج التقرير النهائي المصحح فقط، مع الحفاظ على القالب والعناوين الثابتة لكل شطر: النص الأصلي، الضبط الآلي المقترح، الكلمات الملتبسة وبدائلها، الكتابة العروضية، المقاطع والتفعيلات، الحكم على الشطر. لا تسقط مرحلة الضبط عند مراجعة التقرير، ولا تخلط النص الأصلي بالنسخة المضبوطة.
"""

@prosody_bp.post("/api/prosody")
def analyze_prosody():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("text"), str):
        return jsonify({"error": "أرسل القصيدة في حقل نصي صحيح بصيغة JSON."}), 400

    poem = data["text"].strip()
    if len(poem) < 20:
        return jsonify({"error": "أدخل قصيدة أو مقطعاً لا يقل عن عشرين حرفاً."}), 400
    if len(poem) > 12000:
        return jsonify({"error": "القصيدة طويلة جداً؛ الحد الأقصى 12 ألف حرف."}), 400

    preflight, preflight_error = _prosody_preflight(poem)
    if preflight_error:
        return jsonify(preflight_error), 400
    if preflight["bayt_count"] > 100:
        return jsonify({"error": "الحد الأقصى للتحليل العروضي هو 100 بيت في الطلب الواحد."}), 400

    preflight_json = json.dumps(preflight, ensure_ascii=False, indent=2)
    prompt = FIRST_PROMPT.format(poem=poem) + (
        "\n\nنتيجة الفحص البنيوي الأولي المستقل (بيانات مساعدة وليست حكماً بالبحر):\n"
        + preflight_json
        + "\n\nاستعمل هذه البيانات للتحقق من عدد الأبيات وحدود الأشطر ودرجة التشكيل. "
        "إذا لم يكن النص مشكولاً بالكامل فلا تدّعِ أن التقطيع الصوتي محسوم؛ اذكر "
        "مواضع الحاجة إلى الضبط. لا تساوِ بين اكتمال التشكيل وصحة الوزن."
    )
    draft, first_model, error = _call_gemini(
        prompt, PROSODY_SYSTEM, max_output_tokens=8500
    )
    if error:
        return jsonify({"error": error["error"]}), error["status"]

    review_prompt = f"""راجع التقطيع مراجعة عروضية مستقلة، ثم أخرج التقرير النهائي المصحح فقط.

النص الأصلي:
<poem>
{poem}
</poem>

الفحص البنيوي والتشكيل:
{preflight_json}

المسودة:
<draft>
{draft}
</draft>

أعد فحص كل شطر ولا تكتفِ بتحرير المسودة. إذا كان البحر المعلن لا يطابق جميع الأبيات
فصحح الحكم. لا تخفِ الكسر، ولا تسمح بزحاف غير جائز لتبريره. إذا لم يمكن الحسم بسبب
غياب التشكيل أو غموض التشطير فاذكر ذلك بوضوح. لا تضف أبياتاً ولا تغيّر النص الأصلي.
"""
    final_report, review_model, review_error = _call_gemini(
        review_prompt,
        REVIEW_SYSTEM,
        model_override=first_model,
        max_output_tokens=9000
    )
    if review_error:
        return jsonify({
            "error": "أُنجز التقطيع الأولي، لكن تعذرت المراجعة العروضية الثانية؛ لم نعرض نتيجة غير مدققة. "
                     + review_error["error"]
        }), review_error["status"]

    return jsonify({
        "report": final_report,
        "reviewed": True,
        "preflight": {
            "bayt_count": preflight["bayt_count"],
            "all_fully_vocalized": preflight["all_fully_vocalized"],
            "audit": preflight["audit"],
            "warnings": preflight["warnings"],
            "pattern_consistency": preflight["pattern_consistency"]
        },
        "first_model": first_model,
        "review_model": review_model
    })
