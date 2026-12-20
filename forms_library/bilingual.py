"""
نصوص الاستمارة الإنجليزية لمواد التعليم ثنائي اللغة.

المواد العربية لا تستخدم هذا الملف، وتبقى كما هي.
"""

import re


# المواد التي تظهر استمارتها باللغة الإنجليزية
BILINGUAL_SUBJECTS = (
    "physics_bilingual",
    "chemistry_bilingual",
    "biology_bilingual",
    "advanced_math_bilingual",
    "basic_math_bilingual",
    "ict_bilingual",
    # استمارات اللغة الإنجليزية (العلوم الإنسانية)
    "english_bilingual",
    "english_core",
    "english_elective",
)


# أسماء المواد بالإنجليزية (تظهر في الاستمارة وملف Word)
SUBJECT_NAMES_EN = {
    "physics": "Physics",
    "chemistry": "Chemistry",
    "biology": "Biology",
    "environmental_science": "Environmental Science",
    "physics_bilingual": "Physics",
    "chemistry_bilingual": "Chemistry",
    "biology_bilingual": "Biology",
    "advanced_math": "Advanced Mathematics",
    "basic_math": "Basic Mathematics",
    "ict": "Information Technology",
    "advanced_math_bilingual": "Advanced Mathematics",
    "basic_math_bilingual": "Basic Mathematics",
    "ict_bilingual": "Information and Communication Technology",
    "arabic_language": "Arabic Language",
    "islamic_education": "Islamic Education",
    "social_studies": "Social Studies",
    "history": "History",
    "geography": "Geography and Modern Techniques",
    "fine_arts": "Fine Arts",
    "music": "Music Skills",
    "school_sports": "School Sports",
    "english_bilingual": "English 'Bilingual'",
    "english_core": "English 'Core'/Monolingual",
    "english_elective": "English 'Elective'",
}


# أسماء المواد في قائمة الاختيار داخل الاستمارة الإنجليزية
SUBJECT_CHOICES_EN = {
    "physics": "Physics (Arabic)",
    "chemistry": "Chemistry (Arabic)",
    "biology": "Biology (Arabic)",
    "environmental_science": "Environmental Science (Arabic)",
    "physics_bilingual": "Physics – Bilingual",
    "chemistry_bilingual": "Chemistry – Bilingual",
    "biology_bilingual": "Biology – Bilingual",
    "advanced_math": "Advanced Mathematics (Arabic)",
    "basic_math": "Basic Mathematics (Arabic)",
    "ict": "Information Technology (Arabic)",
    "advanced_math_bilingual": "Advanced Mathematics – Bilingual",
    "basic_math_bilingual": "Basic Mathematics – Bilingual",
    "ict_bilingual": "ICT – Bilingual",
    "arabic_language": "Arabic Language (Arabic)",
    "islamic_education": "Islamic Education (Arabic)",
    "social_studies": "Social Studies (Arabic)",
    "history": "History (Arabic)",
    "geography": "Geography (Arabic)",
    "fine_arts": "Fine Arts (Arabic)",
    "music": "Music Skills (Arabic)",
    "school_sports": "School Sports (Arabic)",
    "english_bilingual": "English – Bilingual",
    "english_core": "English – Core",
    "english_elective": "English – Elective",
}


# أسباب تعديل الدرجات كما في الاستمارات الإنجليزية للعام الدراسي 2026/2027م
ADJUSTMENT_REASONS_EN = {
    1: "Errors in transferring marks from assessment tools to the "
       "teacher’s assessment mark sheet.",
    2: "Errors in recording marks on the educational portal.",
    3: "Errors in marking students' work.",
    4: "Errors in calculating marks for whether individual assessment "
       "tools or the assessment mark sheet.",
    5: "Errors in rounding up the total mark of the assessment sheet.",
    6: "Absence of evidence supporting students' work.",
}


# الملاحظات الفنية الجاهزة: النص العربي ← النص الإنجليزي
# أي ملاحظة جديدة تضاف من لوحة الإدارة ولا توجد هنا
# ستظهر بنصها العربي إلى أن تضاف ترجمتها في هذا القاموس.
_SPEC = "Does not comply with the technical specifications of the document"

TECHNICAL_OBSERVATIONS_EN = {
    "تم تقييم الأداة كواجب منزلي":
        "The tool was assessed as homework",
    "نموذج الإجابة غير متطابق مع إجابات الطالب":
        "The answer key does not match the student's answers",
    "غير مطابق للمواصفات الفنية من حيث الوثيقة":
        _SPEC,
    "غير مطابق للمواصفات الفنية في الوثيقة من حيث المخرجات":
        f"{_SPEC} in terms of learning outcomes",
    "غير مطابق للمواصفات الفنية في الوثيقة من حيث توزيع الدرجات":
        f"{_SPEC} in terms of mark distribution",
    "غير مطابق للمواصفات الفنية في الوثيقة من حيث نوع المفردات":
        f"{_SPEC} in terms of item types",
    "غير مطابق للمواصفات الفنية في الوثيقة من حيث عدد المفردات":
        f"{_SPEC} in terms of number of items",
    "غير مطابق للمواصفات الفنية في الوثيقة من حيث المستويات المعرفية":
        f"{_SPEC} in terms of cognitive levels",
    "غير مطابق للمواصفات الفنية في الوثيقة من حيث الدقة في المادة العلمية":
        f"{_SPEC} in terms of scientific accuracy",
    "غير مطابق للمواصفات الفنية في الوثيقة من حيث ترتيب الفروع":
        f"{_SPEC} in terms of the order of question parts",
    "غير مطابق للمواصفات الفنية في الوثيقة من حيث الفروق الفردية":
        f"{_SPEC} in terms of individual differences",
    "الأداة غير كافية":
        "The assessment tool is insufficient",
    "عدم تقديم التغذية الراجعة":
        "No feedback was provided",
    "لا تعطى أنصاف في الدرجات":
        "Half marks are not awarded",
    "عدم التنوع في الأنشطة":
        "Lack of variety in activities",
    "عدم استخدام استمارة التقييم حسب معايير الوثيقة":
        "The assessment form was not used according to the "
        "document's criteria",
    "الخريطة غير واضحة":
        "The map is unclear",
    "من اختبارات سابقة":
        "Taken from previous tests",
    "لا يوجد نموذج إجابة":
        "There is no answer key",
    "نموذج الإجابة غير مطابق للمواصفات الفنية":
        "The answer key does not comply with the technical "
        "specifications",
    "غير مطابق للمواصفات الفنية من حيث مستويات التذكر":
        f"{_SPEC} in terms of recall levels",
    "عدم احتواء ملف المعلم على ورقة الإجابة":
        "The teacher's file does not contain the answer sheet",
    "غير مطابق للمواصفات الفنية في الوثيقة من حيث مستوى الأسئلة":
        f"{_SPEC} in terms of question level",
    "غير مطابق للمواصفات الفنية في الوثيقة من حيث معايير عامة":
        f"{_SPEC} in terms of general criteria",
    "غير مطابق للمواصفات الفنية في الوثيقة من حيث صياغة الأسئلة":
        f"{_SPEC} in terms of question wording",
    "التغذية الراجعة غير متوافقة مع الدرجة المعطاة":
        "The feedback is inconsistent with the mark awarded",
    "الكتابة ليست من مستوى الطالب":
        "The writing is not at the student's level",
    "يوجد خطأ في نموذج الإجابة":
        "There is an error in the answer key",
}


def is_bilingual_subject(subject):
    return subject in BILINGUAL_SUBJECTS


def translate_observation(text):
    """ترجمة ملاحظة فنية جاهزة، أو إرجاعها كما هي."""
    clean = (text or "").strip()
    return TECHNICAL_OBSERVATIONS_EN.get(clean, clean)


def translate_notes(notes):
    """ترجمة كل سطر من الملاحظات المحفوظة إن كان له ترجمة."""
    if not notes:
        return ""

    return "\n".join(
        translate_observation(line)
        for line in notes.splitlines()
        if line.strip()
    )


def format_academic_year_en(academic_year):
    """2026/2027م ← 2026/2027"""
    text = (academic_year or "").replace("م", "").replace("\\", "/").strip()
    return re.sub(r"\s*/\s*", "/", text)


# رسائل الصفحة بالإنجليزية
_MESSAGES_EN = {
    "يرجى اختيار مدرسة صحيحة تابعة للفريق.":
        "Please select a valid school for your team.",
    "تاريخ الزيارة غير صحيح.":
        "The visit date is not valid.",
    "بيانات صفوف تعديل الدرجات غير مكتملة.":
        "The grade amendment rows are incomplete.",
    "الحد الأقصى المسموح به هو ٧ حالات تعديل درجات لكل استمارة.":
        "A maximum of 7 grade amendments is allowed per form.",
    "سبب التعديل اليدوي طويل جدًا.":
        "The written reason for amendment is too long.",
    "يرجى استكمال جميع البيانات الإلزامية قبل حفظ الاستمارة.":
        "Please complete all required fields before saving the form.",
    "رمز المدرسة غير متوفر.":
        "The school code is not available.",
    "اسم الفاحص غير متوفر.":
        "The moderator's name is not available.",
    "تم حفظ الاستمارة وجميع حالات تعديل الدرجات والملاحظات الفنية بنجاح.":
        "The form, grade amendments and comments were saved "
        "successfully.",
}

_ROW_MESSAGES_EN = [
    (r"يرجى استكمال بيانات حالة التعديل في الصف (\d+)\.",
     "Please complete the grade amendment in row {}."),
    (r"الدرجات في الصف (\d+) غير صحيحة\.",
     "The marks in row {} are not valid."),
    (r"يرجى كتابة سبب التعديل في الصف (\d+)\.",
     "Please write the reason for amendment in row {}."),
]


def translate_message(text):
    """ترجمة رسائل النجاح والخطأ للاستمارة الإنجليزية."""
    if not text:
        return text

    if text in _MESSAGES_EN:
        return _MESSAGES_EN[text]

    for pattern, english in _ROW_MESSAGES_EN:
        match = re.fullmatch(pattern, text)
        if match:
            return english.format(match.group(1))

    return text
