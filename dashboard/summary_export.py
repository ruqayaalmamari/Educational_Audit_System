"""
تصدير «كشف بعدد حالات الدرجات المعدلة» بقالب Word الرسمي
(dashboard/word_templates/grade_adjustments_summary.docx)
مع المحافظة على شكل القالب: الشعار والعناوين وتنسيق الجدول.
"""

import copy
import re
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

TEMPLATE_PATH = (
    Path(__file__).resolve().parent
    / "word_templates"
    / "grade_adjustments_summary.docx"
)

TITLE_PREFIX = "كشف بعدد حالات الدرجات المعدلة"


def _first_cell_paragraph(cell):
    return cell._tc.find(qn("w:p"))


def _set_cell_text(tc, text):
    """
    يضع النص في الخلية مع الإبقاء على تنسيق القالب:
    يُستخدم تنسيق أول تشغيل (run) إن وجد، وإلا تنسيق علامة الفقرة.
    """
    paragraph = tc.find(qn("w:p"))
    runs = paragraph.findall(qn("w:r"))

    if runs:
        run = runs[0]
        for extra in runs[1:]:
            paragraph.remove(extra)
        for child in list(run):
            if child.tag != qn("w:rPr"):
                run.remove(child)
    else:
        run = paragraph.makeelement(qn("w:r"), {})
        p_pr = paragraph.find(qn("w:pPr"))
        mark = p_pr.find(qn("w:rPr")) if p_pr is not None else None
        if mark is not None:
            run.append(copy.deepcopy(mark))
        paragraph.append(run)

    if not text:
        if run.getparent() is not None:
            paragraph.remove(run)
        return

    r_pr = run.find(qn("w:rPr"))
    is_arabic = any("؀" <= ch <= "ۿ" for ch in text)
    if r_pr is not None:
        rtl = r_pr.find(qn("w:rtl"))
        if is_arabic and rtl is None:
            r_pr.append(r_pr.makeelement(qn("w:rtl"), {}))
        elif not is_arabic and rtl is not None:
            r_pr.remove(rtl)

    t = run.makeelement(qn("w:t"), {})
    t.text = text
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    run.append(t)


def _row_cells(tr):
    return tr.findall(qn("w:tc"))


def _add_other_column(table_el, rows):
    """
    إضافة عمود «أسباب أخرى» قبل عمود المجموع عند وجود حالات
    بأسباب غير الستة، بنسخ تنسيق عمود السبب السادس.
    """
    grid = table_el.find(qn("w:tblGrid"))
    cols = grid.findall(qn("w:gridCol"))
    new_col = copy.deepcopy(cols[6])
    cols[6].addnext(new_col)

    # توزيع عرض الجدول: يبقى عمود المادة، وتتساوى بقية الأعمدة
    cols = grid.findall(qn("w:gridCol"))
    total_width = sum(int(c.get(qn("w:w"))) for c in cols) - int(
        new_col.get(qn("w:w"))
    )
    first = int(cols[0].get(qn("w:w")))
    each = (total_width - first) // (len(cols) - 1)
    for col in cols[1:]:
        col.set(qn("w:w"), str(each))

    for tr in rows:
        cells = _row_cells(tr)
        new_cell = copy.deepcopy(cells[6])
        cells[6].addnext(new_cell)

        cells = _row_cells(tr)
        widths = []
        for tc in cells:
            tc_w = tc.find(qn("w:tcPr")).find(qn("w:tcW"))
            widths.append(tc_w)
        first_w = int(widths[0].get(qn("w:w")))
        others = 5000 - first_w
        each = others // (len(widths) - 1)
        for tc_w in widths[1:]:
            tc_w.set(qn("w:w"), str(each))
            tc_w.set(qn("w:type"), "pct")


def build_summary_document(summary, output_path):
    """
    summary: قاموس من _grade_summary_data يحوي:
      title, subtitle, rows [{name, counts[6], other, total}],
      totals[6], other_total, grand_total, percents[6], other_percent,
      has_other
    """
    document = Document(str(TEMPLATE_PATH))

    # العنوان + سطر العام والفصل
    for paragraph in document.paragraphs:
        if paragraph.text.strip().startswith(TITLE_PREFIX):
            runs = paragraph.runs
            runs[0].text = summary["title"]
            for run in runs[1:]:
                run.text = ""

            sub = copy.deepcopy(paragraph._p)
            paragraph._p.addnext(sub)
            sub_runs = sub.findall(qn("w:r"))
            for extra in sub_runs[1:]:
                sub.remove(extra)
            size = sub_runs[0].find(qn("w:rPr"))
            if size is not None:
                for tag in ("w:sz", "w:szCs"):
                    el = size.find(qn(tag))
                    if el is not None:
                        el.set(qn("w:val"), "24")
            # العام (2026/2027) في تشغيل مستقل بلا rtl حتى لا ينعكس في Word
            base = sub_runs[0]
            previous = base
            for part in re.split(r"(\d+/\d+)", summary["subtitle"]):
                if not part:
                    continue
                run = copy.deepcopy(base)
                run.find(qn("w:t")).text = part
                run.find(qn("w:t")).set(
                    "{http://www.w3.org/XML/1998/namespace}space", "preserve"
                )
                if re.fullmatch(r"\d+/\d+", part):
                    r_pr = run.find(qn("w:rPr"))
                    rtl = r_pr.find(qn("w:rtl")) if r_pr is not None else None
                    if rtl is not None:
                        r_pr.remove(rtl)
                previous.addnext(run)
                previous = run
            sub.remove(base)

            # فقرة باتجاه يمين-يسار لترتيب أجزاء السطر ترتيبًا صحيحًا
            p_pr = sub.find(qn("w:pPr"))
            if p_pr is None:
                p_pr = sub.makeelement(qn("w:pPr"), {})
                sub.insert(0, p_pr)
            if p_pr.find(qn("w:bidi")) is None:
                bidi = p_pr.makeelement(qn("w:bidi"), {})
                p_pr.insert(0, bidi)
            break

    table_el = document.tables[0]._tbl
    rows = table_el.findall(qn("w:tr"))
    header, prototype = rows[0], rows[1]
    total_row, percent_row = rows[-2], rows[-1]

    if summary["has_other"]:
        _add_other_column(table_el, [header, prototype, total_row, percent_row])
        _set_cell_text(_row_cells(header)[7], "أسباب أخرى")

    # صفوف المواد: نسخة من الصف الأول لكل مادة
    for tr in rows[1:-2]:
        table_el.remove(tr)

    for item in summary["rows"]:
        tr = copy.deepcopy(prototype)
        cells = _row_cells(tr)
        values = [item["name"]] + [
            str(v) if v else "" for v in item["counts"]
        ]
        if summary["has_other"]:
            values.append(str(item["other"]) if item["other"] else "")
        values.append(str(item["total"]))
        for tc, value in zip(cells, values):
            _set_cell_text(tc, value)
        total_row.addprevious(tr)

    totals = [str(v) for v in summary["totals"]]
    percents = [f"{p}%" for p in summary["percents"]]
    if summary["has_other"]:
        totals.append(str(summary["other_total"]))
        percents.append(f"{summary['other_percent']}%")
    totals.append(str(summary["grand_total"]))
    percents.append("100%" if summary["grand_total"] else "0%")

    for tc, value in zip(_row_cells(total_row)[1:], totals):
        _set_cell_text(tc, value)
    for tc, value in zip(_row_cells(percent_row)[1:], percents):
        _set_cell_text(tc, value)

    document.save(str(output_path))
    return output_path
