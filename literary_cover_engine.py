"""Local philosophical literary-cover renderer.

The renderer deliberately uses a small, curated visual vocabulary and emits
only fixed, self-contained SVG primitives. Manuscript text is never inserted
into SVG markup, so user content cannot inject markup or external resources.
"""
from __future__ import annotations

import base64
import hashlib
import re
import unicodedata


_MOTIFS = [
    {
        "id": "window",
        "label": "نافذة وظلّ",
        "terms": ("نافذة", "زجاج", "انعكاس", "عزلة", "اغتراب", "رؤية", "خارج", "داخل", "حدود", "انتظار"),
        "concept": "حدّ يفصل بين الرؤية والعبور؛ ظلّ لا يطابق مصدره",
        "paths": """
          <path d="M245 170 L755 170 L755 900 L245 900 Z"/>
          <path d="M500 170 V900 M245 535 H755"/>
          <path d="M290 215 L710 215 L710 855 L290 855 Z" opacity=".42"/>
          <path d="M560 570 C650 500 690 610 650 690 C620 755 560 805 500 860"/>
          <path d="M555 585 C470 620 470 710 520 760"/>
          <path d="M250 930 C390 880 570 960 760 875"/>
        """,
    },
    {
        "id": "roots",
        "label": "جذر وانقسام",
        "terms": ("جذر", "أصل", "وراثة", "ذاكرة", "ماض", "هوية", "شجرة", "أب", "جد", "انتماء", "وعي"),
        "concept": "أصل واحد تتشعب عنه مسارات متعارضة",
        "paths": """
          <path d="M500 220 C470 360 525 490 500 625"/>
          <path d="M500 430 C390 350 330 300 270 235 M500 430 C610 330 660 280 735 225"/>
          <path d="M500 620 C390 700 365 805 250 930 M500 620 C610 700 635 810 760 930"/>
          <path d="M500 620 C480 740 510 825 490 960 M500 620 C560 735 555 830 650 900"/>
          <path d="M465 320 C410 275 375 260 340 250 M545 350 C590 300 625 270 680 250"/>
          <path d="M470 225 C450 190 455 155 500 130 C545 155 550 190 530 225"/>
        """,
    },
    {
        "id": "vessel",
        "label": "وعاء متصدّع",
        "terms": ("قلب", "مشاعر", "هش", "كسر", "جرح", "فقد", "حزن", "ذاكرة", "صمت", "روح", "انكسار"),
        "concept": "وعاء يحفظ أثر ما لم يعد قابلاً للاحتواء",
        "paths": """
          <path d="M350 280 C330 410 350 650 410 790 C450 875 550 875 590 790 C650 650 670 410 650 280 Z"/>
          <path d="M350 280 C430 315 570 315 650 280"/>
          <path d="M500 305 L465 430 L525 520 L470 650 L520 760"/>
          <path d="M465 430 L390 475 M525 520 L610 570 M470 650 L390 710"/>
          <path d="M280 835 C370 800 420 820 500 860 C580 900 650 870 720 820"/>
          <path d="M430 240 C460 215 540 215 570 240"/>
        """,
    },
    {
        "id": "threshold",
        "label": "عتبة وسُلّم",
        "terms": ("طريق", "عبور", "باب", "رحلة", "مصير", "اختيار", "سؤال", "بحث", "خلاص", "سجن", "حرية"),
        "concept": "عتبة مفتوحة لا تكشف إن كان العبور ممكناً",
        "paths": """
          <path d="M300 900 V330 L500 170 L700 330 V900"/>
          <path d="M390 900 V390 L500 300 L610 390 V900"/>
          <path d="M500 300 V900"/>
          <path d="M240 900 H760 M330 780 H670 M365 660 H635 M390 550 H610"/>
          <path d="M500 170 C560 250 600 310 610 390"/>
          <path d="M300 330 C240 430 235 600 260 740"/>
        """,
    },
    {
        "id": "mirror",
        "label": "مرآة وانشطار",
        "terms": ("ذات", "وعي", "حقيقة", "وهم", "مرآة", "شك", "تناقض", "ازدواج", "أنا", "آخر", "معرفة"),
        "concept": "سطح يعيد الصورة مع اختلاف لا يمكن تفسيره",
        "paths": """
          <path d="M500 150 C690 150 760 330 735 555 C710 790 620 900 500 900 C380 900 290 790 265 555 C240 330 310 150 500 150 Z"/>
          <path d="M500 170 C455 330 545 450 490 590 C445 700 485 810 500 880"/>
          <path d="M355 330 C405 270 445 250 480 250 M645 330 C595 270 555 250 520 250"/>
          <path d="M330 600 C400 650 430 710 440 780 M670 600 C600 650 570 710 560 780"/>
          <path d="M500 150 V900" opacity=".22"/>
        """,
    },
    {
        "id": "seed",
        "label": "بذرة وفراغ",
        "terms": ("بداية", "ولادة", "احتمال", "أمل", "نهاية", "زمن", "حياة", "موت", "تحول", "نمو", "صمت"),
        "concept": "بذرة صغيرة معلّقة بين التشكل والاختفاء",
        "paths": """
          <path d="M500 260 C630 340 640 510 500 600 C360 510 370 340 500 260 Z"/>
          <path d="M500 600 C470 710 400 790 300 900 M500 600 C530 710 600 790 700 900"/>
          <path d="M500 600 C500 720 500 820 500 940"/>
          <path d="M500 400 C450 470 430 520 420 565 M500 400 C550 470 570 520 580 565"/>
          <path d="M270 300 C350 250 405 240 455 270 M730 300 C650 250 595 240 545 270"/>
        """,
    },
]



_READING_ROLES = (
    {"id": "core", "label": "جوهر العمل", "description": "قراءة تبحث عن الرمز الأقرب إلى الفكرة المركزية.", "terms": ("فكرة", "معنى", "وعي", "حقيقة", "هوية", "وجود", "رؤية", "سؤال", "قيمة", "موقف"), "pairs": ()},
    {"id": "tension", "label": "التوتر الداخلي", "description": "قراءة تلتقط ما يتجاذب النص من قوى أو معانٍ متعارضة.", "terms": ("صراع", "تناقض", "ازدواج", "تمزق", "انقسام", "قلق", "مفارقة", "مقاومة", "تردد"), "pairs": (("داخل", "خارج"), ("اصل", "قطيعة"), ("حقيقة", "وهم"), ("حرية", "قيد"), ("ذاكرة", "نسيان"), ("حياة", "موت"), ("قرب", "بعد"), ("صمت", "كلام"), ("نور", "ظلام"), ("انا", "اخر"), ("ثبات", "تحول"))},
    {"id": "counter", "label": "القراءة المضادّة", "description": "قراءة تفتّش عن المعنى المقابل أو الأثر المستتر خلف الظاهر.", "terms": ("لكن", "غير", "ليس", "بل", "خلاف", "عكس", "ظاهر", "خفي", "قناع", "ظل", "غياب", "انكار", "مستور"), "pairs": (("ظاهر", "خفي"), ("حضور", "غياب"), ("قول", "صمت"), ("يقين", "شك"), ("نجاة", "هلاك"), ("بناء", "هدم"))},
)

def _normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    text = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", text)
    text = re.sub(r"[أإآٱ]", "ا", text)
    text = text.replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي")
    return re.sub(r"\s+", " ", text)


def _sample_sections(manuscript: str) -> tuple[str, str, str]:
    size = len(manuscript)
    return (
        _normalise(manuscript[: min(22000, size)]),
        _normalise(manuscript[max(0, size // 2 - 4500):size // 2 + 4500]),
        _normalise(manuscript[-9000:]),
    )


def _motif_score(item: dict, sections: tuple[str, str, str], title: str, genre: str) -> float:
    """Heuristic signal score: capped repetition, distribution, title and genre cues."""
    title_text, genre_text = _normalise(title), _normalise(genre)
    counts = [sum(section.count(_normalise(term)) for term in item["terms"]) for section in sections]
    total = sum(min(count, 7) for count in counts)
    spread = sum(1 for count in counts if count)
    title_hits = sum(title_text.count(_normalise(term)) for term in item["terms"])
    genre_hits = sum(genre_text.count(_normalise(term)) for term in item["terms"])
    return total + spread * 1.35 + title_hits * 2.5 + genre_hits * 1.5


def _choose_motif(manuscript: str, title: str, genre: str) -> dict:
    sections = _sample_sections(manuscript)
    sample = " ".join(sections)
    scored = [(_motif_score(item, sections, title, genre), item["id"], item) for item in _MOTIFS]
    best_score = max(row[0] for row in scored)
    candidates = [row[2] for row in scored if row[0] == best_score]
    digest = hashlib.sha256((title + sample[:1800] + genre).encode("utf-8")).digest()
    chosen = candidates[int.from_bytes(digest[:2], "big") % len(candidates)]
    if best_score == 0:
        chosen = _MOTIFS[digest[2] % len(_MOTIFS)]
    return chosen


def _reading_visual_layer(role_id: str, motif_id: str = "") -> str:
    """Give each reading lens a motif-aware focal grammar, not just a generic overlay."""
    layers = {
        "core": """<g fill="none" stroke="#766b59" opacity=".42"><ellipse cx="500" cy="560" rx="205" ry="270" stroke-width="1.1"/><ellipse cx="500" cy="560" rx="188" ry="250" stroke-width=".55" stroke-dasharray="1 8"/><path d="M500 245 V315 M500 805 V875 M300 560 H355 M645 560 H700" stroke-width="1"/></g>""",
        "tension": """<g fill="none" stroke="#51483b" opacity=".48" stroke-width="1.15"><path d="M245 360 C365 420 405 505 500 560 C595 615 635 700 755 760"/><path d="M755 360 C635 420 595 505 500 560 C405 615 365 700 245 760"/><path d="M455 535 L500 560 L545 535 M455 585 L500 560 L545 585" stroke-width=".8"/><path d="M280 335 L720 785 M720 335 L280 785" stroke-dasharray="2 10" opacity=".48"/></g>""",
        "counter": """<g fill="none" stroke="#766b59" opacity=".5"><path d="M535 205 C735 245 805 425 770 630 C740 815 635 930 535 930" stroke-width="1.2"/><path d="M565 230 C755 275 825 455 790 655 C760 835 665 945 565 945" stroke-width=".55" stroke-dasharray="3 9"/><path d="M210 760 C315 700 375 705 455 750 M545 370 C625 325 690 330 790 390" stroke-width="1"/></g>""",
    }
    anchors = {"window": (610, 610), "roots": (500, 620), "vessel": (500, 560), "threshold": (500, 550), "mirror": (500, 560), "seed": (500, 500)}
    cx, cy = anchors.get(motif_id, (500, 560))
    if role_id == "core":
        focal = """<g fill="none" stroke="#51483b" opacity=".34"><ellipse cx="{x}" cy="{y}" rx="82" ry="112" stroke-width=".8"/><ellipse cx="{x}" cy="{y}" rx="68" ry="96" stroke-width=".45" stroke-dasharray="1 6"/><circle cx="{x}" cy="{y}" r="4" fill="#51483b" stroke="none"/></g>""".format(x=cx, y=cy)
    elif role_id == "tension":
        focal = """<g fill="none" stroke="#393329" opacity=".42" stroke-width="1.05"><path d="M{x1} {y1} L{x2} {y2} M{x3} {y1} L{x4} {y2}"/><path d="M{x5} {y} H{x6} M{x} {y3} V{y4}" stroke-width=".7"/></g>""".format(x=cx, y=cy, x1=cx-105, x2=cx+105, x3=cx+105, x4=cx-105, y1=cy-78, y2=cy+78, x5=cx-24, x6=cx+24, y3=cy-24, y4=cy+24)
    elif role_id == "counter":
        focal = """<g fill="none" stroke="#766b59" opacity=".46"><path d="M{x1} {y1} C{x2} {y2} {x3} {y3} {x4} {y4}" stroke-width="1.1"/><path d="M{x5} {y5} C{x6} {y6} {x7} {y7} {x8} {y8}" stroke-width=".55" stroke-dasharray="2 7"/></g>""".format(x1=cx+28, y1=cy-118, x2=cx+150, y2=cy-55, x3=cx+145, y3=cy+95, x4=cx+20, y4=cy+130, x5=cx+45, y5=cy-98, x6=cx+130, y6=cy-38, x7=cx+125, y7=cy+78, x8=cx+38, y8=cy+108)
    else:
        focal = ""
    return layers.get(role_id, "") + focal


def _semantic_trace(sections: tuple[str, str, str]) -> tuple[str, str]:
    """Map the strongest recurring semantic opposition to a fixed, safe SVG trace."""
    pairs = (
        ("داخل", "خارج", "الداخل والخارج", "M500 250 C420 420 580 580 500 850", "M300 520 H700"),
        ("حقيقة", "وهم", "الحقيقة والوهم", "M330 300 C650 460 350 650 670 900", "M500 260 V900"),
        ("حرية", "قيد", "الحرية والقيد", "M280 820 C390 700 610 420 720 300", "M280 300 C390 420 610 700 720 820"),
        ("ذاكرة", "نسيان", "الذاكرة والنسيان", "M300 420 C420 300 580 300 700 420", "M300 680 C420 800 580 800 700 680"),
        ("حياة", "موت", "الحياة والموت", "M500 250 C700 420 300 650 500 900", "M320 570 H680"),
        ("حضور", "غياب", "الحضور والغياب", "M300 300 C520 420 480 650 700 850", "M700 300 C480 420 520 650 300 850"),
        ("اصل", "قطيعة", "الأصل والقطيعة", "M500 250 C500 420 420 480 500 570", "M500 590 C580 690 500 760 500 900"),
        ("صمت", "كلام", "الصمت والكلام", "M300 500 C420 400 580 400 700 500", "M300 650 C420 750 580 750 700 650"),
    )
    joined = " ".join(sections)
    ranked = []
    for left, right, label, path_a, path_b in pairs:
        a = min(joined.count(_normalise(left)), 8)
        b = min(joined.count(_normalise(right)), 8)
        score = min(a, b) * 3 + min(a + b, 8) * 0.2
        ranked.append((score, label, path_a, path_b))
    ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
    score, label, path_a, path_b = ranked[0]
    if score <= 0:
        return "", ""
    trace = '<g fill="none" stroke="#51483b" stroke-width="1.35" opacity=".34"><path d="' + path_a + '"/><path d="' + path_b + '" stroke-dasharray="3 8"/><circle cx="500" cy="575" r="9" stroke-width=".8"/><circle cx="500" cy="575" r="2" fill="#51483b" stroke="none"/></g>'
    return trace, label



def _structural_deformation(sections: tuple[str, str, str]) -> tuple[float, float, float, int, int, str]:
    """Derive bounded geometry changes from recurring textual tensions.

    This is deliberately a transparent lexical signal, not a claim to understand
    the manuscript. The returned values alter the central motif itself.
    """
    joined = " ".join(sections)
    signals = (
        ("انشطار", ("حقيقة", "وهم"), ("حضور", "غياب"), ("اصل", "قطيعة")),
        ("انفتاح", ("حرية", "قيد"), ("داخل", "خارج"), ("باب", "عبور")),
        ("امتداد", ("ذاكرة", "نسيان"), ("ماض", "مستقبل"), ("جذر", "اصل")),
        ("انضغاط", ("صمت", "كلام"), ("حياة", "موت"), ("قلب", "هش")),
    )
    ranked = []
    for label, *pairs in signals:
        score = 0
        for left, right in pairs:
            score += min(joined.count(_normalise(left)), 6) + min(joined.count(_normalise(right)), 6)
        ranked.append((score, label))
    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
    score, label = ranked[0]
    if score < 2:
        return 1.0, 1.0, 0.0, 0, 0, "توازن"
    strength = min(score, 12) / 12.0
    if label == "انشطار":
        return 1.0 + .10 * strength, 1.0 - .06 * strength, 2.8 * strength, int(22 * strength), 0, label
    if label == "انفتاح":
        return 1.0 + .12 * strength, 1.0 + .04 * strength, -1.8 * strength, int(-18 * strength), int(-8 * strength), label
    if label == "امتداد":
        return 1.0 - .04 * strength, 1.0 + .12 * strength, .8 * strength, 0, int(-18 * strength), label
    return 1.0 - .12 * strength, 1.0 + .02 * strength, 0.0, 0, int(12 * strength), label



def _engraved_hatching(motif_id: str, digest: bytes, treatment: str) -> str:
    """Build motif-specific, deterministic cross-hatching from safe coordinates."""
    seed = digest[8] % 5
    groups = {
        "window": ([(x, 390 + seed * 3, x + 74, 470 + seed * 3) for x in range(575, 666, 12)], [(x, 720, x + 48, 790) for x in range(545, 610, 11)]),
        "roots": ([(x, 690, x - 42, 760) for x in range(420, 486, 10)], [(x, 690, x + 42, 760) for x in range(514, 580, 10)]),
        "vessel": ([(x, 420, x - 28, 510) for x in range(360, 421, 10)], [(x, 420, x + 28, 510) for x in range(579, 640, 10)]),
        "threshold": ([(x, 865, x + 26, 895) for x in range(300, 390, 12)], [(x, 865, x - 26, 895) for x in range(610, 700, 12)]),
        "mirror": ([(x, 360, x + 38, 420) for x in range(300, 370, 10)], [(x, 360, x - 38, 420) for x in range(630, 700, 10)]),
        "seed": ([(x, 540, x - 32, 590) for x in range(410, 461, 9)], [(x, 540, x + 32, 590) for x in range(539, 590, 9)]),
    }
    first, second = groups.get(motif_id, ([], []))
    paths = [f"M{x1} {y1} L{x2} {y2}" for x1, y1, x2, y2 in first + second]
    if treatment in {"انشطار", "انضغاط"}:
        paths.extend(f"M{x1 + 5} {y1} L{x2 + 5} {y2 - 7}" for x1, y1, x2, y2 in first[::2])
    elif treatment in {"انفتاح", "امتداد"}:
        paths.extend(f"M{x1 - 4} {y1 + 5} L{x2 - 4} {y2 + 5}" for x1, y1, x2, y2 in second[::2])
    if not paths:
        return ""
    opacity = .48 + seed * .025
    return (f'<g fill="none" stroke="#393329" stroke-width=".72" stroke-linecap="round" opacity="{opacity:.3f}">'
            + "".join(f'<path d="{path}"/>' for path in paths) + '</g>')



def _depth_and_negative_space(motif_id: str, composition_id: str, treatment: str, digest: bytes) -> str:
    """Add restrained engraved shadow and optical balance without filling the page."""
    shadows = {
        "window": '<path d="M575 245 C735 330 745 650 625 815 C590 860 555 885 520 900" />',
        "roots": '<path d="M515 245 C625 340 650 470 525 620 C650 700 690 805 785 900" />',
        "vessel": '<path d="M665 300 C690 500 665 690 605 805 C560 885 475 900 430 850" />',
        "threshold": '<path d="M710 345 C770 520 745 730 700 900 L620 900" />',
        "mirror": '<path d="M555 175 C735 250 785 475 720 675 C680 805 610 875 555 900" />',
        "seed": '<path d="M520 275 C655 390 650 515 520 610 C585 730 655 815 735 900" />',
    }
    shadow = shadows.get(motif_id, '')
    shift = {"انشطار": 13, "انفتاح": -10, "امتداد": 7, "انضغاط": -5, "توازن": 0}.get(treatment, 0)
    if composition_id == 'upper':
        guide = '<path d="M250 1010 C390 970 610 970 750 1010" stroke-dasharray="1 9"/>'
        guide_y = 1030
    elif composition_id == 'lower':
        guide = '<path d="M250 405 C390 445 610 445 750 405" stroke-dasharray="1 9"/>'
        guide_y = 425
    else:
        guide = '<path d="M250 1120 C390 1080 610 1080 750 1120" stroke-dasharray="1 9"/>'
        guide_y = 1140
    density = .045 + (digest[9] % 3) * .008
    return '<g fill="none" stroke="#51483b" stroke-width="8" stroke-linecap="round" stroke-linejoin="round" opacity="{:.3f}" transform="translate({} 0)">{}{}</g>'.format(density, shift, shadow, '') + '<g fill="none" stroke="#766b59" stroke-width=".8" opacity=".24">{}<path d="M500 {} v18" /></g>'.format(guide, guide_y)


def _expressive_art_direction(motif_id: str, role_id: str, digest: bytes, treatment: str) -> str:
    """Create a manuscript-seeded, asymmetrical abstract art composition.

    The motif is only a starting metaphor: this layer adds an original visual
    event, varied silhouette, counterform, and print-like tonal planes.
    All coordinates and SVG fragments are generated locally from bounded values.
    """
    palettes = (
        ("#34332f", "#8a7860", "#c7b99f"),
        ("#292d30", "#68777a", "#b8b4a8"),
        ("#40312d", "#987363", "#d0bca5"),
        ("#30352d", "#78816c", "#c3b99a"),
        ("#38323d", "#81758a", "#c7b9aa"),
    )
    palette = palettes[digest[10] % len(palettes)]
    ink, mid, pale = palette
    # Independent bounded coordinates make each manuscript's composition differ.
    vals = [digest[i] for i in range(11, 27)]
    cx = 390 + vals[0] % 220
    cy = 430 + vals[1] % 430
    rx = 105 + vals[2] % 105
    ry = 145 + vals[3] % 145
    dx = 65 + vals[4] % 125
    dy = 55 + vals[5] % 125
    direction = -1 if vals[6] % 2 else 1
    split = 0.42 + (vals[7] % 25) / 100
    # A broken, hand-drawn enclosing contour; intentionally not a perfect emblem.
    outer = (
        f"M {cx-rx} {cy-ry//2} "
        f"C {cx-rx-dx} {cy-ry-dy} {cx-rx//2} {cy-ry-dy} {cx+rx//3} {cy-ry} "
        f"C {cx+rx+dx} {cy-ry+dy//2} {cx+rx+dx//2} {cy+ry//2} {cx+rx//2} {cy+ry} "
        f"C {cx-rx//3} {cy+ry+dy} {cx-rx-dx} {cy+ry//2} {cx-rx} {cy-ry//2} Z"
    )
    # A second displaced contour creates a shadow/counter-image, not a flat icon.
    shadow = f'<path d="{outer}" transform="translate({direction*(18+vals[8]%28)} {12+vals[9]%35})" fill="{mid}" opacity=".13" stroke="{mid}" stroke-width="1.2"/>'
    body = f'<path d="{outer}" fill="{pale}" fill-opacity=".16" stroke="{ink}" stroke-width="2.1" stroke-linejoin="round"/>'
    # Tension seam changes according to the selected reading.
    if role_id == "tension":
        seam = f'<path d="M{cx-rx-35} {cy+dy} C{cx-25} {cy-ry//3} {cx+40} {cy+ry//3} {cx+rx+45} {cy-ry}" fill="none" stroke="{ink}" stroke-width="2.4"/><path d="M{cx+direction*18} {cy-ry-20} l{direction*42} 68 l{-direction*26} 54" fill="none" stroke="{mid}" stroke-width="1.6"/>'
    elif role_id == "counter":
        seam = f'<path d="M{cx-rx-20} {cy-ry//2} C{cx+rx+80} {cy-ry} {cx-rx-65} {cy+ry//2} {cx+rx+20} {cy+ry}" fill="none" stroke="{mid}" stroke-width="2" stroke-dasharray="3 7"/><path d="M{cx+direction*rx//2} {cy-ry-35} C{cx-direction*rx} {cy} {cx+direction*rx} {cy+ry//2} {cx-direction*rx//3} {cy+ry+35}" fill="none" stroke="{ink}" stroke-width="1.1"/>'
    else:
        seam = f'<path d="M{cx-rx//2} {cy+ry+25} C{cx-rx} {cy} {cx+rx} {cy-ry} {cx+rx//2} {cy-ry-25}" fill="none" stroke="{ink}" stroke-width="1.65"/>'
    fragments = []
    for j in range(5):
        x = 180 + (vals[10+j] * 2)
        y = 300 + ((vals[5+j] * 5) % 850)
        w = 22 + vals[j] % 70
        h = 38 + vals[8+j] % 100
        if j % 2:
            d = f"M{x} {y} l{w} {-h//2} l{-w//3} {h} z"
        else:
            d = f"M{x} {y} C{x+w} {y-h} {x+w*2} {y+h//2} {x+w//2} {y+h} "
        fragments.append(f'<path d="{d}" fill="none" stroke="{mid if j%2 else ink}" stroke-width="{.65+(j%3)*.35}" opacity=".48"/>')
    # Sparse engraved orbit marks and a small displaced point of focus.
    orbit = f'<ellipse cx="{cx+direction*dx//2}" cy="{cy-dy//3}" rx="{rx+dx//2}" ry="{ry+dy//3}" transform="rotate({(vals[14]%17)-8} {cx} {cy})" fill="none" stroke="{mid}" stroke-width=".8" stroke-dasharray="1 9" opacity=".65"/>'
    focal = f'<circle cx="{cx+direction*(vals[15]%48)}" cy="{cy-(vals[12]%55)}" r="{3+vals[13]%5}" fill="{ink}" opacity=".72"/>'
    # Subtle tonal field: a torn/offset plane, never a full background panel.
    plane = f'<path d="M{cx-rx-dx} {cy+ry//2} C{cx-rx} {cy+ry+dy} {cx+rx} {cy+ry+dy//2} {cx+rx+dx} {cy+ry//3}" fill="none" stroke="{pale}" stroke-width="18" opacity=".17"/>'
    return f'<g>{plane}{shadow}{body}{seam}{orbit}{focal}{"".join(fragments)}</g>'

def create_literary_cover(manuscript: str, title: str = "", genre: str = "", motif_id: str | None = None, composition_id: str | None = None, reading_role: str | None = None) -> dict:
    if not isinstance(manuscript, str) or len(manuscript.strip()) < 120:
        raise ValueError("insufficient manuscript")
    sections = _sample_sections(manuscript)
    semantic_trace, visual_tension = _semantic_trace(sections)
    motif = next((item for item in _MOTIFS if item["id"] == motif_id), None) if motif_id else None
    motif = motif or _choose_motif(manuscript, title, genre)
    digest = hashlib.sha256((manuscript[:3000] + title).encode("utf-8")).digest()
    rotation = (int.from_bytes(digest[3:5], "big") % 9) - 4
    scale = 0.91 + (digest[5] % 13) / 100
    deform_x, deform_y, deform_skew, deform_dx, deform_dy, structural_treatment = _structural_deformation(sections)
    # A restrained layout system changes the visual centre and negative space
    # without moving the symbolic drawing outside the printable cover area.
    layouts = (
        ("centred", 0, 0, "M190 250 C330 190 670 190 810 250"),
        ("upper", -18, -62, "M170 1120 C340 1060 660 1060 830 1120"),
        ("lower", 22, 68, "M170 300 C340 360 660 360 830 300"),
    )
    layout_index = next((i for i, item in enumerate(layouts) if item[0] == composition_id), digest[7] % 3)
    layout_id, offset_x, offset_y, contour_path = layouts[layout_index]
    composition_marks = f'''<g fill="none" stroke="#766b59" stroke-width="1.05" opacity=".32">
      <path d="{contour_path}"/>
      <path d="M210 1210 C360 1165 640 1165 790 1210" stroke-dasharray="2 9"/>
      <path d="M245 190 V{300 + layout_index * 24} M755 190 V{300 + layout_index * 24}" opacity=".42"/>
    </g>'''
    # Distinct engraved treatments are selected by motif family.
    engraving = {
        "window": """
          <g stroke="#3a342b" stroke-width="1.15" opacity=".62">
            <path d="M585 600 l72 58 M575 615 l78 58 M565 630 l64 52 M555 645 l55 45 M545 660 l46 37"/>
            <path d="M260 960 C370 920 430 975 500 950 S650 930 740 965"/>
          </g>""",
        "roots": """
          <g stroke="#3a342b" stroke-width="1.2" opacity=".62">
            <path d="M470 650 l-65 80 M480 670 l-65 80 M490 690 l-65 80 M510 650 l65 80 M520 670 l65 80 M530 690 l65 80"/>
            <path d="M270 250 l-42 -35 M290 270 l-42 -35 M710 245 l42 -35 M690 265 l42 -35"/>
          </g>""",
        "vessel": """
          <g stroke="#3a342b" stroke-width="1.2" opacity=".62">
            <path d="M375 500 l-32 12 M380 520 l-40 15 M385 540 l-42 16 M615 500 l32 12 M610 520 l40 15 M605 540 l42 16"/>
            <path d="M410 790 l-35 35 M430 810 l-35 35 M570 810 l35 35 M590 790 l35 35"/>
          </g>""",
        "threshold": """
          <g stroke="#3a342b" stroke-width="1.15" opacity=".62">
            <path d="M320 880 l-38 38 M350 880 l-38 38 M380 880 l-38 38 M620 880 l38 38 M650 880 l38 38 M680 880 l38 38"/>
            <path d="M420 410 l-24 24 M440 390 l-24 24 M560 390 l24 24 M580 410 l24 24"/>
          </g>""",
        "mirror": """
          <g stroke="#3a342b" stroke-width="1.15" opacity=".62">
            <path d="M300 470 l65 -28 M295 490 l65 -28 M290 510 l65 -28 M700 470 l-65 -28 M705 490 l-65 -28 M710 510 l-65 -28"/>
            <path d="M420 820 l-28 35 M440 835 l-28 35 M580 835 l28 35 M600 820 l28 35"/>
          </g>""",
        "seed": """
          <g stroke="#3a342b" stroke-width="1.15" opacity=".62">
            <path d="M440 570 l-45 38 M450 580 l-45 38 M460 590 l-45 38 M560 570 l45 38 M550 580 l45 38 M540 590 l45 38"/>
            <path d="M300 900 l-45 25 M320 915 l-45 25 M700 900 l45 25 M680 915 l45 25"/>
          </g>""",
    }.get(motif["id"], "")
    engraving += _engraved_hatching(motif["id"], digest, structural_treatment)
    # All SVG markup is authored here. User text is intentionally excluded.
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="1800" viewBox="0 0 1000 1500" role="img" aria-label="رسم فني رمزي">
<defs>
 <filter id="paper"><feTurbulence type="fractalNoise" baseFrequency=".72" numOctaves="2" seed="{digest[6] % 20}" stitchTiles="stitch"/><feColorMatrix type="saturate" values="0"/><feComponentTransfer><feFuncA type="table" tableValues="0 .055"/></feComponentTransfer></filter>
 <pattern id="grain" width="9" height="9" patternUnits="userSpaceOnUse"><circle cx="2" cy="3" r=".65" fill="#655c4d" opacity=".16"/><circle cx="7" cy="8" r=".45" fill="#655c4d" opacity=".12"/></pattern>
</defs>
<rect width="1000" height="1500" fill="#f1eadb"/>
<rect width="1000" height="1500" filter="url(#paper)" opacity=".5"/>
<rect width="1000" height="1500" fill="url(#grain)" opacity=".34"/>
<g transform="translate({500 + offset_x + deform_dx} {750 + offset_y + deform_dy}) rotate({rotation}) skewX({deform_skew}) scale({scale * deform_x} {scale * deform_y}) translate(-500 -750)" fill="none" stroke="#24221e" stroke-width="2.65" stroke-linecap="round" stroke-linejoin="round">
{motif["paths"]}
</g>
{_expressive_art_direction(motif["id"], reading_role or "core", digest, structural_treatment)}
{_depth_and_negative_space(motif["id"], layout_id, structural_treatment, digest)}
{engraving}
{composition_marks}
{_reading_visual_layer(reading_role or "", motif["id"])}
{semantic_trace}
<g fill="none" stroke="#39342c" stroke-width="1.15" opacity=".48">
 <path d="M155 1040 C280 1000 370 1055 500 1030 S720 1000 845 1045"/>
 <path d="M185 1060 C320 1025 405 1080 500 1055 S700 1030 815 1065"/>
 <path d="M220 1082 C350 1055 420 1100 500 1080 S665 1055 780 1088"/>
</g>
<g fill="none" stroke="#9d8d70" opacity=".42">
 <path d="M105 110 H895 M105 1390 H895" stroke-width="1"/>
 <path d="M125 130 V1370 M875 130 V1370" stroke-width=".65"/>
 <path d="M135 145 H865 M135 1355 H865" stroke-width=".35" stroke-dasharray="2 8"/>
</g>
<rect x="0" y="0" width="1000" height="1500" fill="none" stroke="#9d8d70" stroke-width="1" opacity=".25"/>
</svg>'''
    encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return {
        "data_uri": "data:image/svg+xml;base64," + encoded,
        "motif": motif["label"],
        "concept": motif["concept"],
        "sampled": len(manuscript) > 40000,
        "composition": layout_id,
        "reading_role": reading_role or "",
        "visual_tension": visual_tension,
        "structural_treatment": structural_treatment,
    }



def _role_signal_score(role: dict, item: dict, sections: tuple[str, str, str], title: str, genre: str) -> float:
    """Rank a motif through one explicit interpretive lens; heuristic, not semantic AI."""
    base = _motif_score(item, sections, title, genre)
    whole = " ".join(sections)
    term_hits = sum(min(whole.count(_normalise(term)), 5) for term in role["terms"])
    pair_hits = sum(min(whole.count(_normalise(left)), whole.count(_normalise(right)), 4) for left, right in role["pairs"])
    if role["id"] == "core":
        return base + term_hits * 0.8
    if role["id"] == "tension":
        return base * 0.45 + term_hits * 0.9 + pair_hits * 5.0
    return base * 0.35 + term_hits * 1.65 + pair_hits * 2.0


def create_literary_cover_options(manuscript: str, title: str = "", genre: str = "", limit: int = 3) -> list[dict]:
    """Return distinct motif proposals under core, tension and counter-reading lenses.

    Role assignment is a transparent lexical heuristic over sampled manuscript
    sections, not a claim of human-level semantic or philosophical comprehension.
    """
    if not isinstance(manuscript, str) or len(manuscript.strip()) < 120:
        raise ValueError("insufficient manuscript")
    sections = _sample_sections(manuscript)
    sample = " ".join(sections)
    digest = hashlib.sha256((title + sample[:1800] + genre).encode("utf-8")).digest()
    remaining = list(_MOTIFS)
    layouts = ("centred", "upper", "lower")
    start = digest[4] % len(layouts)
    chosen_layouts = layouts[start:] + layouts[:start]
    selected_roles = _READING_ROLES[:max(1, min(3, int(limit)))]
    options = []
    for index, role in enumerate(selected_roles):
        ranked = []
        for item in remaining:
            score = _role_signal_score(role, item, sections, title, genre)
            tie = hashlib.sha256(digest + role["id"].encode("ascii") + item["id"].encode("ascii")).digest()
            ranked.append((score, tie, item))
        ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
        motif = ranked[0][2]
        remaining.remove(motif)
        rendered = create_literary_cover(manuscript, title, genre, motif_id=motif["id"], composition_id=chosen_layouts[index], reading_role=role["id"])
        rendered["reading_role"] = role["id"]
        rendered["reading_label"] = role["label"]
        rendered["reading_description"] = role["description"]
        options.append(rendered)
    return options
