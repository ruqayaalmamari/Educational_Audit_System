"""
تقرير نتائج فحص المدرسة: تقرير ملخص لكل مدرسة مبني على استمارات الفحص والتدقيق وكشف المعلمين وكشف الطلبة.
يُعرض في صفحة، ويُصدَّر Word وPDF، ويُرسل لبريد المدرسة (PDF مرفق) أو لممثلها عبر واتساب.
يفتحه أعضاء الفريق والمشرف العام ومدير النظام، ويرسله المقرر ورئيس الفريق والمشرف العام.
"""

import re
from collections import Counter, OrderedDict, defaultdict
from urllib.parse import quote

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import validate_email
from django.http import HttpResponse
from django.shortcuts import redirect, render

from .school_summary import (
    REASON_HEADS,
    build_summary,
    is_private_team,
    rows_for,
    school_roster_counts,
)
from .visit_plan import can_edit_plan, can_view_plan

SEMESTERS = {"first": "الأول", "second": "الثاني"}


def _pct(a, b):
    return round(a * 100 / b) if b else 0


def _team(team_id):
    from .views import TEAMS

    return next((t for t in TEAMS if t["id"] == team_id), {"id": team_id, "name": f"الفريق {team_id}", "scope": ""})


def _schools(team_id, audit_ids):
    from forms_library.models import PhysicsAudit
    from schools.models import School

    counts = Counter(PhysicsAudit.objects.filter(id__in=audit_ids).values_list("school_id", flat=True))
    schools = list(School.objects.filter(team=team_id).order_by("name"))
    for s in schools:
        s.forms = counts.get(s.id, 0)
    return schools


def _notes(audits, keyfn, names):
    """أبرز الملاحظات لكل مادة: كل ملاحظة مختلفة مع عدد الاستمارات التي وردت فيها."""
    from forms_library.subject_forms import get_audit_notes

    by_subject = OrderedDict()
    for a in audits:
        try:
            raw = get_audit_notes(a)
        except Exception:
            continue
        lines = set()
        for n in raw:
            for line in re.split(r"[\r\n]+", n or ""):
                line = " ".join(line.split()).strip(" -–•.")
                if len(line) > 2:
                    lines.add(line)
        if not lines:
            continue
        key = keyfn(a.subject)
        c = by_subject.setdefault(key, Counter())
        for line in lines:
            c[line] += 1
    out = []
    for key, c in by_subject.items():
        out.append({
            "subject": names.get(key, key),
            "items": [{"text": t, "n": n} for t, n in c.most_common(6)],
            "more": max(0, len(c) - 6),
        })
    out.sort(key=lambda g: g["subject"])
    return out


RECOMMENDATIONS = [
    "التحقق من دقة نقل الدرجات من أدوات التقويم إلى سجل درجات المعلم بمراجعة ثنائية قبل الاعتماد.",
    "مطابقة الدرجات المرصودة في البوابة التعليمية مع سجل المعلم قبل إغلاق الرصد.",
    "التزام المعلمين بمفاتيح التصحيح وسلالم التقدير المعتمدة، وتفعيل التصحيح المشترك بين معلمي المادة.",
    "تدقيق عمليات جمع الدرجات في الأدوات وفي السجل، ويُفضَّل الجمع الآلي في السجل الإلكتروني.",
    "مراجعة ضوابط جبر الدرجات لكل أداة وفق وثيقة التقويم.",
    "حفظ أدلة أعمال الطلبة (الأدوات المصححة) وتنظيمها لكل شعبة بما يتيح الرجوع إليها عند الفحص.",
]


def _num(v):
    if v is None:
        return ""
    t = format(v, "f")
    return t.rstrip("0").rstrip(".") if "." in t else t


def _roster_key(r, keys, private):
    key = r.family
    if private and "ثنائ" in (r.subject or ""):
        for cand in (f"{key}_bilingual", key.split("_")[0] + "_bilingual"):
            if cand in keys:
                return cand
    return key


def _teacher_details(school, audits, adjustments, rows_def, keyfn, private):
    """لكل مادة: معلموها المفحوصون (الشعب، الفاحص، الطلبة المعدلة درجاتهم، الملاحظات) ومن لم يُفحص بعد."""
    from forms_library.subject_forms import get_audit_notes, get_subject_tools
    from members.models import MemberAccess
    from schools.models import TeacherRoster
    from schools.roster import norm_file

    from .school_summary import _reason_indexer

    names = dict(rows_def)
    keys = set(names)
    roster = defaultdict(list)
    for r in TeacherRoster.objects.filter(school=school, reserve=False, excluded=False).exclude(family=""):
        k = _roster_key(r, keys, private)
        if k in keys:
            roster[k].append(r)
    examiners = dict(
        MemberAccess.objects.filter(user_id__in={a.examiner_id for a in audits if a.examiner_id})
        .values_list("user_id", "member__name")
    )
    index = _reason_indexer()
    adj_by_audit = defaultdict(list)
    for adj in adjustments:
        i = index(adj)
        reason = REASON_HEADS[i] if i is not None else ((adj.custom_adjustment_reason or "").strip() or (adj.adjustment_reason or "").strip() or "سبب آخر")
        adj_by_audit[adj.audit_id].append({
            "student": (adj.student_name or "").strip(), "seat": (adj.seat_number or "").strip(),
            "before": _num(adj.grade_before), "after": _num(adj.grade_after),
            "tool": (adj.assessment_tool or "").strip(), "reason": reason,
        })

    groups = OrderedDict((k, {"key": k, "name": n, "teachers": [], "pending": []}) for k, n in rows_def)
    audited_files = defaultdict(set)
    for a in sorted(audits, key=lambda a: (a.teacher_name or "")):
        k = keyfn(a.subject)
        if k not in groups:
            continue
        f = norm_file(a.teacher_file_number)
        audited_files[k].add(f)
        match = next((r for r in roster.get(k, []) if norm_file(r.file_number) == f), None)
        tools = get_subject_tools(a.subject)
        notes = []
        try:
            for i, n in enumerate(get_audit_notes(a)):
                lines = [" ".join(x.split()) for x in re.split(r"[\r\n]+", n or "") if x.strip()]
                if lines:
                    tool = tools[i][0] if i < len(tools) and tools[i] else ""
                    sep = "; " if re.match(r"^[\x00-\x7f]+$", "".join(lines)) else "؛ "
                    notes.append({"tool": tool, "text": sep.join(lines)})
        except Exception:
            pass
        groups[k]["teachers"].append({
            "name": (a.teacher_name or "").strip() or "—",
            "sections": (match.section_names if match and match.section_names else (str(match.sections) if match and match.sections else "")),
            "examiner": examiners.get(a.examiner_id, ""),
            "approved": bool(a.approved_at),
            "adjustments": adj_by_audit.get(a.pk, []),
            "notes": notes,
        })
    for k, lst in roster.items():
        for r in sorted(lst, key=lambda r: r.name):
            if norm_file(r.file_number) not in audited_files[k]:
                groups[k]["pending"].append(r.name)
    return [g for g in groups.values() if g["teachers"] or g["pending"]]


def report_data(request, team_id):
    """بيانات التقرير للمدرسة المختارة (أو أول مدرسة لها استمارات)."""
    from forms_library.models import PhysicsAudit, PhysicsGradeAdjustment
    from members.models import TeamMember
    from schools.models import SchoolVisit, SchoolYearInfo, Student

    from .views import _grade_report_data

    data = _grade_report_data(request, team_id)
    year, semester = data["academic_year"], data["semester"]
    schools = _schools(team_id, data["audit_ids"])
    with_forms = [s for s in schools if s.forms]
    sid = request.GET.get("school") or request.POST.get("school") or ""
    school = next((s for s in schools if str(s.id) == str(sid)), None) or (with_forms[0] if with_forms else None)

    ctx = {
        "team": _team(team_id),
        "team_id": team_id,
        "academic_year": year,
        "semester": semester,
        "semester_name": SEMESTERS.get(semester, semester),
        "years": data.get("years") or [year],
        "schools": schools,
        "with_forms": len(with_forms),
        "school": school,
    }
    if school is None:
        return ctx

    ctx["audit_ids"] = data["audit_ids"]
    audits = list(PhysicsAudit.objects.filter(id__in=data["audit_ids"], school=school))
    adjustments = list(PhysicsGradeAdjustment.objects.filter(audit__in=audits))
    info = SchoolYearInfo.objects.filter(school=school, academic_year=year).first()
    ov = (info.sheets_override or {}) if info else {}
    rows_def, keyfn = rows_for(team_id)
    roster = school_roster_counts(school, rows_def, private=is_private_team(team_id))
    rows, totals = build_summary(audits, adjustments, ov.get(semester) or {}, rows_def, keyfn, roster, ov.get("_teachers") or {})
    rows = [r for r in rows if r["teachers"] or r["forms"]]
    audited = sum(r["audited"] for r in rows)
    for r in rows:
        r["cover"] = _pct(r["audited"], r["teachers"]) if r["teachers"] else (100 if r["audited"] else 0)

    students_db = Student.objects.filter(school=school).count()
    students = info.students_count if info and info.students_count is not None else (students_db or None)

    adjusted = totals["adjusted"]
    reasons = [{"name": h, "n": n, "pct": _pct(n, adjusted)} for h, n in zip(REASON_HEADS, totals["reasons"])]
    if totals["other"]:
        reasons.append({"name": "أسباب أخرى", "n": totals["other"], "pct": _pct(totals["other"], adjusted)})
    top_reasons = [r for r in sorted(reasons, key=lambda r: -r["n"]) if r["n"]][:2]

    details = _teacher_details(school, audits, adjustments, rows_def, keyfn, is_private_team(team_id))
    visit = SchoolVisit.objects.filter(school=school).first()
    members = list(TeamMember.objects.filter(team=team_id, role__in=["leader", "secretary"]).order_by("list_order", "id"))

    teachers_total = totals["teachers"]
    # المعلمون المفحوصون بالحساب نفسه في صفحة «معلمو مدارس الفريق» وبطاقة الفريق
    from schools.roster import coverage_by_school

    cov = coverage_by_school(team_id).get(school.id)
    if cov and cov["total"] == teachers_total:
        audited = cov["done"]
    cover = _pct(audited, teachers_total) if teachers_total else None
    notes_forms = totals["notes"]
    no_adj = [r["name"] for r in rows if r["forms"] and not r["adjusted"]]
    most_adj = sorted([r for r in rows if r["adjusted"]], key=lambda r: -r["adjusted"])[:3]

    # الخلاصة: جمل قصيرة تلخص النتائج
    summary = []
    if teachers_total:
        summary.append(f"فُحصت أعمال {audited} من أصل {teachers_total} معلمًا في كشف المدرسة، بنسبة تغطية {cover}%.")
    else:
        summary.append(f"فُحصت أعمال {audited} معلمًا عبر {len(audits)} استمارة.")
    if adjusted:
        s = f"بلغ عدد الدرجات المعدلة {adjusted} درجة"
        if top_reasons:
            s += "، وأكثر أسباب التعديل: " + "، ثم ".join(f"«{r['name']}» ({r['n']})" for r in top_reasons)
        summary.append(s + ".")
        if most_adj:
            summary.append("أكثر المواد تعديلًا للدرجات: " + "، ".join(f"{r['name']} ({r['adjusted']})" for r in most_adj) + ".")
    else:
        summary.append("لم تُسجَّل أي درجة معدلة في الاستمارات المحفوظة.")
    if no_adj and adjusted:
        summary.append("مواد خلت استماراتها من أي تعديل: " + "، ".join(no_adj) + ".")
    if notes_forms:
        summary.append(f"تضمنت {notes_forms} من {len(audits)} استمارة ملاحظات تحتاج إلى تطوير (تفاصيلها أدناه).")

    ctx.update({
        "rows": rows,
        "totals": totals,
        "audited": audited,
        "forms": len(audits),
        "cover": cover,
        "students": students,
        "reasons": reasons,
        "notes": _notes(audits, keyfn, dict(rows_def)),
        "details": [g for g in details if g["teachers"]],
        "pending_only": [g for g in details if not g["teachers"]],
        "recommendations": [RECOMMENDATIONS[i] for i, n in enumerate(totals["reasons"]) if n]
        + (["متابعة الملاحظات الفنية الواردة على أدوات التقويم ومعالجتها مع المعلمين المعنيين."] if notes_forms else []),
        "summary": summary,
        "visit": visit,
        "annexes": sorted([a for a in audits if a.approved_at], key=lambda a: (a.get_subject_display(), a.teacher_name or "")),
        "pending_forms": sum(1 for a in audits if not a.approved_at),
        "leaders": [m.name for m in members if m.role == "leader"],
        "secretaries": [m.name for m in members if m.role == "secretary"],
    })
    return ctx


# ---------------------------------------------------------------- Word / PDF

def _rtl(paragraph, size=11, bold=False, color=None, align="right", before=0, after=2):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    # فقرة عربية (bidi): البداية من اليمين هي الافتراضي، فلا يُكتب لها محاذاة؛
    # لأن Word يعكس «right» في الفقرات العربية فيظهر النص من اليسار.
    if align == "center":
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    else:
        paragraph.alignment = None
    paragraph.paragraph_format.space_before = Pt(before)
    paragraph.paragraph_format.space_after = Pt(after)
    paragraph.paragraph_format.line_spacing = 1.0
    ppr = paragraph._p.get_or_add_pPr()
    if ppr.find(qn("w:bidi")) is None:
        bidi = OxmlElement("w:bidi")
        nxt = next((ppr.find(qn(t)) for t in ("w:adjustRightInd", "w:snapToGrid", "w:spacing", "w:ind", "w:jc") if ppr.find(qn(t)) is not None), None)
        if nxt is not None:
            nxt.addprevious(bidi)
        else:
            ppr.append(bidi)
    for run in paragraph.runs:
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.name = "Sakkal Majalla"
        if color:
            run.font.color.rgb = RGBColor.from_string(color)
        rpr = run._r.get_or_add_rPr()
        rpr.get_or_add_rFonts().set(qn("w:cs"), "Sakkal Majalla")
        if bold:
            rpr.get_or_add_bCs()
        rpr.get_or_add_rtl()
        sz = rpr.find(qn("w:sz"))
        if sz is not None and rpr.find(qn("w:szCs")) is None:
            szcs = OxmlElement("w:szCs")
            szcs.set(qn("w:val"), str(int(size * 2)))
            sz.addnext(szcs)
    return paragraph


def _shade(cell, fill):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    cell._tc.get_or_add_tcPr().append(shd)


def _h(doc, text):
    """عنوان قسم في التقرير."""
    p = _rtl(doc.add_paragraph(text), 13, True, "0A2740", before=10, after=4)
    p.paragraph_format.keep_with_next = True
    return p


def _table(doc, head, body, widths, head_fill="0F7F86", first_bold=True, right_cols=(0,)):
    from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm

    t = doc.add_table(rows=1, cols=len(head))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    tblpr = t._tbl.tblPr
    tblpr.get_or_add_bidiVisual()
    for i, h in enumerate(head):
        c = t.rows[0].cells[i]
        c.text = str(h)
        _rtl(c.paragraphs[0], 9.5, True, "FFFFFF", "center")
        _shade(c, head_fill)
    for ri, row in enumerate(body):
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = "" if v is None else str(v)
            _rtl(cells[i].paragraphs[0], 10, first_bold and i == 0, None, "right" if i in right_cols else "center")
            if ri % 2:
                _shade(cells[i], "F1F5F9")
    # عرض الأعمدة: تخطيط ثابت مع شبكة الأعمدة (يحترمه Word وLibreOffice)
    t.autofit = False
    tblpr.get_or_add_tblLayout().set(qn("w:type"), "fixed")
    grid = t._tbl.tblGrid
    for i, gc in enumerate(grid.findall(qn("w:gridCol"))):
        gc.set(qn("w:w"), str(int(widths[i] * 567)))
    for i, w in enumerate(widths):
        t.columns[i].width = Cm(w)
    for row in t.rows:
        for i, w in enumerate(widths):
            row.cells[i].width = Cm(w)
            row.cells[i].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    # رأس الجدول يتكرر في كل صفحة
    trpr = t.rows[0]._tr.get_or_add_trPr()
    hdr = OxmlElement("w:tblHeader")
    trpr.append(hdr)
    return t


def build_report_docx(ctx):
    """ملف Word للتقرير (RTL، صفحة A4 عمودية)."""
    import os

    from django.conf import settings
    from docx import Document
    from docx.shared import Cm

    from django.utils import timezone

    from .years import ar_year

    school = ctx["school"]
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(1.8)
    sec.top_margin, sec.bottom_margin = Cm(1.4), Cm(1.4)

    # الشعاران: التقويم التربوي على اليمين ورؤية عُمان 2040 على اليسار
    img = os.path.join(settings.BASE_DIR, "dashboard", "static", "img")
    head = doc.add_table(rows=1, cols=2)
    head._tbl.tblPr.get_or_add_bidiVisual()
    for cell, name, h, align in ((head.rows[0].cells[0], "directorate_logo.png", 1.9, "right"),
                                 (head.rows[0].cells[1], "oman_vision_2040.png", 2.1, "left")):
        path = os.path.join(img, name)
        if os.path.isfile(path):
            p = cell.paragraphs[0]
            p.add_run().add_picture(path, height=Cm(h))
            _rtl(p, align="right")
            if align == "left":  # في الفقرة العربية يضع Word محاذاة «right» عند اليسار
                from docx.enum.text import WD_ALIGN_PARAGRAPH

                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    for cell in head.rows[0].cells:
        cell.width = Cm(8.7)
    _rtl(doc.add_paragraph("المديرية العامة للتقويم التربوي – قسم الدراسات التطويرية للتقويم التربوي"), 11, False, "475569", "center")
    _rtl(doc.add_paragraph("تقرير نتائج الفحص والتدقيق النهائي للمدرسة"), 18, True, "0A2740", "center")
    _rtl(doc.add_paragraph(f"{school.name}"), 15, True, "0F7F86", "center")
    _rtl(doc.add_paragraph(
        f"{ctx['team']['name']} · العام الدراسي {ar_year(ctx['academic_year'])} · الفصل الدراسي {ctx['semester_name']}"
    ), 11, False, "64748B", "center")

    info = [
        ("رمز المدرسة", school.code or "—"),
        ("الولاية", school.wilayat or "—"),
        ("نوع المدرسة", school.school_type or "—"),
        ("تاريخ الزيارة", ctx["visit"].visit_date.strftime("%Y/%m/%d") if ctx.get("visit") else "—"),
    ]
    _table(doc, [k for k, _ in info], [[v for _, v in info]], [4.3] * 4, "0A2740", first_bold=False)

    _h(doc, "أولًا: مؤشرات عامة")
    kpis = [
        ("عدد الطلبة", ctx["students"] if ctx["students"] is not None else "—"),
        ("المعلمون في كشف المدرسة", ctx["totals"]["teachers"] or "—"),
        ("المعلمون المفحوصون", ctx["audited"]),
        ("نسبة التغطية", f"{ctx['cover']}%" if ctx["cover"] is not None else "—"),
        ("الاستمارات", ctx["forms"]),
        ("الدرجات المعدلة", ctx["totals"]["adjusted"]),
        ("استمارات بملاحظات", ctx["totals"]["notes"]),
    ]
    _table(doc, [k for k, _ in kpis], [[v for _, v in kpis]], [2.45] * 7, first_bold=False)

    _h(doc, "الخلاصة")
    for s in ctx["summary"]:
        _rtl(doc.add_paragraph("• " + s), 11.5, after=3)

    _h(doc, "ثانيًا: النتائج حسب المادة")
    body = [[r["name"], r["teachers"] or "—", r["audited"], r["forms"], r["adjusted"], r["notes"]] for r in ctx["rows"]]
    t = ctx["totals"]
    body.append(["المجموع", t["teachers"] or "—", ctx["audited"], ctx["forms"], t["adjusted"], t["notes"]])
    _table(doc, ["المادة", "المعلمون", "المفحوصون", "الاستمارات", "الدرجات المعدلة", "استمارات بملاحظات"],
           body, [5.4, 2.1, 2.2, 2.2, 2.6, 2.9])

    _h(doc, "ثالثًا: تفاصيل المعلمين حسب المادة")
    if ctx["details"] or ctx["pending_only"]:
        body = []
        for g in ctx["details"]:
            for i, tch in enumerate(g["teachers"]):
                who = tch["name"] + (f"\nالفاحص: {tch['examiner']}" if tch["examiner"] else "") + ("" if tch["approved"] else "\n(لم تُعتمد الاستمارة بعد)")
                adj = "\n".join(
                    f"{x['student']}{' (' + x['seat'] + ')' if x['seat'] else ''}: من {x['before']} إلى {x['after']}"
                    f"{' · ' + x['tool'] if x['tool'] else ''} – {x['reason']}" for x in tch["adjustments"]
                ) or "لا توجد تعديلات"
                notes = "\n".join((f"{n['tool']}: " if n["tool"] else "") + n["text"] for n in tch["notes"]) or "لا توجد ملاحظات"
                body.append([g["name"] if i == 0 else "", who, tch["sections"] or "—", adj, notes])
        if body:
            _table(doc, ["المادة", "المعلم", "الشعب", "الطلبة المعدلة درجاتهم", "الملاحظات على أدوات التقويم"],
                   body, [2.5, 3.3, 1.8, 4.9, 4.9], right_cols=(0, 1, 3, 4))
        pend = [[g["name"], "، ".join(g["pending"])] for g in ctx["details"] + ctx["pending_only"] if g["pending"]]
        if pend:
            _rtl(doc.add_paragraph("معلمون لم تُفحص أعمالهم بعد:"), 11.5, True, "92400E", before=8, after=3).paragraph_format.keep_with_next = True
            _table(doc, ["المادة", "المعلمون"], pend, [4.6, 12.8], head_fill="B45309", right_cols=(0, 1))
    else:
        _rtl(doc.add_paragraph("لا توجد بيانات للمعلمين."), 11)

    _h(doc, "رابعًا: أسباب تعديل الدرجات")
    if t["adjusted"]:
        _table(doc, ["السبب", "عدد الحالات", "النسبة"],
               [[r["name"], r["n"], f"{r['pct']}%"] for r in ctx["reasons"]], [9.6, 3.3, 3.3])
    else:
        _rtl(doc.add_paragraph("لا توجد درجات معدلة."), 11)

    _h(doc, "خامسًا: التوصيات")
    for r in ctx["recommendations"] or ["لا توجد توصيات خاصة؛ لم تُسجَّل تعديلات أو ملاحظات على الاستمارات المحفوظة."]:
        _rtl(doc.add_paragraph("• " + r), 11.5, after=3)

    if ctx.get("annexes"):
        _h(doc, "ملاحق التقرير: استمارات الفحص والتدقيق المعتمدة")
        _table(doc, ["الملحق", "المادة", "المعلم", "تاريخ الاعتماد"],
               [[f"ملحق {i}", a.get_subject_display(), a.teacher_name or "—",
                 timezone.localtime(a.approved_at).strftime("%Y/%m/%d")] for i, a in enumerate(ctx["annexes"], 1)],
               [2.4, 5.6, 6.6, 2.8], right_cols=(1, 2))

    _rtl(doc.add_paragraph(""), after=14)
    sign = doc.add_table(rows=1, cols=2)
    sign._tbl.tblPr.get_or_add_bidiVisual()
    sign.rows[0].cells[0].text = "المقرر: " + (" / ".join(ctx.get("secretaries") or []) or "................")
    sign.rows[0].cells[1].text = "رئيس الفريق: " + (" / ".join(ctx.get("leaders") or []) or "................")
    for c in sign.rows[0].cells:
        _rtl(c.paragraphs[0], 11, True)
    _rtl(doc.add_paragraph("تاريخ إصدار التقرير: " + timezone.localdate().strftime("%Y/%m/%d")), 10, False, "64748B")
    return doc


def report_pdf_bytes(ctx):
    """ملف PDF للتقرير، تليه الاستمارات المعتمدة ملاحقَ (كل ملحق بصفحاته واتجاهه).
    يعيد (المحتوى، عدد الملاحق المضافة)."""
    import os
    import tempfile

    from forms_library.views import build_audit_document, convert_many_to_pdf

    annexes = ctx.get("annexes") or []
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError:  # بدون مكتبة الدمج يُرسل التقرير وحده
        PdfReader = PdfWriter = None
        annexes = []
    with tempfile.TemporaryDirectory() as d:
        pairs = [(os.path.join(d, "report.docx"), os.path.join(d, "report.pdf"))]
        build_report_docx(ctx).save(pairs[0][0])
        for i, a in enumerate(annexes, 1):
            w = os.path.join(d, f"annex_{i}.docx")
            build_audit_document(a).save(w)
            pairs.append((w, os.path.join(d, f"annex_{i}.pdf")))
        convert_many_to_pdf(pairs)
        if not annexes:
            with open(pairs[0][1], "rb") as f:
                return f.read(), 0
        out = PdfWriter()
        for i, (_w, p) in enumerate(pairs):
            reader = PdfReader(p)
            start = len(out.pages)
            for page in reader.pages:
                out.add_page(page)
            title = "التقرير" if i == 0 else f"ملحق {i}: {annexes[i - 1].get_subject_display()} – {annexes[i - 1].teacher_name or ''}"
            out.add_outline_item(title, start)
        import io

        buf = io.BytesIO()
        out.write(buf)
        return buf.getvalue(), len(annexes)


def report_docx_download(ctx):
    """Word: ملف التقرير وحده، أو ملف مضغوط فيه التقرير ومجلد الملاحق (استمارة Word لكل ملحق)."""
    import io
    import zipfile

    from forms_library.views import build_audit_document

    rep = io.BytesIO()
    build_report_docx(ctx).save(rep)
    annexes = ctx.get("annexes") or []
    if not annexes:
        return rep.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document", _filename(ctx, "docx")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(_filename(ctx, "docx"), rep.getvalue())
        for i, a in enumerate(annexes, 1):
            name = re.sub(r'[\\/:*?"<>|]+', " ", f"ملحق {i} – {a.get_subject_display()} – {a.teacher_name or ''}").strip()
            d = io.BytesIO()
            build_audit_document(a).save(d)
            z.writestr(f"الملاحق/{name}.docx", d.getvalue())
    return buf.getvalue(), "application/zip", _filename(ctx, "zip")


def _filename(ctx, ext):
    name = re.sub(r'[\\/:*?"<>|]+', " ", f"تقرير نتائج الفحص – {ctx['school'].name}").strip()
    return f"{name}.{ext}"


def _attachment(resp, filename):
    resp["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(filename)}"
    return resp


def school_message(ctx):
    from .years import ar_year

    t = ctx["totals"]
    lines = [
        "السلام عليكم ورحمة الله وبركاته،",
        f"تحية طيبة، نرفق لكم تقرير نتائج الفحص والتدقيق النهائي لمدرستكم «{ctx['school'].name}» "
        f"للعام الدراسي {ar_year(ctx['academic_year'])} – الفصل الدراسي {ctx['semester_name']}.",
        "",
        f"• المعلمون المفحوصون: {ctx['audited']}" + (f" من {t['teachers']} ({ctx['cover']}%)" if t["teachers"] else ""),
        f"• الاستمارات: {ctx['forms']}",
        f"• الدرجات المعدلة: {t['adjusted']}",
        f"• استمارات تضمنت ملاحظات تحتاج إلى تطوير: {t['notes']}",
    ] + ([f"• ملاحق التقرير: استمارات الفحص والتدقيق المعتمدة ({len(ctx['annexes'])})"] if ctx.get("annexes") else []) + [
        "",
        "مع خالص الشكر والتقدير،",
        f"فريق الفحص والتدقيق – {ctx['team']['name']} – المديرية العامة للتقويم التربوي",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- الصفحة

@login_required(login_url="/login/")
def school_report(request, team_id):
    if not can_view_plan(request.user, team_id):
        raise PermissionDenied("تقارير المدارس لأعضاء الفريق والمشرف العام")
    can_send = can_edit_plan(request.user, team_id)
    ctx = report_data(request, team_id)
    school = ctx["school"]
    fmt = request.GET.get("export")

    if school is not None and fmt == "docx":
        import io

        data, ctype, fname = report_docx_download(ctx)
        return _attachment(HttpResponse(data, content_type=ctype), fname)
    if school is not None and fmt == "pdf":
        try:
            pdf, _n = report_pdf_bytes(ctx)
        except Exception as e:  # noqa: BLE001
            messages.error(request, f"تعذر إنشاء ملف PDF (يتطلب برنامج Microsoft Word على جهاز الخادم): {e}")
            return redirect(request.path + "?" + _qs(request, school))
        resp = HttpResponse(pdf, content_type="application/pdf")
        if request.GET.get("inline"):
            resp["Content-Disposition"] = f"inline; filename*=UTF-8''{quote(_filename(ctx, 'pdf'))}"
            return resp
        return _attachment(resp, _filename(ctx, "pdf"))

    if request.method == "POST" and school is not None:
        if not can_send:
            raise PermissionDenied("إرسال التقرير للمقرر ورئيس الفريق والمشرف العام")
        return _send_email(request, ctx)

    reps = []
    if school is not None:
        from schools.models import SchoolRepresentative

        from .school_send import email_configured, wa_number

        for r in SchoolRepresentative.objects.filter(school=school).order_by("order", "id"):
            num = wa_number(r.phone)
            if num:
                reps.append({"name": r.name, "job": r.job_title, "phone": r.phone, "wa": num})
        ctx["email_ready"] = email_configured()
        ctx["wa_text"] = quote(school_message(ctx))
    ctx.update({
        "reps": reps,
        "can_send": can_send,
        "page_title": "تقرير نتائج فحص المدرسة",
        "qs": _qs(request, school) if school else "",
        "reason_max": max([r["n"] for r in ctx.get("reasons", [])] or [0]),
    })
    return render(request, "dashboard/school_report.html", ctx)


def _qs(request, school):
    from urllib.parse import urlencode

    q = {"school": school.id}
    for k in ("year", "semester"):
        if request.GET.get(k) or request.POST.get(k):
            q[k] = request.GET.get(k) or request.POST.get(k)
    return urlencode(q)


def _send_email(request, ctx):
    from django.core.mail import EmailMessage

    from .school_send import email_configured

    school = ctx["school"]
    back = request.path + "?" + _qs(request, school)
    email = (request.POST.get("email") or "").strip()
    try:
        validate_email(email)
    except ValidationError:
        messages.error(request, "اكتب بريدًا إلكترونيًا صحيحًا للمدرسة.")
        return redirect(back)
    if request.POST.get("save_email") and school.email != email:
        school.email = email
        school.save(update_fields=["email"])
    if not email_configured():
        messages.error(request, "البريد الصادر غير مفعّل في النظام بعد (ملف email_settings.json). حُفظ بريد المدرسة، ويمكنك الإرسال عبر واتساب.")
        return redirect(back)
    try:
        pdf, n_annex = report_pdf_bytes(ctx)
    except Exception as e:  # noqa: BLE001
        messages.error(request, f"تعذر إنشاء ملف PDF للتقرير: {e}")
        return redirect(back)
    msg = EmailMessage(f"تقرير نتائج الفحص والتدقيق النهائي – {school.name}", school_message(ctx), None, [email])
    if request.user.email:
        msg.reply_to = [request.user.email]
    msg.attach(_filename(ctx, "pdf"), pdf, "application/pdf")
    try:
        msg.send(fail_silently=False)
    except Exception as e:  # noqa: BLE001
        messages.error(request, f"تعذر إرسال البريد: {e}")
        return redirect(back)
    try:
        from .audit import log_action

        log_action("update", target_type="إرسال تقرير مدرسة", target_id=school.pk,
                   description=f"إرسال تقرير نتائج الفحص إلى {email}: {school.name}", team=ctx["team_id"])
    except Exception:
        pass
    messages.success(request, f"✔ أُرسل تقرير «{school.name}»" + (f" مع {n_annex} ملحقًا (استمارات الفحص المعتمدة)" if n_annex else "")
                     + f" إلى بريد المدرسة {email}.")
    return redirect(back)
