"""تصدير خطة الزيارات إلى Excel (بدون مكتبات خارجية)."""

import io
import zipfile
from xml.sax.saxutils import escape

from django.http import HttpResponse
from django.utils import timezone

# أنماط الخلايا (فهارس cellXfs في styles.xml)
S_TEXT, S_HEAD, S_TITLE, S_CENTER, S_DATE_ROW, S_DONE, S_TODAY, S_LATE, S_UPCOMING, S_SUB = range(10)
STATUS_STYLE = {"done": S_DONE, "today": S_TODAY, "late": S_LATE, "upcoming": S_UPCOMING}

STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<fonts count="5">'
    '<font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>'
    '<font><b/><sz val="15"/><color rgb="FF0A2740"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><color rgb="FF0A2740"/><name val="Calibri"/></font>'
    '<font><sz val="10"/><color rgb="FF64748B"/><name val="Calibri"/></font>'
    '</fonts>'
    '<fills count="8">'
    '<fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FF0F7F86"/></patternFill></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFE9F8FB"/></patternFill></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFDCFCE7"/></patternFill></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFDBEAFE"/></patternFill></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFFEE2E2"/></patternFill></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFF1F5F9"/></patternFill></fill>'
    '</fills>'
    '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border>'
    '<border><left style="thin"><color rgb="FFCBD5E1"/></left><right style="thin"><color rgb="FFCBD5E1"/></right>'
    '<top style="thin"><color rgb="FFCBD5E1"/></top><bottom style="thin"><color rgb="FFCBD5E1"/></bottom><diagonal/></border>'
    '</borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="10">'
    # 0 نص
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment vertical="center" wrapText="1" readingOrder="2"/></xf>'
    # 1 رأس الجدول
    '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1" readingOrder="2"/></xf>'
    # 2 العنوان
    '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment horizontal="right" vertical="center" readingOrder="2"/></xf>'
    # 3 وسط
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center" readingOrder="2"/></xf>'
    # 4 صف اليوم
    '<xf numFmtId="0" fontId="3" fillId="3" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center" readingOrder="2"/></xf>'
    # 5-8 الحالات
    '<xf numFmtId="0" fontId="3" fillId="4" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>'
    '<xf numFmtId="0" fontId="3" fillId="5" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>'
    '<xf numFmtId="0" fontId="3" fillId="6" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>'
    '<xf numFmtId="0" fontId="3" fillId="7" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>'
    # 9 سطر فرعي
    '<xf numFmtId="0" fontId="4" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment horizontal="right" vertical="center" readingOrder="2"/></xf>'
    '</cellXfs>'
    '</styleSheet>'
)


def _col(ci):
    s = ""
    ci += 1
    while ci:
        ci, r = divmod(ci - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell(ref, value, style):
    if value is None or value == "":
        return f'<c r="{ref}" s="{style}"/>'
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f'<c r="{ref}" s="{style}"><v>{value}</v></c>'
    return (f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">'
            f'{escape(str(value))}</t></is></c>')


def _sheet(rows, widths, head_row, merges=(), heights=None):
    """rows: قائمة صفوف، كل صف قائمة (قيمة، نمط)."""
    heights = heights or {}
    ncols = len(widths)
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
           '<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>'
           f'<sheetViews><sheetView workbookViewId="0" rightToLeft="1"><pane ySplit="{head_row}" '
           f'topLeftCell="A{head_row + 1}" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
           '<cols>']
    for i, w in enumerate(widths, 1):
        out.append(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>')
    out.append("</cols><sheetData>")
    for ri, row in enumerate(rows, 1):
        ht = heights.get(ri)
        attr = f' ht="{ht}" customHeight="1"' if ht else ""
        out.append(f'<row r="{ri}"{attr}>')
        for ci, cell in enumerate(row[:ncols]):
            if cell is None:
                continue
            value, style = cell
            out.append(_cell(f"{_col(ci)}{ri}", value, style))
        out.append("</row>")
    out.append("</sheetData>")
    if head_row > 1:
        out.append(f'<autoFilter ref="A{head_row}:{_col(ncols - 1)}{max(len(rows), head_row)}"/>')
    if merges:
        out.append(f'<mergeCells count="{len(merges)}">'
                   + "".join(f'<mergeCell ref="{m}"/>' for m in merges) + "</mergeCells>")
    out.append('<pageMargins left="0.4" right="0.4" top="0.5" bottom="0.5" header="0.3" footer="0.3"/>'
               '<pageSetup paperSize="9" orientation="landscape" fitToWidth="1" fitToHeight="0"/>'
               "</worksheet>")
    return "".join(out)


def _workbook(sheets):
    """sheets: [(اسم, xml)]"""
    n = len(sheets)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                             for i in range(1, n + 1)) + "</Types>")
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                   "</Relationships>")
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                   '<sheets>'
                   + "".join(f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>'
                             for i, (name, _) in enumerate(sheets, 1))
                   + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                             for i in range(1, n + 1))
                   + f'<Relationship Id="rId{n + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                   "</Relationships>")
        z.writestr("xl/styles.xml", STYLES)
        for i, (_, xml) in enumerate(sheets, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", xml)
    return buf.getvalue()


def _schools(n):
    return f"{n} مدارس" if 3 <= n <= 10 else f"{n} مدرسة"


def _d(d):
    return d.strftime("%Y/%m/%d") if d else ""


def export_plan_xlsx(team_id, team_name, days, summary, weeks=(), week_cols=()):
    now = timezone.localtime()
    T, C = S_TEXT, S_CENTER

    # ورقة 1: الخطة التفصيلية
    heads = ["م", "التاريخ", "اليوم", "اسم المدرسة", "رمز المدرسة", "نوع المدرسة", "المديرية التعليمية",
             "الولاية", "مكان الفحص", "معلمو الصف الثاني عشر", "المعلمون حسب المادة", "المعلمون المفحوصون", "إجمالي المعلمين", "عدد الطلبة",
             "طلبة مضافون من الاستمارات", "عدد الاستمارات", "تاريخ آخر استمارة", "الحالة"]
    widths = [5, 12, 10, 34, 12, 11, 22, 14, 24, 11, 46, 12, 11, 10, 14, 11, 14, 11]
    ncol = len(heads)
    last = _col(ncol - 1)
    rows = [
        [(f"خطة الزيارات – {team_name}", S_TITLE)],
        [(f"تاريخ التصدير: {now:%Y/%m/%d %H:%M}   ·   مدارس الخطة: {summary['total']}   ·   المنجزة: "
          f"{summary['done']}   ·   المتأخرة: {len(summary['late'])}   ·   الالتزام حتى اليوم: {summary['compliance']}%",
          S_SUB)],
        [(h, S_HEAD) for h in heads],
    ]
    merges = [f"A1:{last}1", f"A2:{last}2"]
    n = 0
    for day in days:
        rows.append([(f"{day['weekday']} {_d(day['date'])}  —  {_schools(len(day['items']))}، أُنجز منها {day['done']}"
                      + f"  —  معلمو اليوم: {day.get('teachers', 0)}  —  طلبة اليوم: {day.get('students', 0)}"
                      + (f"  —  مكان الفحص: {'، '.join(day['locations'])}" if day["locations"] else ""),
                      S_DATE_ROW)] + [("", S_DATE_ROW)] * (ncol - 1))
        merges.append(f"A{len(rows)}:{last}{len(rows)}")
        for i in day["items"]:
            n += 1
            s, v, tc = i["school"], i["visit"], i.get("tcov") or {}
            rows.append([
                (n, C), (_d(day["date"]), C), (day["weekday"], C), (s.name, T), (s.code, C),
                (s.school_type or "", C), (s.directorate or "", T), (s.wilayat or "", C), (v.location or "", T),
                (i.get("teachers", 0), C), ("، ".join(f"{k} {n}" for k, n in i.get("subj_counts", [])), T),
                (tc.get("done", "") if tc.get("total") else "", C), (tc.get("total", "") or "", C),
                (i.get("students") or 0, C), (i.get("students_new") or 0, C), (i["forms"], C),
                (_d(i["last_form"]), C), (i["status_label"], STATUS_STYLE[i["status"]]),
            ])
    sheet1 = _sheet(rows, widths, head_row=3, merges=merges, heights={1: 26, 3: 32})

    # ورقة 2: ملخص الأيام
    h2 = ["التاريخ", "اليوم", "عدد المدارس", "المعلمون", "الطلبة", "المنجزة", "المتبقية", "أماكن الفحص", "المدارس (المعلمون / الطلبة)"]
    rows2 = [[(f"ملخص أيام الخطة – {team_name}", S_TITLE)], [(h, S_HEAD) for h in h2]]
    for day in days:
        rows2.append([
            (_d(day["date"]), C), (day["weekday"], C), (len(day["items"]), C), (day.get("teachers", 0), C),
            (day.get("students", 0), C), (day["done"], C),
            (len(day["items"]) - day["done"], C), ("، ".join(day["locations"]), T),
            ("، ".join(f"{i['school'].name} ({i.get('teachers', 0)} / {i.get('students', 0)})" for i in day["items"]), T),
        ])
    tot = sum(len(d["items"]) for d in days)
    dn = sum(d["done"] for d in days)
    rows2.append([("الإجمالي", S_HEAD), (f"{len(days)} أيام", S_HEAD), (tot, S_HEAD),
                  (sum(d.get("teachers", 0) for d in days), S_HEAD), (sum(d.get("students", 0) for d in days), S_HEAD),
                  (dn, S_HEAD), (tot - dn, S_HEAD), ("", S_HEAD), ("", S_HEAD)])
    sheet2 = _sheet(rows2, [12, 10, 11, 10, 10, 10, 10, 30, 80], head_row=2, merges=["A1:I1"], heights={1: 26, 2: 26})

    # ورقة 3: التقويم الأسبوعي (كل خلية: التاريخ ومدارسه ومعلموه)
    rows3 = [[(f"التقويم الأسبوعي – {team_name}", S_TITLE)], [(w, S_HEAD) for w in week_cols]]
    heights3 = {1: 26, 2: 24}
    for wk in weeks:
        line = []
        most = 1
        for c in wk["cells"]:
            d = c["day"]
            if d:
                parts = [f"{d['date']:%d/%m} — {d.get('teachers', 0)} معلمًا — {d.get('students', 0)} طالبًا"]
                if d["locations"]:
                    parts.append("📍 " + "، ".join(d["locations"]))
                parts += [f"• {i['school'].name} (👥 {i.get('teachers', 0)} · 🎓 {i.get('students', 0)})" for i in d["items"]]
                most = max(most, len(parts))
                line.append(("\n".join(parts), T))
            else:
                line.append((f"{c['date']:%d/%m}", S_SUB))
        rows3.append(line)
        heights3[len(rows3)] = 16 * most + 6
    sheet3 = _sheet(rows3, [34] * max(1, len(week_cols)), head_row=2,
                    merges=[f"A1:{_col(max(0, len(week_cols) - 1))}1"], heights=heights3)

    # ورقة 4: معلمو كل مدرسة حسب المادة
    subjects = sorted({k for d in days for i in d["items"] for k, _ in i.get("subj_counts", [])})
    h4 = ["التاريخ", "اليوم", "المدرسة", "الطلبة", "مجموع المعلمين"] + subjects
    rows4 = [[(f"معلمو الصف الثاني عشر حسب المادة – {team_name}", S_TITLE)], [(h, S_HEAD) for h in h4]]
    totals = {k: 0 for k in subjects}
    for d in days:
        for i in d["items"]:
            sc = dict(i.get("subj_counts", []))
            for k in subjects:
                totals[k] += sc.get(k, 0)
            rows4.append([(_d(d["date"]), C), (d["weekday"], C), (i["school"].name, T), (i.get("students", 0), C),
                          (i.get("teachers", 0), C)]
                         + [(sc.get(k, "") or "", C) for k in subjects])
    rows4.append([("الإجمالي", S_HEAD), ("", S_HEAD), ("", S_HEAD), (sum(d.get("students", 0) for d in days), S_HEAD),
                  (sum(d.get("teachers", 0) for d in days), S_HEAD)]
                 + [(totals[k], S_HEAD) for k in subjects])
    sheet4 = _sheet(rows4, [12, 10, 34, 9, 10] + [11] * len(subjects), head_row=2,
                    merges=[f"A1:{_col(len(h4) - 1)}1"], heights={1: 26, 2: 48})

    data = _workbook([("الخطة التفصيلية", sheet1), ("ملخص الأيام", sheet2), ("التقويم الأسبوعي", sheet3),
                      ("المعلمون حسب المادة", sheet4)])
    resp = HttpResponse(data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = (f"attachment; filename=visit_plan_team{team_id}_{now:%Y%m%d}.xlsx; "
                                   f"filename*=UTF-8''%D8%AE%D8%B7%D8%A9_%D8%A7%D9%84%D8%B2%D9%8A%D8%A7%D8%B1%D8%A7%D8%AA_"
                                   f"team{team_id}_{now:%Y%m%d}.xlsx")
    return resp
