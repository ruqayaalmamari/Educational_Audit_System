
from sys import audit

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT

from pathlib import Path
from docx import Document


# موقع قالب الفيزياء الأصلي
TEMPLATE_PATH = (
    Path(__file__).resolve().parent
    / "word_templates"
    / "physics_original.docx"
)


def load_physics_template():
    """
    فتح نسخة من قالب استمارة الفيزياء الأصلي.
    لا يتم تعديل الملف الأصلي.
    """

    if not TEMPLATE_PATH.is_file():
        raise FileNotFoundError(
            "لم يتم العثور على قالب استمارة الفيزياء."
        )

    document = Document(str(TEMPLATE_PATH))

    return document


def fill_audit_subject_name(document, audit):
    """
    تغيير اسم المادة داخل مربعات النص في القالب الأصلي
    دون دمج الفقرات أو المساس بتنسيق الاستمارة.
    """
    if audit.subject == "physics":
        return document

    subject_name = audit.get_subject_display()

    # البحث داخل جميع أجزاء المستند بما فيها مربعات النص
    for paragraph in document.element.body.xpath(".//w:p"):
        text_nodes = paragraph.xpath(".//w:t")

        for i in range(len(text_nodes) - 1):
            first = text_nodes[i]
            second = text_nodes[i + 1]

            if (
                (first.text or "") == "ا"
                and (second.text or "") == "لفيزياء"
            ):
                first.text = ""
                second.text = subject_name
    
    return document


def fill_audit_academic_year(document, audit):
    """
    تحديث العام والفصل الدراسي في قالب Word الأصلي
    دون تغيير تنسيق الفقرات أو الجداول.
    """
    import re

    from dashboard.years import DEFAULT_YEAR, ar_year

    academic_year = ar_year(
        (audit.academic_year or DEFAULT_YEAR).strip()
    )

    semester_name = (
        "الثاني"
        if audit.semester == "second"
        else "الأول"
    )

    paragraphs = document.element.body.xpath(".//w:p")

    for index, paragraph in enumerate(paragraphs):
        nodes = paragraph.xpath(".//w:t")

        full_text = "".join(
            node.text or "" for node in nodes
        )

        # تحديث قيمة العام الدراسي فقط
        if re.fullmatch(
            r"\s*2025\s*/\s*2026\s*م\s*",
            full_text
        ):
            for node in nodes:
                if node.text and "2025" in node.text:
                    leading = node.text[
                        :len(node.text) - len(node.text.lstrip())
                    ]
                    node.text = leading + academic_year
                    break

        # تحديث الفصل الدراسي في الفقرة التالية
        if full_text.strip() == "الفصل الدراسي":
            if index + 1 < len(paragraphs):
                next_paragraph = paragraphs[index + 1]

                for node in next_paragraph.xpath(".//w:t"):
                    if node.text and node.text.strip() in (
                        "الأول", "الثاني"
                    ):
                        leading = node.text[
                            :len(node.text) - len(node.text.lstrip())
                        ]
                        node.text = leading + semester_name
                        break

    return document


def fill_physics_teacher_data(document, audit):
    """
    تعبئة بيانات المعلم داخل الجدول الأصلي.
    دون إنشاء جدول جديد.
    """

    table = document.tables[0]

    teacher_data = {
        (1, 1): audit.teacher_name,
        (2, 1): audit.teacher_file_number,
        (2, 3): audit.appointment_year,
        (3, 1): audit.teacher_specialization,
        (3, 3): audit.school.name,
        (4, 1): audit.governorate,
        (4, 3): (
            audit.visit_date.strftime("%Y/%m/%d")
            if audit.visit_date else ""
        ),
    }

    for (row, col), value in teacher_data.items():
        cell = table.cell(row, col)

        # المحافظة على تنسيق أول جزء نصي موجود
        if cell.paragraphs:
            paragraph = cell.paragraphs[0]

            if paragraph.runs:
                paragraph.runs[0].text = str(value or "")
                for run in paragraph.runs[1:]:
                    run.text = ""
            else:
                paragraph.add_run(str(value or ""))
        else:
            cell.text = str(value or "")

    return document

def inspect_physics_tables():
    """
    عرض أرقام الجداول الموجودة في قالب الفيزياء
    مع عدد الصفوف والأعمدة والنصوص الأولى.
    """
    document = load_physics_template()

    for index, table in enumerate(document.tables):
        print(f"\nجدول رقم: {index}")
        print(f"عدد الصفوف: {len(table.rows)}")
        print(f"عدد الأعمدة: {len(table.columns)}")

        for row in table.rows[:3]:
            values = [
                cell.text.strip().replace("\n", " ")
                for cell in row.cells
            ]
            print(" | ".join(values)[:300])

from copy import deepcopy


def fill_physics_grade_adjustments(document, audit):
    """
    تعبئة جدول تعديل درجات الطلبة في قالب الفيزياء.
    المحافظة على العناوين والتنسيق الأصلي.
    """

    table = document.tables[1]

    adjustments = list(
        audit.grade_adjustments.all().order_by("id")
    )

    first_data_row = 2
    available_rows = len(table.rows) - first_data_row

    # إضافة صفوف عند تجاوز العدد المتاح
    while len(adjustments) > available_rows:
        new_row = deepcopy(table.rows[-1]._tr)
        table._tbl.append(new_row)
        available_rows += 1

    for index, adjustment in enumerate(adjustments):
        row = table.rows[first_data_row + index]

        if adjustment.adjustment_reason == "other":
            reason = adjustment.custom_adjustment_reason
        else:
            reason = adjustment.adjustment_reason

        
        values = [
            adjustment.seat_number,
            adjustment.student_name,
            format_physics_grade(adjustment.grade_before),
            format_physics_grade(adjustment.grade_after),
            reason,
            adjustment.assessment_tool,
        ]


        for col_index, value in enumerate(values):
            cell = row.cells[col_index]

            # المحافظة على تنسيق النص الموجود
            paragraph = cell.paragraphs[0]

            if paragraph.runs:
                paragraph.runs[0].text = str(
                    value if value is not None else ""
                )

                for run in paragraph.runs[1:]:
                    run.text = ""
            else:
                paragraph.add_run(
                    str(value if value is not None else "")
                )

    return document



def center_physics_table_data(document):
    """
    توسيط محتويات الجداول أفقيًا وعموديًا
    دون تغيير حجم الخط أو عرض الأعمدة.
    """
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT

    for table_index, table in enumerate(document.tables):

        # عدم تغيير صفوف العناوين
        first_data_row = 1 if table_index == 0 else 2

        for row in table.rows[first_data_row:]:
            for cell in row.cells:

                # التوسيط العمودي
                cell.vertical_alignment = (
                    WD_CELL_VERTICAL_ALIGNMENT.CENTER
                )

                # توسيط جميع الفقرات داخل الخلية
                for paragraph in cell.paragraphs:
                    paragraph.alignment = (
                        WD_ALIGN_PARAGRAPH.CENTER
                    )

                    # إزالة المسافات البادئة التي قد تؤثر على التوسيط
                    paragraph.paragraph_format.left_indent = 0
                    paragraph.paragraph_format.right_indent = 0
                    paragraph.paragraph_format.first_line_indent = 0

    return document

def fill_physics_technical_notes(document, audit):
    """
    تعبئة الملاحظات الفنية من قاعدة البيانات
    داخل الجدول الأصلي، دون تغيير حجم الخط
    أو عرض الأعمدة.
    """
    from docx.oxml import OxmlElement
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT

    tables = document.part.element.xpath(".//w:tbl")

    # الجدول الذي نجح اختباره
    table = tables[3]

    notes = [
        audit.homework_notes,
        audit.inquiry_practical_notes,
        audit.short_tests_notes,
    ]

    for row_index, note in enumerate(notes, start=1):
        row = table.xpath("./w:tr")[row_index]
        cell = row.xpath("./w:tc")[1]

        paragraphs = cell.xpath("./w:p")

        if paragraphs:
            paragraph = paragraphs[0]
        else:
            paragraph = OxmlElement("w:p")
            cell.append(paragraph)

        # إزالة النصوص الموجودة داخل الفقرة فقط
        for run in paragraph.xpath("./w:r"):
            paragraph.remove(run)

        # إضافة الملاحظات الحقيقية
        run = OxmlElement("w:r")
        text = OxmlElement("w:t")
        text.text = format_physics_notes(note)

        run.append(text)
        paragraph.append(run)

        # توسيط النص أفقيًا
        from docx.oxml.ns import qn

        pPr = paragraph.find(qn("w:pPr"))
        if pPr is None:
            pPr = OxmlElement("w:pPr")
            paragraph.insert(0, pPr)

        jc = pPr.find(qn("w:jc"))
        if jc is None:
            jc = OxmlElement("w:jc")
            pPr.append(jc)

        jc.set(qn("w:val"), "center")

        # توسيط النص عموديًا
        tcPr = cell.find(qn("w:tcPr"))
        if tcPr is None:
            tcPr = OxmlElement("w:tcPr")
            cell.insert(0, tcPr)

        vAlign = tcPr.find(qn("w:vAlign"))
        if vAlign is None:
            vAlign = OxmlElement("w:vAlign")
            tcPr.append(vAlign)

        vAlign.set(qn("w:val"), "center")

    return document

def build_physics_word_document(audit):
    """
    إنشاء استمارة الفيزياء المعبأة
    باستخدام قالب Word الأصلي.
    """

    # المواد التي لها قوالب خاصة (الرياضيات، تقنية المعلومات)
    from .subject_forms import has_export_template

    if has_export_template(audit.subject):
        from .word_export_subjects import build_subject_word_document
        return build_subject_word_document(audit)

    # مواد التعليم ثنائي اللغة: استمارة إنجليزية كاملة
    from .bilingual import is_bilingual_subject

    if is_bilingual_subject(audit.subject):
        from .word_export_bilingual import (
            build_bilingual_word_document,
        )
        return build_bilingual_word_document(audit)

    # فتح نسخة جديدة من القالب الأصلي
    document = load_physics_template()
   
    # تعبئة بيانات المدرسة والمعلم
    document = fill_physics_teacher_data(
        document, audit
    )

    # تعبئة حالات تعديل درجات الطلبة
    document = fill_physics_grade_adjustments(
        document, audit
    )

    # تعبئة الملاحظات الفنية
    document = fill_physics_technical_notes(
        document, audit
    )
    document = fill_physics_professional_programs(
        document, audit
    )

    # توسيط البيانات داخل الجداول
    document = center_physics_table_data(
        document
    )
    

    document = lock_physics_table_layout(document)
    document = fill_physics_team_names(document, audit)

    # تغيير اسم المادة بعد الانتهاء من تعبئة المستند
    # document = fill_audit_subject_name(document, audit)
    
    document = fill_audit_subject_name(document, audit)
    document = fill_audit_academic_year(document, audit)

    # تنسيق الجداول: رقم الجلوس، تخصص المعلم، جدول الإنماء، التذييل
    from .word_layout import fix_form_layout
    document = fix_form_layout(document)
    return document
  

def format_physics_notes(notes):
    """
    فصل الملاحظات بعلامة + مع إزالة الأسطر الفارغة.
    """

    if not notes:
        return ""

    items = [
        item.strip()
        for item in notes.splitlines()
        if item.strip()
    ]

    return " + ".join(items)

def lock_physics_table_layout(document):
    """
    تثبيت أبعاد الجداول وصفوفها
    اعتمادًا على قالب الفيزياء الأصلي.
    """

    from docx.enum.table import WD_ROW_HEIGHT_RULE
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    for table in document.tables:

        # منع التعديل التلقائي لعرض الأعمدة
        table.autofit = False

        # تثبيت ارتفاع جميع الصفوف
        for row in table.rows:

            # استخدام الارتفاع الموجود في القالب
            if row.height is not None:
                row.height_rule = (
                    WD_ROW_HEIGHT_RULE.EXACTLY
                )

            # منع انقسام الصف بين صفحتين
            trPr = row._tr.get_or_add_trPr()

            if trPr.find(qn("w:cantSplit")) is None:
                trPr.append(
                    OxmlElement("w:cantSplit")
                )

    return document

def format_physics_grade(value):
    """
    عرض الدرجة دون أصفار عشرية زائدة.
    """

    if value is None:
        return ""

    return format(value, "f").rstrip("0").rstrip(".")

def fill_physics_professional_programs(document, audit):
    """
    تعبئة برنامجي الإنماء المهني المقترحين
    داخل الخانتين الأصليتين في قالب Word.
    """

    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tables = document.part.element.xpath(".//w:tbl")

    # الجدول الذي تحققنا منه بالتجربة
    table = tables[6]
    rows = table.xpath("./w:tr")

    programs = [
        audit.professional_program_1,
        audit.professional_program_2,
    ]

    for row_index, program in zip((1, 2), programs):

        cell = rows[row_index].xpath("./w:tc")[0]

        paragraphs = cell.xpath("./w:p")

        if paragraphs:
            paragraph = paragraphs[0]
        else:
            paragraph = OxmlElement("w:p")
            cell.append(paragraph)

        runs = paragraph.xpath("./w:r")

        if runs:
            run = runs[0]

            # إزالة النص السابق فقط
            for text_node in run.xpath("./w:t"):
                run.remove(text_node)
        else:
            run = OxmlElement("w:r")
            paragraph.append(run)

        text = OxmlElement("w:t")
        text.text = str(program or "")
        run.append(text)

        # توسيط النص أفقيًا
        pPr = paragraph.find(qn("w:pPr"))

        if pPr is None:
            pPr = OxmlElement("w:pPr")
            paragraph.insert(0, pPr)

        jc = pPr.find(qn("w:jc"))

        if jc is None:
            jc = OxmlElement("w:jc")
            pPr.append(jc)

        jc.set(qn("w:val"), "center")

    return document

def fill_physics_team_names(document, audit):
    """
    تعبئة اسم الفاحص ورئيس الفريق في قالب Word
    مع تحديث تمثيلي جدول التوقيعات.
    """

    from members.models import TeamMember, MemberAccess
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    # استدعاء اسم الفاحص
    access = MemberAccess.objects.filter(
        user=audit.examiner
    ).select_related("member").first()

    examiner_name = (
        access.member.name
        if access
        else audit.examiner.get_full_name()
        or audit.examiner.username
    )

    # استدعاء رئيس الفريق
    leader = TeamMember.objects.filter(
        team=audit.team,
        role="leader"
    ).order_by("list_order", "id").first()

    leader_name = leader.name if leader else ""

    tables = document.part.element.xpath(".//w:tbl")

    # تحديث التمثيلين الموجودين في القالب الأصلي
    for table_index in (6, 7):

        table = tables[table_index]
        rows = table.xpath("./w:tr")

        for row_index, name in (
            (1, examiner_name),
            (2, leader_name),
        ):

            cell = rows[row_index].xpath("./w:tc")[2]

            paragraphs = cell.xpath("./w:p")
            if not paragraphs:
                paragraph = OxmlElement("w:p")
                cell.append(paragraph)
            else:
                paragraph = paragraphs[0]

            runs = paragraph.xpath("./w:r")

            if runs:
                run = runs[0]
                for node in run.xpath("./w:t"):
                    run.remove(node)
            else:
                run = OxmlElement("w:r")
                paragraph.append(run)

            text = OxmlElement("w:t")
            text.text = str(name)
            run.append(text)

            # توسيط الاسم دون تغيير أبعاد الخلية
            pPr = paragraph.find(qn("w:pPr"))
            if pPr is None:
                pPr = OxmlElement("w:pPr")
                paragraph.insert(0, pPr)

            jc = pPr.find(qn("w:jc"))
            if jc is None:
                jc = OxmlElement("w:jc")
                pPr.append(jc)

            jc.set(qn("w:val"), "center")

    return document
