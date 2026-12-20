"""
تصدير كشف الطلبة الحاصلين على درجة (صفر) بشكل النموذج الرسمي:
الترويسة، اسم المدرسة والعام الدراسي، الجدول (م، رقم الجلوس، اسم الطالب،
المادة، الأسباب) وعبارة «يعتمد،،، مدير المدرسة». صفحة لكل مدرسة.
"""

from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_BREAK
from docx.shared import Cm

from .years import ar_year
from .final_report_export import (
    _borders,
    _cell,
    _el,
    _paragraph_props,
    _row_height,
    _run,
    _table,
)

HEADER_IMAGE = (
    Path(__file__).resolve().parent / "word_templates" / "zero_grade_header.png"
)

HEADER_FILL = "D9D9D9"
MIN_ROWS = 11

# الأعمدة من اليمين: م | رقم الجلوس | اسم الطالب | المادة | الأسباب
WIDTHS = [1.0, 2.8, 5.6, 7.6, 8.4]
TITLES = ["م", "رقم الجلوس", "اسم الطالب", "المادة", "الأسباب"]


def build_zero_grade_document(data, output_path):
    """
    data: {"sheets": [{"school": ..., "rows": [...]}], "academic_year": "2026/2027"}
    """
    document = Document()

    section = document.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width = Cm(27.94)
    section.page_height = Cm(21.59)
    section.left_margin = section.right_margin = Cm(1.2)
    section.top_margin = Cm(4.6)
    section.bottom_margin = Cm(1.2)
    section.header_distance = Cm(0.4)

    header = section.header.paragraphs[0]
    _paragraph_props(header, align="center")
    header.add_run().add_picture(str(HEADER_IMAGE), width=Cm(25.5))

    first, _sep, second = data["academic_year"].partition("/")

    for index, sheet in enumerate(data["sheets"]):
        if index:
            breaker = document.add_paragraph()
            _paragraph_props(breaker)
            breaker.add_run().add_break(WD_BREAK.PAGE)

        info = document.add_paragraph()
        _paragraph_props(info, before=0, after=120)
        _run(info, "اسم المدرسة: ", size=15, bold=True)
        _run(info, sheet["school"] or "....................................", size=15, bold=True)
        _run(info, " " * 16, size=15)
        _run(info, "العام الدراسي: ", size=15, bold=True)
        _run(info, ar_year(data["academic_year"]), size=15, bold=True)

        rows = sheet["rows"]
        count = max(len(rows), MIN_ROWS)
        table = _table(document, count + 1, WIDTHS)
        head = table.rows[0]
        _row_height(head, 0.75)
        for cell, title in zip(head.cells, TITLES):
            _cell(cell, title, size=14, fill=HEADER_FILL)

        for number in range(count):
            row = table.rows[number + 1]
            _row_height(row, 0.68)
            item = rows[number] if number < len(rows) else None
            values = (
                [number + 1, item["seat_number"], item["student_name"],
                 item["subject"], item["reason"]]
                if item else ["", "", "", "", ""]
            )
            for col, (cell, value) in enumerate(zip(row.cells, values)):
                _cell(
                    cell, value, size=13,
                    bold=col == 0,
                    align="center" if col < 2 else None,
                )

        approve = document.add_paragraph()
        _paragraph_props(approve, align="left", before=360)
        _run(approve, "يعتمد،،،مدير المدرسة", size=14, bold=True)

    document.save(str(output_path))
    return output_path
