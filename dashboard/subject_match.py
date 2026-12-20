"""مطابقة مادة الفاحص (من بياناته) مع مادة الاستمارة التي يسلّمها."""

FAMILIES = {
    "physics": ("physics", "physics_bilingual"),
    "chemistry": ("chemistry", "chemistry_bilingual"),
    "biology": ("biology", "biology_bilingual"),
    "environment": ("environmental_science",),
    "math": ("advanced_math", "basic_math", "advanced_math_bilingual", "basic_math_bilingual"),
    "ict": ("ict", "ict_bilingual"),
    "arabic": ("arabic_language",),
    "islamic": ("islamic_education",),
    "social": ("social_studies",),
    "history": ("history",),
    "geography": ("geography",),
    "arts": ("fine_arts",),
    "music": ("music",),
    "sports": ("school_sports",),
    "english": ("english_core", "english_elective", "english_bilingual"),
}


def _norm(text):
    text = (text or "").strip()
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ة", "ه"), ("ى", "ي")):
        text = text.replace(a, b)
    return text


def examiner_subjects(specialization):
    """
    (العائلة، المواد المطابقة تمامًا) من تخصص الفاحص،
    أو (None, ()) إذا لم يكن التخصص مادة دراسية (مثل أخصائي دراسات).
    """
    s = _norm(specialization)
    bilingual = "ثنائي" in s
    if "فيزياء" in s:
        return "physics", ("physics_bilingual",) if bilingual else ("physics",)
    if "كيمياء" in s:
        return "chemistry", ("chemistry_bilingual",) if bilingual else ("chemistry",)
    if "احياء" in s:
        return "biology", ("biology_bilingual",) if bilingual else ("biology",)
    if "بيئ" in s:
        return "environment", FAMILIES["environment"]
    if "رياضيات" in s:
        if "متقدم" in s:
            return "math", ("advanced_math_bilingual",) if bilingual else ("advanced_math",)
        if "اساسي" in s:
            return "math", ("basic_math_bilingual",) if bilingual else ("basic_math",)
        return "math", FAMILIES["math"]
    if "تقنيه" in s or "معلومات" in s:
        return "ict", ("ict_bilingual",) if bilingual else ("ict",)
    if "عربيه" in s:
        return "arabic", FAMILIES["arabic"]
    if "اسلاميه" in s:
        return "islamic", FAMILIES["islamic"]
    if "وطني" in s or "اجتماعيه" in s:
        return "social", FAMILIES["social"]
    if "تاريخ" in s:
        return "history", FAMILIES["history"]
    if "جغرافيا" in s:
        return "geography", FAMILIES["geography"]
    if "فنون" in s:
        return "arts", FAMILIES["arts"]
    if "موسيق" in s:
        return "music", FAMILIES["music"]
    if "رياضه" in s:
        return "sports", FAMILIES["sports"]
    if "انجليزيه" in s or "english" in s.lower():
        return "english", FAMILIES["english"]
    return None, ()


def match(specialization, subject_key):
    """exact: نفس المادة · close: نفس المادة بمسار آخر (ثنائي/مستوى) · other: مادة مختلفة · unknown: تخصص غير محدد."""
    family, exact = examiner_subjects(specialization)
    if family is None:
        return "unknown"
    if subject_key in exact:
        return "exact"
    if subject_key in FAMILIES.get(family, ()):
        return "close"
    return "other"
