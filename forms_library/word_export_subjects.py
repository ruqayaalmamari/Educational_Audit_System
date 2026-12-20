"""
تصدير استمارات المواد التي لها قوالب Word خاصة
(الرياضيات المتقدمة، الرياضيات الأساسية، تقنية المعلومات
بنسختيها العربية وثنائية اللغة).

نفس آلية الاستمارات السابقة: يفتح القالب الأصلي للمادة
ويكتب البيانات داخل الخانات الموجودة دون تغيير شكل الاستمارة.

الخانات تُحدد من عناوينها (الاسم، رقم الملف، Name, File No. ...)
وليس من أرقام الجداول، لأن ترتيب الجداول يختلف من قالب لآخر.
كل جدول داخل مربع نص له نسختان في الملف، وتعبأ النسختان معًا.
"""

from pathlib import Path
import re

from docx import Document
from docx.oxml.ns import qn

from .bilingual import format_academic_year_en, translate_observation
from .subject_forms import export_config, get_audit_notes
from .word_export_bilingual import (
    MAX_GRADE_ROWS,
    _format_grade,
    _set_cell_text,
)


TEMPLATES_DIR = Path(__file__).resolve().parent / "word_templates"


def _normalize(text):
    """إزالة التطويل والمسافات والتشكيل لمقارنة العناوين."""
    text = re.sub(r"[ـً-ْ\s]", "", text or "")
    return text.strip(":").lower()


def _cell_text(cell):
    return "".join(cell.xpath(".//w:t/text()"))


def _rows(table):
    return table.xpath("./w:tr")


def _cells(row):
    return row.xpath("./w:tc")


# عناوين الخانات ← نوع البيانات
ARABIC_LABELS = {
    "الاسم": "name",
    "رقمالملف": "file_number",
    "عامالتعيين": "appointment_year",
    "سنةالتعيين": "appointment_year",
    "المديرية": "governorate",
    "المحافظة": "governorate",
    "المدرسة": "school",
    "التخصص": "specialization",
    "تخصصالمعلم": "specialization",
    "تاريخالزيارة": "date",
    "العامالدراسي": "academic_year",
    "الفصلالدراسي": "semester",
    "اسمالفاحص": "examiner",
    "اسمرئيسالفريق": "leader",
}

ENGLISH_LABELS = {
    "name": "name",
    "fileno.": "file_number",
    "appointed": "appointment_year",
    "school": "school",
    "region": "governorate",
    "governorate": "governorate",
    "major": "specialization",
    "date": "date",
    "schoolyear": "academic_year",
    "year": "academic_year",
    "semester": "semester",
    "moderator": "examiner",
    "teamhead": "leader",
}


def _team_names(audit):
    from members.models import MemberAccess, TeamMember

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

    return examiner_name, (leader.name if leader else "")


def _audit_values(audit, english):
    examiner_name, leader_name = _team_names(audit)

    if audit.visit_date:
        date_format = "%d/%m/%Y" if english else "%Y/%m/%d"
        visit_date = audit.visit_date.strftime(date_format)
    else:
        visit_date = ""

    if english:
        academic_year = format_academic_year_en(audit.academic_year)
        semester = "two" if audit.semester == "second" else "one"
    else:
        from dashboard.years import ar_year

        academic_year = ar_year((audit.academic_year or "").strip())
        semester = "الثاني" if audit.semester == "second" else "الأول"

    return {
        "name": audit.teacher_name,
        "file_number": audit.teacher_file_number,
        "appointment_year": audit.appointment_year,
        "governorate": audit.governorate,
        "school": audit.school.name,
        # الاستمارة الإنجليزية: خانة Major ضيقة، فتُحذف «معلم مادة» المكررة مع عنوانها
        "specialization": (
            re.sub(r"^\s*معلم[ةه]?\s+(?:ال)?(?:مادة\s+)?", "", audit.teacher_specialization or "").strip()
            or audit.teacher_specialization
        ) if english else audit.teacher_specialization,
        "date": visit_date,
        "academic_year": academic_year,
        "semester": semester,
        "examiner": examiner_name,
        "leader": leader_name,
    }


def _is_bidi(table):
    return bool(table.xpath("./w:tblPr/w:bidiVisual"))


def fill_labelled_cells(document, audit, english):
    """
    تعبئة الخانات التي بجانب عناوينها:
    بيانات المعلم، العام والفصل الدراسي، اسم الفاحص ورئيس الفريق.
    خانة القيمة هي التي تلي العنوان في اتجاه القراءة:
    يسار العنوان في القالب العربي، ويمينه في الإنجليزي.
    وإذا كانت العناوين في صف واحد (جدول أفقي) فالقيم في الصف الذي تحته.
    """
    labels = ENGLISH_LABELS if english else ARABIC_LABELS
    values = _audit_values(audit, english)

    for table in document.part.element.xpath(".//w:tbl"):
        # ترتيب الخلايا في الملف معكوس في الجداول ذات الاتجاه من اليمين
        step = 1 if _is_bidi(table) != english else -1
        table_rows = _rows(table)

        for row_index, row in enumerate(table_rows):
            cells = _cells(row)

            row_keys = [
                labels.get(_normalize(_cell_text(cell)))
                for cell in cells
            ]

            # جدول أفقي: صف عناوين وتحته صف القيم
            if (
                sum(key is not None for key in row_keys) >= 3
                and row_index + 1 < len(table_rows)
            ):
                below = _cells(table_rows[row_index + 1])
                if len(below) == len(cells):
                    for key, cell in zip(row_keys, below):
                        if key is None:
                            continue
                        value = values.get(key) or ""
                        # خانات الجدول الأفقي ضيقة (مثل التاريخ)
                        size = 8 if len(str(value)) > 8 else None
                        _set_cell_text(cell, value, font_size=size)
                continue

            for index, cell in enumerate(cells):
                key = labels.get(_normalize(_cell_text(cell)))
                if key is None:
                    continue

                target = index + step
                if not 0 <= target < len(cells):
                    continue

                # لا نكتب فوق عنوان آخر
                if _normalize(_cell_text(cells[target])) in labels:
                    continue

                value = values.get(key) or ""
                size = 11 if len(str(value)) > 22 else None
                _set_cell_text(cells[target], value, font_size=size)

    return document


def fill_header_year(document, audit):
    """
    العام الدراسي في رأس الصفحة (استمارات اللغة الإنجليزية):
    Year: 202  / 202  ←  Year: 2026/2027
    """
    academic_year = format_academic_year_en(audit.academic_year)
    seen = set()

    for section in document.sections:
        for header in (
            section.header,
            section.first_page_header,
            section.even_page_header,
        ):
            element = header._element
            if id(element) in seen:
                continue
            seen.add(id(element))

            for paragraph in element.xpath(".//w:p"):
                # نصوص الفقرة نفسها فقط، دون نصوص مربعات النص
                # المثبتة داخلها (حتى لا تُمسح عناوين رأس الصفحة)
                nodes = paragraph.xpath("./w:r/w:t")
                text = "".join(node.text or "" for node in nodes)

                if "Year:" not in text or not nodes:
                    continue

                leading = text[:len(text) - len(text.lstrip())]
                nodes[0].text = f"{leading}Year: {academic_year}"
                nodes[0].set(
                    "{http://www.w3.org/XML/1998/namespace}space",
                    "preserve",
                )
                for node in nodes[1:]:
                    node.text = ""

    return document


def _find_tables(document, *markers):
    markers = [_normalize(m) for m in markers]
    found = []

    for table in document.part.element.xpath(".//w:tbl"):
        # نص الجدول نفسه فقط: بعض القوالب تضع جدولًا آخر (في إطار نصي)
        # داخل خلية من خلاياه، فلا يُحسب نص الجدول الداخلي له
        own = [
            node.text or ""
            for node in table.xpath(".//w:t")
            if node.xpath("ancestor::w:tbl[1]")[0] is table
        ]
        text = _normalize("".join(own))
        if any(marker in text for marker in markers):
            found.append(table)

    return found


def fill_grade_adjustments(document, audit, english, tools):
    """جدول تعديل درجات الطلبة (7 صفوف كحد أقصى)."""
    from .models import GradeAdjustmentTool

    english_names = dict(
        GradeAdjustmentTool.objects.values_list("name_ar", "name_en")
    )
    english_names.update({ar: en for ar, en, _marks in tools})

    adjustments = list(
        audit.grade_adjustments.all().order_by("id")
    )[:MAX_GRADE_ROWS]

    rows = []
    for adjustment in adjustments:
        if adjustment.adjustment_reason == "other":
            reason = adjustment.custom_adjustment_reason
        else:
            reason = adjustment.adjustment_reason

        tool = adjustment.assessment_tool
        if english:
            tool = english_names.get(tool, tool)

        rows.append([
            adjustment.seat_number,
            adjustment.student_name,
            _format_grade(adjustment.grade_before),
            _format_grade(adjustment.grade_after),
            reason,
            tool,
        ])

    for table in _find_tables(document, "Seat No.", "رقم الجلوس"):
        table_rows = _rows(table)
        columns = _grade_columns(table)

        for index, values in enumerate(rows):
            if 2 + index >= len(table_rows):
                break
            row_cells = _cells(table_rows[2 + index])
            by_grid = _grid_index(table_rows[2 + index])
            for col, value in enumerate(values):
                cell = None
                if columns and GRADE_KEYS[col] in columns:
                    cell = by_grid.get(columns[GRADE_KEYS[col]])
                if cell is None and not columns and col < len(row_cells):
                    cell = row_cells[col]
                if cell is None:
                    continue
                # عمودا الدرجة (قبل/بعد) ضيقان
                size = 9 if col in (2, 3) else 10
                _set_cell_text(cell, value, font_size=size)

    return document


# ترتيب القيم في صف التعديل
GRADE_KEYS = ("seat", "name", "before", "after", "reason", "tool")


def _grid_index(row):
    """خلايا الصف حسب موضعها في شبكة الجدول (مع مراعاة الخلايا المدمجة أفقيًا)."""
    out, index = {}, 0
    before = row.xpath("./w:trPr/w:gridBefore")
    if before:
        index = int(before[0].get(qn("w:val")))
    for cell in _cells(row):
        span = cell.xpath("./w:tcPr/w:gridSpan")
        out[index] = cell
        index += int(span[0].get(qn("w:val"))) if span else 1
    return out


def _grade_columns(table):
    """
    أعمدة جدول التعديل من عناوينها (لا من ترتيبها)، لأن بعض القوالب
    معكوسة الاتجاه: {seat, name, before, after, reason, tool} ← موضع العمود.
    """
    rows = _rows(table)
    if len(rows) < 2:
        return {}
    found = {}
    for row in rows[:2]:
        for index, cell in _grid_index(row).items():
            text = _normalize(_cell_text(cell))
            if not text:
                continue
            if "seat" in text or "الجلوس" in text:
                key = "seat"
            elif "student" in text or "الطالب" in text:
                key = "name"
            elif "reason" in text or "سبب" in text:
                key = "reason"
            elif ("tool" in text or "skill" in text or "أداة" in text
                  or "اداة" in text or "نوع" in text):
                key = "tool"
            elif text.startswith("before") or text.startswith("قبل"):
                key = "before"
            elif text.startswith("after") or text.startswith("بعد"):
                key = "after"
            else:
                continue
            found.setdefault(key, index)
    return found if len(found) == 6 else {}


def _format_notes(notes, english):
    if not notes:
        return ""

    items = [
        translate_observation(line) if english else line.strip()
        for line in notes.splitlines()
        if line.strip()
    ]

    return " + ".join(items)


def fill_technical_notes(document, audit, english):
    """
    الملاحظات الفنية لكل أداة تقويم، بنفس ترتيب الأدوات في القالب.
    """
    notes = get_audit_notes(audit)

    for table in _find_tables(
        document, "Comments on Teacher", "الملاحظات الفنية", "الملحوظات الفنية"
    ):
        # خانة الملاحظة: الأولى في الجداول المعكوسة، وإلا الأخيرة
        if english:
            note_col = 0 if _is_bidi(table) else -1
        else:
            note_col = 1

        # خانات الملاحظات الظاهرة فقط (الخانات المدمجة عموديًا
        # تُحسب خانة واحدة، مثل INFM/sm.1 مع NRTV/sm.2)
        targets = []
        for row in _rows(table)[1:]:
            cells = _cells(row)
            if not cells or len(cells) < 2:
                continue
            cell = cells[note_col]
            merge = cell.xpath("./w:tcPr/w:vMerge")
            if merge and merge[0].get(qn("w:val")) != "restart":
                continue
            targets.append(cell)

        for cell, note in zip(targets, notes):
            _set_cell_text(
                cell,
                _format_notes(note, english),
                font_size=10 if english else 11,
                bold=False,
            )

    return document


def fill_professional_programs(document, audit, english):
    """برنامجا الإنماء المهني المقترحان."""
    programs = [
        audit.professional_program_1,
        audit.professional_program_2,
    ]

    # استمارات اللغة الإنجليزية: جدول مستقل للبرامج (1. و 2.)
    separate = _find_tables(document, "Responsibility of")
    if separate:
        for table in separate:
            table_rows = _rows(table)
            for row_index, program in zip((1, 2), programs):
                if row_index < len(table_rows):
                    _set_cell_text(
                        _cells(table_rows[row_index])[1],
                        program,
                        font_size=10,
                    )
        return document

    for table in _find_tables(
        document, "Moderator", "اسم الفاحص"
    ):
        table_rows = _rows(table)

        for row_index, program in zip((1, 2), programs):
            cells = _cells(table_rows[row_index])
            cell = cells[-1] if english else cells[0]
            _set_cell_text(cell, program, font_size=10)

    return document


def build_subject_word_document(audit):
    """إنشاء الاستمارة المعبأة من قالب المادة الخاص."""
    config = export_config(audit.subject)
    template = TEMPLATES_DIR / config["template"]

    if not template.is_file():
        raise FileNotFoundError(
            f"لم يتم العثور على قالب الاستمارة: {config['template']}"
        )

    english = config["language"] == "en"
    document = Document(str(template))

    from .word_export_bilingual import filled_cells, start_fill_tracking
    start_fill_tracking()

    document = fill_labelled_cells(document, audit, english)
    document = fill_grade_adjustments(
        document, audit, english, config["tools"]
    )
    document = fill_technical_notes(document, audit, english)
    document = fill_professional_programs(document, audit, english)

    if english:
        document = fill_header_year(document, audit)

    # الاستمارة العربية: نفس آلية تثبيت الجداول في استمارة الفيزياء
    # (الجداول الرئيسية فقط، وليس الجداول داخل مربعات النص)
    # الاستمارة الإنجليزية: جداولها داخل مربعات نص ثابتة الحجم،
    # فلا تُغيّر خصائصها حتى لا يتغير شكلها.
    if not english:
        from .word_export import lock_physics_table_layout
        document = lock_physics_table_layout(document)

    # تنسيق الجداول: رقم الجلوس، تخصص المعلم، جدول الإنماء، التذييل
    from .word_layout import fit_filled_cells, fix_form_layout
    document = fix_form_layout(document)

    # تثبيت المقاسات: صفوف جداول مربعات النص بارتفاع ثابت لا يتجاوز المربع،
    # ثم تصغير خط أي قيمة أطول من خانتها، فلا يُقص الجدول ولا يتداخل
    from .word_layout import lock_textbox_rows
    cells = filled_cells()
    lock_textbox_rows(document, cells)
    fit_filled_cells(cells)

    return document
