"""
تصدير استمارة الفحص والتدقيق باللغة الإنجليزية
لمواد التعليم ثنائي اللغة (الفيزياء، الكيمياء، الأحياء).

يعتمد على القالب الإنجليزي الأصلي:
word_templates/bilingual_original.docx

جميع جداول هذا القالب موجودة داخل مربعات نص، وكل جدول
له نسختان في الملف (نسخة Word الحديثة ونسخة احتياطية)،
لذلك تتم تعبئة النسختين معًا.
"""

from copy import deepcopy
from pathlib import Path
import re

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from .bilingual import (
    SUBJECT_NAMES_EN,
    format_academic_year_en,
    translate_observation,
)


BILINGUAL_TEMPLATE_PATH = (
    Path(__file__).resolve().parent
    / "word_templates"
    / "bilingual_original.docx"
)

ARABIC_PATTERN = re.compile(r"[؀-ۿ]")

# أقصى عدد لصفوف تعديل الدرجات في القالب الإنجليزي
MAX_GRADE_ROWS = 7

# الخلايا التي كُتبت فيها بيانات (لملاءمة حجم الخط مع مقاس الخلية بعد التعبئة)
import threading
_FILLED = threading.local()


def start_fill_tracking():
    _FILLED.cells = []


def filled_cells():
    cells = getattr(_FILLED, "cells", None) or []
    _FILLED.cells = None
    return cells


def load_bilingual_template():
    if not BILINGUAL_TEMPLATE_PATH.is_file():
        raise FileNotFoundError(
            "لم يتم العثور على قالب الاستمارة الإنجليزية "
            "(bilingual_original.docx)."
        )

    return Document(str(BILINGUAL_TEMPLATE_PATH))


# ---------------------------------------------------------------
# أدوات مساعدة
# ---------------------------------------------------------------

def _tables_containing(document, marker):
    """جميع نسخ الجدول الذي يحتوي على النص المحدد."""
    found = []

    for table in document.part.element.xpath(".//w:tbl"):
        text = "".join(table.xpath(".//w:t/text()"))
        if marker in text:
            found.append(table)

    if not found:
        raise ValueError(
            f"لم يتم العثور على الجدول ({marker}) "
            f"في القالب الإنجليزي."
        )

    return found


def _cell(table, row_index, cell_index):
    row = table.xpath("./w:tr")[row_index]
    return row.xpath("./w:tc")[cell_index]


# ترتيب عناصر تنسيق النص حسب مواصفات Word
_RPR_ORDER = [
    "rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps",
    "strike", "dstrike", "outline", "shadow", "emboss", "imprint",
    "noProof", "snapToGrid", "vanish", "webHidden", "color", "spacing",
    "w", "kern", "position", "sz", "szCs", "highlight", "u", "effect",
    "bdr", "shd", "fitText", "vertAlign", "rtl", "cs", "em", "lang",
    "eastAsianLayout", "specVanish", "oMath",
]


def _insert_rpr_child(run_props, element):
    """إضافة عنصر تنسيق في مكانه الصحيح داخل rPr."""
    name = element.tag.split("}")[1]
    position = _RPR_ORDER.index(name)

    for child in run_props:
        child_name = child.tag.split("}")[1]
        if (
            child_name in _RPR_ORDER
            and _RPR_ORDER.index(child_name) > position
        ):
            child.addprevious(element)
            return

    run_props.append(element)


def _set_cell_text(cell, value, font_size=None, bold=None):
    """
    كتابة قيمة داخل الخلية مع المحافظة على خط القالب،
    وتوسيطها أفقيًا وعموديًا.
    """
    value = "" if value is None else str(value)

    tracked = getattr(_FILLED, "cells", None)
    if tracked is not None and value.strip():
        tracked.append(cell)

    paragraphs = cell.xpath("./w:p")
    if paragraphs:
        paragraph = paragraphs[0]
    else:
        paragraph = OxmlElement("w:p")
        cell.append(paragraph)

    # تنسيق النص: من أول نص في الخلية أو من علامة الفقرة
    run_props = None
    first_run_props = paragraph.xpath("./w:r/w:rPr")
    mark_props = paragraph.xpath("./w:pPr/w:rPr")

    if first_run_props:
        run_props = deepcopy(first_run_props[0])
    elif mark_props:
        run_props = deepcopy(mark_props[0])

    # إزالة النصوص السابقة من جميع فقرات الخلية
    # (مع الإبقاء على الأشكال ومربعات النص المثبتة داخل الخلية)
    def _has_shape(element):
        return bool(element.xpath(
            ".//w:drawing | .//w:pict | .//w:object"
            " | .//*[local-name()='AlternateContent']"
        ))

    for p in paragraphs or [paragraph]:
        for run in p.xpath("./w:r"):
            if not _has_shape(run):
                p.remove(run)

    # الإبقاء على فقرة واحدة فقط حتى لا يتغير ارتفاع الخلية
    for extra in paragraphs[1:]:
        if not _has_shape(extra):
            cell.remove(extra)

    if run_props is None:
        run_props = OxmlElement("w:rPr")

    # اتجاه النص حسب لغته (عربي أو إنجليزي)
    for rtl in run_props.findall(qn("w:rtl")):
        run_props.remove(rtl)

    if ARABIC_PATTERN.search(value):
        _insert_rpr_child(run_props, OxmlElement("w:rtl"))

    if font_size is not None:
        for tag in ("w:sz", "w:szCs"):
            for node in run_props.findall(qn(tag)):
                run_props.remove(node)
            size = OxmlElement(tag)
            size.set(qn("w:val"), str(font_size * 2))
            _insert_rpr_child(run_props, size)

    if bold is False:
        for tag in ("w:b", "w:bCs"):
            for node in run_props.findall(qn(tag)):
                run_props.remove(node)

    run = OxmlElement("w:r")
    run.append(run_props)

    lines = value.split("\n")
    for index, line in enumerate(lines):
        if index:
            run.append(OxmlElement("w:br"))
        text = OxmlElement("w:t")
        text.set(qn("xml:space"), "preserve")
        text.text = line
        run.append(text)

    paragraph.append(run)

    # التوسيط الأفقي
    pPr = paragraph.find(qn("w:pPr"))
    if pPr is None:
        pPr = OxmlElement("w:pPr")
        paragraph.insert(0, pPr)

    jc = pPr.find(qn("w:jc"))
    if jc is None:
        jc = OxmlElement("w:jc")
        # ترتيب العناصر: jc يأتي قبل rPr داخل pPr
        mark = pPr.find(qn("w:rPr"))
        if mark is not None:
            mark.addprevious(jc)
        else:
            pPr.append(jc)
    jc.set(qn("w:val"), "center")

    # التوسيط العمودي
    tcPr = cell.find(qn("w:tcPr"))
    if tcPr is None:
        tcPr = OxmlElement("w:tcPr")
        cell.insert(0, tcPr)

    vAlign = tcPr.find(qn("w:vAlign"))
    if vAlign is None:
        vAlign = OxmlElement("w:vAlign")
        tcPr.append(vAlign)
    vAlign.set(qn("w:val"), "center")


def _format_grade(value):
    if value is None:
        return ""
    return format(value, "f").rstrip("0").rstrip(".")


def _format_notes(notes):
    """ترجمة الملاحظات الجاهزة وفصلها بعلامة +"""
    if not notes:
        return ""

    items = [
        translate_observation(line)
        for line in notes.splitlines()
        if line.strip()
    ]

    return " + ".join(items)


# ---------------------------------------------------------------
# تعبئة أقسام الاستمارة
# ---------------------------------------------------------------

def fill_bilingual_teacher_data(document, audit):
    """
    Teacher Information
    الجدول معكوس الاتجاه، لذلك خلية القيمة رقم 0 أو 2.
    """
    visit_date = (
        audit.visit_date.strftime("%d/%m/%Y")
        if audit.visit_date else ""
    )

    values = {
        (1, 0): audit.teacher_name,          # Name
        (2, 0): audit.appointment_year,      # Appointed
        (2, 2): audit.teacher_file_number,   # File No.
        (3, 0): audit.school.name,           # School
        # (3, 2) Region: لا يوجد حقل مقابل في الاستمارة الإلكترونية
        (4, 0): visit_date,                  # Date
        (4, 2): audit.governorate,           # Governorate
    }

    for table in _tables_containing(document, "Teacher Information"):
        for (row, col), value in values.items():
            # تصغير الخط قليلًا للقيم الطويلة حتى لا يتغير ارتفاع الصف
            size = 11 if len(str(value or "")) > 22 else None
            _set_cell_text(
                _cell(table, row, col), value, font_size=size
            )

    return document


def fill_bilingual_subject_data(document, audit):
    """Subject / School year / Semester"""

    subject = SUBJECT_NAMES_EN.get(audit.subject, "")
    academic_year = format_academic_year_en(audit.academic_year)
    semester = "two" if audit.semester == "second" else "one"

    for table in _tables_containing(document, "School year"):
        _set_cell_text(_cell(table, 0, 0), subject)
        _set_cell_text(_cell(table, 1, 0), academic_year)
        _set_cell_text(_cell(table, 2, 0), semester)

    return document


def fill_bilingual_grade_adjustments(document, audit):
    """جدول تعديل درجات الطلبة (7 صفوف كحد أقصى)."""
    from .models import GradeAdjustmentTool

    tool_names = dict(
        GradeAdjustmentTool.objects.values_list(
            "name_ar", "name_en"
        )
    )

    adjustments = list(
        audit.grade_adjustments.all().order_by("id")
    )[:MAX_GRADE_ROWS]

    rows = []
    for adjustment in adjustments:
        if adjustment.adjustment_reason == "other":
            reason = adjustment.custom_adjustment_reason
        else:
            reason = adjustment.adjustment_reason

        rows.append([
            adjustment.seat_number,
            adjustment.student_name,
            _format_grade(adjustment.grade_before),
            _format_grade(adjustment.grade_after),
            reason,
            tool_names.get(
                adjustment.assessment_tool,
                adjustment.assessment_tool,
            ),
        ])

    first_data_row = 2

    for table in _tables_containing(document, "Seat No."):
        for index, values in enumerate(rows):
            for col, value in enumerate(values):
                _set_cell_text(
                    _cell(table, first_data_row + index, col),
                    value,
                    font_size=10,
                )

    return document


def fill_bilingual_technical_notes(document, audit):
    """Comments on Teacher's Application of Assessment"""

    notes = [
        audit.homework_notes,
        audit.inquiry_practical_notes,
        audit.short_tests_notes,
    ]

    for table in _tables_containing(document, "Comments on Teacher"):
        for row_index, note in enumerate(notes, start=1):
            _set_cell_text(
                _cell(table, row_index, 0),
                _format_notes(note),
                font_size=10,
                bold=False,
            )

    return document


def fill_bilingual_signatures(document, audit):
    """
    برامج الإنماء المهني واسم الفاحص (Moderator)
    واسم رئيس الفريق (Team Head).
    """
    from members.models import TeamMember, MemberAccess

    access = MemberAccess.objects.filter(
        user=audit.examiner
    ).select_related("member").first()

    examiner_name = (
        access.member.name
        if access
        else audit.examiner.get_full_name()
        or audit.examiner.username
    )

    leader = TeamMember.objects.filter(
        team=audit.team,
        role="leader"
    ).order_by("list_order", "id").first()

    leader_name = leader.name if leader else ""

    programs = [
        audit.professional_program_1,
        audit.professional_program_2,
    ]

    for table in _tables_containing(document, "Moderator"):
        for row_index, name, program in (
            (1, examiner_name, programs[0]),
            (2, leader_name, programs[1]),
        ):
            # خلية الاسم بجانب Moderator / Team Head
            _set_cell_text(_cell(table, row_index, 2), name)

            # خلية برنامج الإنماء المهني المقترح
            _set_cell_text(
                _cell(table, row_index, 4),
                program,
                font_size=10,
            )

    return document


def lock_bilingual_table_layout(document):
    """
    تثبيت شكل الاستمارة كما في القالب الأصلي:
    عرض الأعمدة وارتفاع الصفوف لا يتغيران مهما كان طول النص.
    (نفس آلية الاستمارة العربية)
    """
    for table in document.part.element.xpath(".//w:tbl"):

        # منع التعديل التلقائي لعرض الأعمدة
        tblPr = table.find(qn("w:tblPr"))
        if tblPr is not None:
            layout = tblPr.find(qn("w:tblLayout"))
            if layout is None:
                layout = OxmlElement("w:tblLayout")
                # tblLayout يأتي قبل tblCellMar و tblLook
                anchor = None
                for tag in ("w:tblCellMar", "w:tblLook",
                            "w:tblCaption", "w:tblDescription"):
                    anchor = tblPr.find(qn(tag))
                    if anchor is not None:
                        break
                if anchor is not None:
                    anchor.addprevious(layout)
                else:
                    tblPr.append(layout)
            layout.set(qn("w:type"), "fixed")

        for row in table.xpath("./w:tr"):
            trPr = row.find(qn("w:trPr"))
            if trPr is None:
                continue

            # تثبيت ارتفاع الصف الموجود في القالب
            height = trPr.find(qn("w:trHeight"))
            if height is not None:
                height.set(qn("w:hRule"), "exact")

            # منع انقسام الصف بين صفحتين
            if trPr.find(qn("w:cantSplit")) is None:
                trPr.insert(0, OxmlElement("w:cantSplit"))

    return document


def build_bilingual_word_document(audit):
    """
    إنشاء الاستمارة الإنجليزية المعبأة لمواد ثنائي اللغة.
    """
    document = load_bilingual_template()

    document = fill_bilingual_teacher_data(document, audit)
    document = fill_bilingual_subject_data(document, audit)
    document = fill_bilingual_grade_adjustments(document, audit)
    document = fill_bilingual_technical_notes(document, audit)
    document = fill_bilingual_signatures(document, audit)

    # لا تُغيّر خصائص الجداول: جميعها داخل مربعات نص ثابتة الحجم،
    # وتغييرها يزيح الجداول عن أماكنها في Word.
    # (الاستثناء: عمود رقم الجلوس يُوسَّع مع تعديل مربعي النص بالمقدار نفسه)

    # تنسيق الجداول: رقم الجلوس، تخصص المعلم، جدول الإنماء، التذييل
    from .word_layout import fix_form_layout
    document = fix_form_layout(document)

    return document
