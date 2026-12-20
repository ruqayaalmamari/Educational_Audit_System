"""
إعدادات استمارات المواد: قالب Word لكل مادة،
ولغة الاستمارة، وأدوات التقويم الخاصة بها.

الملاحظات الفنية لكل أداة تحفظ حسب ترتيبها في الاستمارة:
    الأداة 1 ← homework_notes
    الأداة 2 ← inquiry_practical_notes
    الأداة 3 ← short_tests_notes
    الأداة 4 ← tool_4_notes
(أسماء الحقول قديمة من استمارة الفيزياء، وتستخدم الآن كخانات مرتبة)
"""


# حقول حفظ الملاحظات حسب ترتيب الأداة
NOTE_FIELDS = (
    "homework_notes",
    "inquiry_practical_notes",
    "short_tests_notes",
    "tool_4_notes",
)

# معرّفات خانات الملاحظات في الصفحة (تستخدمها JavaScript)
NOTE_PREFIXES = (
    "homework",
    "inquiry",
    "short_tests",
    "tool_4",
)

# الأدوات من الخامسة فما بعد (مثل استمارات اللغة الإنجليزية)
# تحفظ في الحقل extra_tool_notes بهذا الشكل: {"5": "...", "6": "..."}
EXTRA_NOTES_FIELD = "extra_tool_notes"


# أدوات التقويم: (الاسم بالعربية، الاسم بالإنجليزية، الدرجة)
SCIENCE_TOOLS = (
    ("الواجبات المنزلية", "Homework", 10),
    (
        "اختبار الاستقصاء العلمي والمهارات العملية",
        "Scientific Inquiry and Practical Skills Test",
        10,
    ),
    ("الاختبارات القصيرة", "Short Tests", 10),
)

MATH_TOOLS = (
    ("الأعمال الشفوية", "Oral Works", 5),
    ("السؤال القصير", "Short Question", 5),
    ("الاختبارات القصيرة", "Short Tests", 20),
)

ICT_TOOLS_AR = (
    ("النشاط العملي", "Practical Activity", 20),
    ("الاختبار العملي", "Practical Test", 10),
    ("المشروع", "Project", 20),
    ("الاختبار القصير", "Short Test", 10),
)

ICT_TOOLS_EN = (
    ("العرض التقديمي", "Presentation", 10),
    ("النشاط العملي", "Practical Activity", 20),
    ("الاختبار العملي", "Practical Test", 10),
    ("الاختبارات القصيرة", "Short Tests", 20),
)


# ---------------- العلوم الإنسانية ----------------

FINE_ARTS_TOOLS = (
    ("الملاحظة", "Observation", 10),
    ("الأنشطة العملية", "Practical Activities", 45),
    ("الاختبار القصير", "Short Test", 15),
)

SOCIAL_TOOLS = (
    ("السؤال القصير", "Short Question", 5),
    ("التقرير", "Report", 5),
    ("الاختبارات القصيرة", "Short Tests", 20),
)

MUSIC_TOOLS = (
    ("الأنشطة العملية", "Practical Activities", 60),
    ("الاختبار القصير", "Short Test", 10),
)

ARABIC_LANGUAGE_TOOLS = (
    ("العرض الشفوي", "Oral Presentation", 5),
    ("التعبير الكتابي", "Written Expression", 5),
    ("الاختبارات القصيرة", "Short Tests", 20),
)

SPORTS_TOOLS = (
    ("الملاحظة", "Observation", 10),
    ("الاختبار العملي", "Practical Test", 50),
    ("الاختبار القصير", "Short Test", 10),
)

ISLAMIC_TOOLS = (
    ("الملاحظة", "Observation", 6),
    ("السؤال القصير", "Short Question", 4),
    ("الاختبارات القصيرة", "Short Tests", 20),
)

# استمارات اللغة الإنجليزية: المهارة / الأداة كما في القالب (بدون درجات)
ENGLISH_BILINGUAL_TOOLS = (
    # في القالب: بعض الأدوات تشترك في خانة ملاحظات واحدة
    ("SPK – PRES", "SPK – PRES", None),
    ("WRT – INFM/sm.1 · NRTV/sm.2", "WRT – INFM/sm.1 · NRTV/sm.2", None),
    ("WRT – INTR/sm.1 · PESV/sm.2", "WRT – INTR/sm.1 · PESV/sm.2", None),
    ("RDG – Class-based", "RDG – Class-based", None),
    (
        "LITR – Short Stories/sm.1 · Poetry/sm.2",
        "LITR – Short Stories/sm.1 · Poetry/sm.2",
        None,
    ),
    ("LITR – Drama/sm.1 · Novels/sm.2", "LITR – Drama/sm.1 · Novels/sm.2", None),
)

ENGLISH_CORE_TOOLS = (
    ("SPK – PRES", "SPK – PRES", None),
    ("SPK – INTR", "SPK – INTR", None),
    ("RDG – Class-based", "RDG – Class-based", None),
    ("WRT – NRT/sm.1, INFM/sm.2", "WRT – NRT/sm.1, INFM/sm.2", None),
    ("WRT – EVLT/sm.1, INTR/sm.2", "WRT – EVLT/sm.1, INTR/sm.2", None),
)

ENGLISH_ELECTIVE_TOOLS = (
    ("SPK – INTR", "SPK – INTR", None),
    ("RDG – Class-based", "RDG – Class-based", None),
    ("WRT – INFM/Sem.1&2", "WRT – INFM/Sem.1&2", None),
    ("WRT – EVLT/Sem.1", "WRT – EVLT/Sem.1", None),
    ("WRT – INTR/Sem.2", "WRT – INTR/Sem.2", None),
)


# مواد مجلد العلوم الإنسانية
HUMANITIES_SUBJECTS = (
    "arabic_language",
    "islamic_education",
    "social_studies",
    "history",
    "geography",
    "fine_arts",
    "music",
    "school_sports",
    "english_bilingual",
    "english_core",
    "english_elective",
)


# المواد الجديدة التي لها قوالب Word خاصة بها
# (الفيزياء والكيمياء والأحياء وعلوم البيئة تبقى على آليتها السابقة)
SUBJECT_FORMS = {
    "advanced_math": {
        "template": "advanced_math_ar.docx",
        "language": "ar",
        "tools": MATH_TOOLS,
    },
    "basic_math": {
        "template": "basic_math_ar.docx",
        "language": "ar",
        "tools": MATH_TOOLS,
    },
    "ict": {
        "template": "ict_ar.docx",
        "language": "ar",
        "tools": ICT_TOOLS_AR,
    },
    "advanced_math_bilingual": {
        "template": "advanced_math_en.docx",
        "language": "en",
        "tools": MATH_TOOLS,
    },
    "basic_math_bilingual": {
        "template": "basic_math_en.docx",
        "language": "en",
        "tools": MATH_TOOLS,
    },
    "ict_bilingual": {
        "template": "ict_en.docx",
        "language": "en",
        "tools": ICT_TOOLS_EN,
    },

    # العلوم الإنسانية
    "arabic_language": {
        "template": "arabic_language_ar.docx",
        "language": "ar",
        "tools": ARABIC_LANGUAGE_TOOLS,
    },
    "islamic_education": {
        "template": "islamic_education_ar.docx",
        "language": "ar",
        "tools": ISLAMIC_TOOLS,
    },
    "social_studies": {
        "template": "social_studies_ar.docx",
        "language": "ar",
        "tools": SOCIAL_TOOLS,
    },
    "history": {
        "template": "history_ar.docx",
        "language": "ar",
        "tools": SOCIAL_TOOLS,
    },
    "geography": {
        "template": "geography_ar.docx",
        "language": "ar",
        "tools": SOCIAL_TOOLS,
    },
    "fine_arts": {
        "template": "fine_arts_ar.docx",
        "language": "ar",
        "tools": FINE_ARTS_TOOLS,
    },
    "music": {
        "template": "music_ar.docx",
        "language": "ar",
        "tools": MUSIC_TOOLS,
    },
    "school_sports": {
        "template": "school_sports_ar.docx",
        "language": "ar",
        "tools": SPORTS_TOOLS,
    },
    "english_bilingual": {
        "template": "english_bilingual_en.docx",
        "language": "en",
        "tools": ENGLISH_BILINGUAL_TOOLS,
    },
    "english_core": {
        "template": "english_core_en.docx",
        "language": "en",
        "tools": ENGLISH_CORE_TOOLS,
    },
    "english_elective": {
        "template": "english_elective_en.docx",
        "language": "en",
        "tools": ENGLISH_ELECTIVE_TOOLS,
    },
}


# مواد العلوم التي تُصدَّر استماراتها المعبأة بقوالبها المحدثة الخاصة،
# مع بقاء نموذج الإدخال وقائمة أدوات تعديل الدرجات على آليتها السابقة
EXPORT_ONLY_FORMS = {
    "physics": {"template": "physics_ar.docx", "language": "ar", "tools": SCIENCE_TOOLS},
    "chemistry": {"template": "chemistry_ar.docx", "language": "ar", "tools": SCIENCE_TOOLS},
    "biology": {"template": "biology_ar.docx", "language": "ar", "tools": SCIENCE_TOOLS},
    "environmental_science": {
        "template": "environmental_science_ar.docx",
        "language": "ar",
        "tools": SCIENCE_TOOLS,
    },
    "physics_bilingual": {"template": "physics_en.docx", "language": "en", "tools": SCIENCE_TOOLS},
    "chemistry_bilingual": {"template": "chemistry_en.docx", "language": "en", "tools": SCIENCE_TOOLS},
    "biology_bilingual": {"template": "biology_en.docx", "language": "en", "tools": SCIENCE_TOOLS},
}


def export_config(subject):
    """قالب التصدير للمادة: المواد ذات القوالب الخاصة ثم مواد العلوم."""
    return SUBJECT_FORMS.get(subject) or EXPORT_ONLY_FORMS.get(subject)


def has_export_template(subject):
    return export_config(subject) is not None


def has_own_template(subject):
    """هل للمادة قالب Word خاص من القوالب الجديدة؟"""
    return subject in SUBJECT_FORMS


def get_subject_tools(subject):
    """أدوات التقويم الخاصة بالمادة بالترتيب."""
    if subject in SUBJECT_FORMS:
        return SUBJECT_FORMS[subject]["tools"]
    return SCIENCE_TOOLS


def _arabic_digits(number):
    return str(number).translate(
        str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
    )


def tool_title(tool, english=False):
    """عنوان الأداة مع درجتها، مثل: الأعمال الشفوية (٥ درجات)"""
    name_ar, name_en, marks = tool

    if marks is None:
        return name_en if english else name_ar

    if english:
        return f"{name_en} ({marks} marks)"

    unit = "درجات" if 3 <= marks <= 10 else "درجة"
    return f"{name_ar} ({_arabic_digits(marks)} {unit})"


def note_field_name(index):
    """اسم خانة الملاحظات في النموذج للأداة رقم index (يبدأ من 0)."""
    if index < len(NOTE_FIELDS):
        return NOTE_FIELDS[index]
    return f"tool_{index + 1}_notes"


def note_prefix(index):
    if index < len(NOTE_PREFIXES):
        return NOTE_PREFIXES[index]
    return f"tool_{index + 1}"


def get_note(audit, index):
    """الملاحظات المحفوظة للأداة رقم index."""
    if audit is None:
        return ""

    if index < len(NOTE_FIELDS):
        return getattr(audit, NOTE_FIELDS[index], "") or ""

    extra = getattr(audit, EXTRA_NOTES_FIELD, None) or {}
    return extra.get(str(index + 1), "") or ""


def save_notes_from_post(audit, post):
    """قراءة ملاحظات جميع أدوات المادة من النموذج وحفظها في الاستمارة."""
    extra = {}

    for index, _tool in enumerate(get_subject_tools(audit.subject)):
        value = post.get(note_field_name(index), "").strip()

        if index < len(NOTE_FIELDS):
            setattr(audit, NOTE_FIELDS[index], value)
        elif value:
            extra[str(index + 1)] = value

    setattr(audit, EXTRA_NOTES_FIELD, extra)


def build_technical_tools(subject, selected_draft, english=False):
    """خانات الملاحظات الفنية في الصفحة حسب أدوات المادة."""
    tools = []

    for index, tool in enumerate(get_subject_tools(subject)):
        tools.append({
            "title": tool_title(tool, english),
            "prefix": note_prefix(index),
            "field": note_field_name(index),
            "saved_notes": get_note(selected_draft, index),
        })

    return tools


def get_grade_tool_options(subject):
    """
    قائمة أدوات التقويم في جدول تعديل الدرجات.
    المواد الجديدة: أدوات المادة نفسها.
    المواد السابقة: القائمة الموحدة من قاعدة البيانات.
    """
    if subject in SUBJECT_FORMS:
        return [
            {"name_ar": name_ar, "name_en": name_en}
            for name_ar, name_en, _marks in SUBJECT_FORMS[subject]["tools"]
        ]

    from .models import GradeAdjustmentTool

    return GradeAdjustmentTool.objects.filter(
        is_active=True
    ).order_by("display_order", "id")


def get_audit_notes(audit):
    """الملاحظات المحفوظة لكل أداة بالترتيب."""
    count = len(get_subject_tools(audit.subject))
    return [get_note(audit, index) for index in range(count)]
