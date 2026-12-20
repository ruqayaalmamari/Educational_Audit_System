"""
تصدير كشفي الملحوظات الفنية التي تحتاج إلى تطوير بقالبيهما الرسميين:
  word_templates/technical_notes_list.docx  (الاستمارات وملحوظاتها)
  word_templates/technical_notes_count.docx (عدد الاستمارات لكل مادة)
مع المحافظة على شكل القالب: إطار العنوان وتنسيق الجداول.
"""

import copy
import re
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

TEMPLATES = Path(__file__).resolve().parent / "word_templates"
LIST_TEMPLATE = TEMPLATES / "technical_notes_list.docx"
COUNT_TEMPLATE = TEMPLATES / "technical_notes_count.docx"

XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def _text(element):
    return "".join(t.text or "" for t in element.iter(qn("w:t")))


def _set_paragraph_text(paragraph, text):
    """نص الفقرة في أول تشغيل مع الإبقاء على تنسيقه، وحذف البقية."""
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

    if text == "":
        paragraph.remove(run)
        return

    is_arabic = any("؀" <= ch <= "ۿ" for ch in text)
    r_pr = run.find(qn("w:rPr"))
    if r_pr is None:
        r_pr = run.makeelement(qn("w:rPr"), {})
        run.insert(0, r_pr)
    rtl = r_pr.find(qn("w:rtl"))
    if is_arabic and rtl is None:
        r_pr.append(r_pr.makeelement(qn("w:rtl"), {}))
    elif not is_arabic and rtl is not None:
        r_pr.remove(rtl)

    t = run.makeelement(qn("w:t"), {})
    t.text = text
    t.set(XML_SPACE, "preserve")
    run.append(t)


def _ensure_bidi(paragraph):
    p_pr = paragraph.find(qn("w:pPr"))
    if p_pr is None:
        p_pr = paragraph.makeelement(qn("w:pPr"), {})
        paragraph.insert(0, p_pr)
    if p_pr.find(qn("w:bidi")) is None:
        bidi = p_pr.makeelement(qn("w:bidi"), {})
        # bidi يأتي قبل spacing و ind و jc و rPr في ترتيب المخطط
        before = None
        for tag in ("w:adjustRightInd", "w:snapToGrid", "w:spacing", "w:ind",
                    "w:contextualSpacing", "w:jc", "w:textDirection",
                    "w:textAlignment", "w:outlineLvl", "w:rPr"):
            before = p_pr.find(qn(tag))
            if before is not None:
                break
        if before is not None:
            before.addprevious(bidi)
        else:
            p_pr.append(bidi)
    return p_pr


def _set_title(document, title, min_height_pt=None):
    """
    تغيير نص إطار العنوان (نسختا Word الحديثة والبديلة).
    إذا طال العنوان عن نص القالب يُرفع ارتفاع الإطار إلى min_height_pt
    ليتسع لسطرين بدل أن يُقص.
    """
    body = document.element.body
    original = ""
    for box in body.iter(qn("w:txbxContent")):
        for paragraph in box.findall(qn("w:p")):
            if _text(paragraph).strip().startswith("كشف"):
                original = original or _text(paragraph).strip()
                _set_paragraph_text(paragraph, title)

    if not min_height_pt or len(title) <= len(original):
        return

    emu = str(int(min_height_pt * 12700))
    wp = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
    a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    for anchor in body.iter(f"{{{wp}}}anchor"):
        if anchor.find(f".//{qn('w:txbxContent')}") is None:
            continue
        extent = anchor.find(f"{{{wp}}}extent")
        if extent is not None:
            extent.set("cy", emu)
        for ext in anchor.iter(f"{{{a}}}ext"):
            if ext.get("cy") is not None:
                ext.set("cy", emu)
    for shape in body.iter():
        style = shape.get("style") if isinstance(shape.tag, str) else None
        if style and "height:" in style and shape.tag.startswith(
            "{urn:schemas-microsoft-com:vml}"
        ):
            shape.set(
                "style",
                re.sub(r"height:[0-9.]+pt", f"height:{min_height_pt}pt", style),
            )


def _subtitle_paragraph(template_paragraph, text):
    """فقرة العام والفصل: وسط، يمين-يسار، والعام بلا rtl كي لا ينعكس."""
    paragraph = template_paragraph.makeelement(qn("w:p"), {})
    p_pr = _ensure_bidi(paragraph)
    jc = p_pr.makeelement(qn("w:jc"), {qn("w:val"): "center"})
    p_pr.append(jc)
    spacing = p_pr.makeelement(
        qn("w:spacing"), {qn("w:before"): "120", qn("w:after"): "120"}
    )
    p_pr.find(qn("w:bidi")).addnext(spacing)

    for part in re.split(r"(\d+/\d+)", text):
        if not part:
            continue
        run = paragraph.makeelement(qn("w:r"), {})
        r_pr = run.makeelement(qn("w:rPr"), {})
        fonts = r_pr.makeelement(qn("w:rFonts"), {
            qn("w:ascii"): "Calibri", qn("w:hAnsi"): "Calibri",
            qn("w:cs"): "Calibri",
        })
        r_pr.append(fonts)
        r_pr.append(r_pr.makeelement(qn("w:b"), {}))
        r_pr.append(r_pr.makeelement(qn("w:bCs"), {}))
        r_pr.append(r_pr.makeelement(qn("w:sz"), {qn("w:val"): "24"}))
        r_pr.append(r_pr.makeelement(qn("w:szCs"), {qn("w:val"): "24"}))
        if not re.fullmatch(r"\d+/\d+", part):
            r_pr.append(r_pr.makeelement(qn("w:rtl"), {}))
        run.append(r_pr)
        t = run.makeelement(qn("w:t"), {})
        t.text = part
        t.set(XML_SPACE, "preserve")
        run.append(t)
        paragraph.append(run)

    return paragraph


def _cells(tr):
    return tr.findall(qn("w:tc"))


def _set_cell(tc, text):
    paragraphs = tc.findall(qn("w:p"))
    for extra in paragraphs[1:]:
        tc.remove(extra)
    _set_paragraph_text(paragraphs[0], text)


def _set_cell_lines(tc, lines):
    """سطر لكل أداة في خلية الملحوظات، بتنسيق الفقرة الأولى في القالب."""
    paragraphs = tc.findall(qn("w:p"))
    prototype = copy.deepcopy(paragraphs[0])
    for paragraph in paragraphs:
        tc.remove(paragraph)

    for line in lines or [""]:
        paragraph = copy.deepcopy(prototype)
        _ensure_bidi(paragraph)
        _set_paragraph_text(paragraph, line)
        tc.append(paragraph)


def _clear_vmerge(tc):
    tc_pr = tc.find(qn("w:tcPr"))
    merge = tc_pr.find(qn("w:vMerge")) if tc_pr is not None else None
    if merge is not None:
        tc_pr.remove(merge)


def build_notes_list_document(data, output_path):
    """الكشف التفصيلي: المادة (مدمجة رأسيًا) | م | المعلم | المدرسة | الملحوظات."""
    document = Document(str(LIST_TEMPLATE))
    _set_title(document, data["list_title"])

    body = document.element.body
    table_el = document.tables[0]._tbl

    # سطر العام والفصل في الفقرة الفارغة قبل الجدول
    blank = None
    for paragraph in body.findall(qn("w:p")):
        if paragraph.getnext() is table_el:
            blank = paragraph
            break
    if blank is not None:
        blank.addprevious(_subtitle_paragraph(blank, data["subtitle"]))

    rows = table_el.findall(qn("w:tr"))
    first_proto = copy.deepcopy(rows[1])   # أول صف في المادة (بداية الدمج)
    next_proto = copy.deepcopy(rows[2])    # بقية صفوف المادة (استمرار الدمج)

    # صفوف القالب الأخيرة تدمج المعلم والمدرسة؛ لا نحتاجها
    for proto in (first_proto, next_proto):
        for tc in _cells(proto)[1:]:
            _clear_vmerge(tc)

    for tr in rows[1:]:
        table_el.remove(tr)

    for group in data["groups"]:
        for index, row in enumerate(group["rows"]):
            tr = copy.deepcopy(first_proto if index == 0 else next_proto)
            cells = _cells(tr)
            _set_cell(cells[0], group["name"] if index == 0 else "")
            _set_cell(cells[1], str(row["number"]))
            _set_cell(cells[2], row["teacher"])
            _set_cell(cells[3], row["school"])
            _set_cell_lines(cells[4], row["text"])
            table_el.append(tr)

    if not data["groups"]:
        tr = copy.deepcopy(first_proto)
        cells = _cells(tr)
        _clear_vmerge(cells[0])
        for tc in cells[:4]:
            _set_cell(tc, "")
        _set_cell_lines(cells[4], ["لا توجد ملحوظات فنية للفصل المختار"])
        table_el.append(tr)

    document.save(str(output_path))
    return output_path


def build_notes_count_document(data, output_path):
    """كشف العدد: م | المادة | عدد الاستمارات، وصف المجموع."""
    document = Document(str(COUNT_TEMPLATE))
    _set_title(document, data["count_title"], min_height_pt=57)

    body = document.element.body
    table_el = document.tables[0]._tbl

    # الجدول عائم في القالب؛ نجعله ضمن النص ليأتي تحت سطر العام والفصل
    tbl_pr = table_el.find(qn("w:tblPr"))
    floating = tbl_pr.find(qn("w:tblpPr"))
    if floating is not None:
        tbl_pr.remove(floating)
    jc = tbl_pr.find(qn("w:jc"))
    if jc is None:
        jc = tbl_pr.makeelement(qn("w:jc"), {qn("w:val"): "center"})
        anchor = tbl_pr.find(qn("w:tblW"))
        anchor.addnext(jc)

    title_paragraph = table_el.getprevious()
    while title_paragraph is not None and title_paragraph.tag != qn("w:p"):
        title_paragraph = title_paragraph.getprevious()
    subtitle = _subtitle_paragraph(table_el, data["subtitle"])
    p_pr = subtitle.find(qn("w:pPr"))
    # مسافة تحت إطار العنوان (يصبح سطرين عند طول العنوان)
    p_pr.find(qn("w:spacing")).set(qn("w:before"), "720")
    table_el.addprevious(subtitle)

    rows = table_el.findall(qn("w:tr"))
    prototype = copy.deepcopy(rows[1])
    total_row = rows[-1]
    for tr in rows[1:-1]:
        table_el.remove(tr)

    for index, group in enumerate(data["groups"], start=1):
        tr = copy.deepcopy(prototype)
        cells = _cells(tr)
        _set_cell(cells[0], str(index))
        _set_cell(cells[1], group["name"])
        _set_cell(cells[2], str(group["count"]))
        total_row.addprevious(tr)

    _set_cell(_cells(total_row)[-1], str(data["notes_total"]))

    document.save(str(output_path))
    return output_path
