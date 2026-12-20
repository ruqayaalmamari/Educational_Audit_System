"""
تصدير التقرير الختامي لرئيس فريق الفحص والتدقيق النهائي (Word)
بشكل النموذج الرسمي: الترويسة، إطار العنوان، جدول أعداد المعلمين،
جدول الصعوبات والمقترحات، وأسماء رئيسي الفريقين والمشرف العام.
"""

import re
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt

HEADER_IMAGE = (
    Path(__file__).resolve().parent / "word_templates" / "final_report_header.png"
)

FONT = "Sakkal Majalla"
HEADER_FILL = "D9D9D9"
RED = "C00000"


def _el(tag, **attrs):
    element = OxmlElement(tag)
    for key, value in attrs.items():
        element.set(qn(f"w:{key}"), str(value))
    return element


def _paragraph_props(paragraph, align=None, before=0, after=0, line=None):
    p_pr = paragraph._p.get_or_add_pPr()
    for child in list(p_pr):
        p_pr.remove(child)
    p_pr.append(_el("w:bidi"))
    spacing = _el("w:spacing", before=before, after=after)
    if line:
        spacing.set(qn("w:line"), str(line))
        spacing.set(qn("w:lineRule"), "auto")
    p_pr.append(spacing)
    if align:
        p_pr.append(_el("w:jc", val=align))


from .years import ar_year  # noqa: E402


def _run(paragraph, text, size=14, bold=False, color=None):
    """تشغيل نصي: العربي rtl، والأرقام والسنة باتجاه يسار-يمين."""
    for part in re.split(r"([0-9][0-9 /]*[0-9]|[0-9])", text):
        if not part:
            continue
        run = paragraph.add_run()
        r_pr = run._r.get_or_add_rPr()
        r_pr.append(_el("w:rFonts", ascii=FONT, hAnsi=FONT, cs=FONT))
        if bold:
            r_pr.append(_el("w:b"))
            r_pr.append(_el("w:bCs"))
        if color:
            r_pr.append(_el("w:color", val=color))
        r_pr.append(_el("w:sz", val=int(size * 2)))
        r_pr.append(_el("w:szCs", val=int(size * 2)))
        if not re.fullmatch(r"[0-9][0-9 /]*", part):
            r_pr.append(_el("w:rtl"))
        run.text = part
    return paragraph


def _borders(element_pr, tag, size=8, color="000000", sides=None):
    borders = _el(tag)
    for side in sides or ("top", "left", "bottom", "right", "insideH", "insideV"):
        borders.append(_el(f"w:{side}", val="single", sz=size, space=0, color=color))
    element_pr.append(borders)


def _table(document, rows, widths_cm, borders=True):
    table = document.add_table(rows=rows, cols=len(widths_cm))
    tbl_pr = table._tbl.tblPr
    for child in list(tbl_pr):
        if child.tag in (qn("w:tblStyle"), qn("w:tblW"), qn("w:tblLook")):
            tbl_pr.remove(child)
    tbl_pr.append(_el("w:bidiVisual"))
    tbl_pr.append(_el("w:tblW", w=int(sum(widths_cm) * 567), type="dxa"))
    tbl_pr.append(_el("w:jc", val="center"))
    if borders:
        _borders(tbl_pr, "w:tblBorders")
    tbl_pr.append(_el("w:tblLayout", type="fixed"))
    margins = _el("w:tblCellMar")
    margins.append(_el("w:left", w=60, type="dxa"))
    margins.append(_el("w:right", w=60, type="dxa"))
    tbl_pr.append(margins)

    grid = table._tbl.tblGrid
    for col, width in zip(grid.findall(qn("w:gridCol")), widths_cm):
        col.set(qn("w:w"), str(int(width * 567)))
    for row in table.rows:
        for cell, width in zip(row.cells, widths_cm):
            cell.width = Cm(width)
    return table


def _cell(cell, text, size=13, bold=True, fill=None, align="center", color=None):
    tc_pr = cell._tc.get_or_add_tcPr()
    if fill:
        tc_pr.append(_el("w:shd", val="clear", color="auto", fill=fill))
    tc_pr.append(_el("w:vAlign", val="center"))
    paragraph = cell.paragraphs[0]
    _paragraph_props(paragraph, align=align)
    lines = str(text).split("\n") if text is not None else [""]
    _run(paragraph, lines[0], size=size, bold=bold, color=color)
    for line in lines[1:]:
        extra = cell.add_paragraph()
        _paragraph_props(extra, align=align)
        _run(extra, line, size=size, bold=bold, color=color)


def _row_height(row, cm, exact=False):
    tr_pr = row._tr.get_or_add_trPr()
    tr_pr.append(_el("w:trHeight", val=int(cm * 567), hRule="exact" if exact else "atLeast"))


def _counts_table(document, blocks):
    widths = [1.52] * 12
    table = _table(document, 6, widths)

    for index, groups in enumerate(blocks):
        head, sub, values = (table.rows[index * 3 + i] for i in range(3))
        _row_height(head, 0.6)
        _row_height(sub, 0.5)
        _row_height(values, 0.6)
        col = 0
        for group in groups:
            span = len(group["cells"])
            if group["split"]:
                top = head.cells[col].merge(head.cells[col + span - 1])
                _cell(top, group["title"], size=12, fill=HEADER_FILL)
                for i, cell in enumerate(group["cells"]):
                    _cell(sub.cells[col + i], cell["sub"], size=12, fill=HEADER_FILL)
            else:
                merged = head.cells[col].merge(sub.cells[col])
                _cell(merged, group["title"], size=12, fill=HEADER_FILL)
            for i, cell in enumerate(group["cells"]):
                _cell(values.cells[col + i], cell["value"], size=13)
            col += span
    return table


def _difficulties_table(document, difficulties):
    rows = difficulties or [{"difficulty": "", "proposal": ""}] * 3
    widths = [1.0, 8.75, 8.75]
    table = _table(document, len(rows) + 1, widths)
    header = table.rows[0]
    _row_height(header, 0.75)
    for cell, text in zip(header.cells, ("م", "الصعوبات", "المقترحات")):
        _cell(cell, text, size=14, fill=HEADER_FILL)

    for number, (row, item) in enumerate(zip(table.rows[1:], rows), start=1):
        _row_height(row, 1.0)
        _cell(row.cells[0], number, size=13, fill=HEADER_FILL)
        _cell(row.cells[1], item.get("difficulty", ""), size=13, bold=False, align=None)
        _cell(row.cells[2], item.get("proposal", ""), size=13, bold=False, align=None)
    return table


def _signature_images(data):
    """صور تواقيع من وقّع فقط، بترتيب: رئيسا الفريقين ثم المشرف العام."""
    from .signatures import signature_bytes

    images = []
    for signer in data.get("signers", []):
        images.append(signature_bytes(signer["user"]) if signer["signed"] and signer["user"] else None)
    return images


def build_final_report_document(data, output_path):
    document = Document()

    section = document.sections[0]
    section.orientation = WD_ORIENT.PORTRAIT
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.left_margin = section.right_margin = Cm(1.2)
    section.top_margin = Cm(3.9)
    section.bottom_margin = Cm(1.2)
    section.header_distance = Cm(0.4)
    section.footer_distance = Cm(0.6)

    # الترويسة الرسمية (الشعارات ونص النموذج) كما في القالب
    header = section.header.paragraphs[0]
    _paragraph_props(header, align="center")
    header.add_run().add_picture(str(HEADER_IMAGE), width=Cm(19.4))

    footer = section.footer.paragraphs[0]
    _paragraph_props(footer)
    _run(footer, f"نسخة العام {ar_year(data['academic_year'])}", size=11)

    # إطار العنوان
    box = _table(document, 1, [18.6], borders=False)
    tbl_pr = box._tbl.tblPr
    _borders(tbl_pr, "w:tblBorders", size=12, color="A6A6A6",
             sides=("top", "left", "bottom", "right"))
    cell = box.rows[0].cells[0]
    cell._tc.get_or_add_tcPr().append(_el("w:shd", val="clear", color="auto", fill="F2F2F2"))
    title = cell.paragraphs[0]
    _paragraph_props(title, align="center", before=60, after=40)
    _run(title, "التقرير الختامي لرئيس فريق الفحص والتدقيق النهائي ", size=18, bold=True)
    _run(title, f"({data['school_label']})", size=18, bold=True, color=RED)
    period = cell.add_paragraph()
    _paragraph_props(period, before=0, after=60)
    _run(period, f"للعام الدراسي: {data['year_display']}م", size=16, bold=True)
    _run(period, " " * 22, size=16)
    _run(period, f"الفصل الدراسي: {data['semester_name']}", size=16, bold=True)

    heading = document.add_paragraph()
    _paragraph_props(heading, before=160, after=60)
    _run(heading, "أولًا: عدد المعلمين الذين نُفِّذ الفحص والتدقيق النهائي لملفات أعمال طلبتهم:",
         size=14, bold=True)
    _counts_table(document, data["blocks"])

    heading = document.add_paragraph()
    _paragraph_props(heading, before=200, after=60)
    _run(heading, "ثانيًا: الصعوبات التي واجهت تنفيذ أعمال الفحص والتدقيق النهائي ومقترحات معالجتها:",
         size=14, bold=True)
    _difficulties_table(document, data["difficulties"])

    spacer = document.add_paragraph()
    _paragraph_props(spacer, before=240, after=0)

    # الأسماء والتوقيعات
    names = [
        (f"اسم رئيس الفريق {leader['number']}: {leader['name']}", "توقيعه:")
        for leader in data["leaders"]
    ]
    names.append((
        f"اسم المشرف العام على أعمال الفحص والتدقيق: {data['supervisor']}",
        "توقيعه:",
    ))
    signatures = _table(document, len(names), [13.1, 5.5], borders=False)
    images = _signature_images(data)
    for index, (row, (name, sign)) in enumerate(zip(signatures.rows, names)):
        _row_height(row, 0.8)
        _cell(row.cells[0], name, size=14, align=None)
        _cell(row.cells[1], sign, size=14, align=None)
        image = images[index] if index < len(images) else None
        if image:
            try:
                import io

                from docx.shared import Cm as _Cm

                paragraph = row.cells[1].paragraphs[0]
                paragraph.add_run(" ").add_picture(io.BytesIO(image), height=_Cm(1.0))
            except Exception:
                pass

    document.save(str(output_path))
    return output_path
