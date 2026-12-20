"""
سجل درجات التقويم المستمر للصف الثاني عشر (مُصدَّر من البوابة التعليمية: Excel أو CSV).

- يُستورد من صفحة «الحاصلون على درجة (صفر)»؛ الملف كبير (مئات الآلاف من الصفوف)،
  لذلك يُقرأ بالبث (دون تحميله كاملًا في الذاكرة) ويُعالَج في الخلفية مع شريط تقدم.
- يُخزَّن لكل مدرسة موجودة في النظام (بالرمز)، ويحل محل السجل السابق لنفس العام والفصل.
- يُستخرج منه الحاصلون على درجة صفر فعلًا (الدرجة 0، وليست فارغة أو NULL).
- يُعرض في استمارة الفحص (زر «السجل»): طلبة المدرسة في المادة مرتبين تصاعديًا بالدرجة،
  ويمكن للفاحص اختيار عينة منهم ونقلها إلى جدول حالات تعديل الدرجات.
"""

import csv
import io
import json
import os
import re
import tempfile
import threading
import time
import zipfile
from decimal import Decimal, InvalidOperation
from xml.etree.ElementTree import iterparse

from django.conf import settings

from .zero_grades import ARABIC_DIGITS, normalize

# أعمدة ملف البوابة (بالإنجليزية) أو ما يقابلها بالعربية
COLUMNS = {
    "school_code": ("schoolcode", "school code", "رمز المدرسه", "رمز المدرسة"),
    "school_name": ("arschoolname", "schoolname", "اسم المدرسه", "اسم المدرسة", "المدرسه"),
    "student_id": ("studentid", "student id", "رقم الطالب", "رقم الجلوس"),
    "serial_no": ("studentserialno", "serialno", "الرقم التسلسلي", "الرقم المدني"),
    "student_name": ("studentname", "student name", "اسم الطالب"),
    "section": ("class", "الشعبه", "الشعبة", "الفصل"),
    "subject": ("optionalsubjectname", "subjectname", "subject", "المادة", "الماده"),
    "mark": ("marksobtained", "marks", "mark", "الدرجه", "الدرجة"),
    "absent": ("isabsent", "absent", "غائب", "الغياب"),
    "edu_system": ("edusysname", "النظام", "المسار"),
    "action": ("actionname", "الاجراء", "الإجراء"),
    "exam_type": ("examtype", "نوع التقويم", "نوع الاختبار"),
    "approved": ("approved", "معتمد", "الاعتماد"),
}
REQUIRED = ("school_code", "student_id", "student_name", "subject", "mark")
NULLS = {"", "null", "none", "nan", "-", "—"}


def detect(header):
    norm = [normalize(h).replace(" ", "") for h in header]
    cols = {}
    for field, keys in COLUMNS.items():
        for k in keys:
            kk = normalize(k).replace(" ", "")
            hit = next((i for i, t in enumerate(norm) if t == kk and i not in cols.values()), None)
            if hit is not None:
                cols[field] = hit
                break
    return cols


def is_register(header):
    """هل صف العناوين لملف سجل درجات البوابة؟"""
    cols = detect(header)
    return all(f in cols for f in REQUIRED)


# ------------------------------------------------------------------ قراءة الملفات بالبث

_M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _col(ref):
    n = 0
    for ch in ref:
        if "A" <= ch <= "Z":
            n = n * 26 + ord(ch) - 64
        else:
            break
    return n - 1


def iter_xlsx(path):
    """صفوف الورقة الأولى (قوائم نصوص) دون تحميل الملف في الذاكرة."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            with z.open("xl/sharedStrings.xml") as f:
                buf = []
                for ev, el in iterparse(f, events=("end",)):
                    if el.tag == _M + "t":
                        buf.append(el.text or "")
                    elif el.tag == _M + "si":
                        shared.append("".join(buf))
                        buf = []
                        el.clear()
        sheet = "xl/worksheets/sheet1.xml"
        if sheet not in names:
            sheet = next(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        with z.open(sheet) as f:
            row, ctype, val, ref = {}, None, None, None
            for ev, el in iterparse(f, events=("start", "end")):
                tag = el.tag
                if ev == "start":
                    if tag == _M + "c":
                        ref, ctype, val = el.get("r") or "", el.get("t"), None
                    continue
                if tag == _M + "v":
                    val = el.text
                elif tag == _M + "t" and ctype == "inlineStr":
                    val = el.text
                elif tag == _M + "c":
                    if val is not None:
                        if ctype == "s":
                            try:
                                val = shared[int(val)]
                            except (ValueError, IndexError):
                                val = ""
                        row[_col(ref) if ref else len(row)] = val
                elif tag == _M + "row":
                    width = max(row) + 1 if row else 0
                    yield [row.get(i, "") for i in range(width)]
                    row = {}
                    el.clear()


def iter_csv(path):
    with open(path, "rb") as f:
        head = f.read(4096)
    for enc in ("utf-8-sig", "cp1256", "utf-16"):
        try:
            head.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        enc = "utf-8-sig"
    try:
        dialect = csv.Sniffer().sniff(head.decode(enc, "ignore"), delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    with open(path, encoding=enc, errors="replace", newline="") as f:
        yield from csv.reader(f, dialect)


def iter_rows(path):
    return iter_csv(path) if path.lower().endswith((".csv", ".txt")) else iter_xlsx(path)


def file_header(path):
    """صف العناوين (أول صف غير فارغ) للتعرف على نوع الملف."""
    for i, row in enumerate(iter_rows(path)):
        if any(str(c).strip() for c in row):
            return row
        if i > 10:
            break
    return []


# ------------------------------------------------------------------ تحويل القيم

def _txt(v):
    t = str(v if v is not None else "").strip()
    if re.fullmatch(r"-?\d+\.0+", t):
        t = t.split(".")[0]
    return "" if t.lower() in NULLS else t.translate(ARABIC_DIGITS)


def _mark(v):
    t = _txt(v)
    if not t:
        return None
    try:
        d = Decimal(t.replace("٫", ".").replace(",", "."))
    except InvalidOperation:
        return None
    return d if d.is_finite() and Decimal(0) <= d < Decimal(10000) else None


def bilingual_flag(edu):
    return "ثنائي" in (edu or "")


# ------------------------------------------------------------------ حالة الاستيراد (ملف JSON)

def _status_path():
    root = getattr(settings, "MEDIA_ROOT", None) or tempfile.gettempdir()
    os.makedirs(root, exist_ok=True)
    return os.path.join(str(root), "marks_import_status.json")


def read_status():
    try:
        with open(_status_path(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _write_status(**kw):
    st = read_status()
    st.update(kw)
    st["updated"] = time.time()
    tmp = _status_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)
    os.replace(tmp, _status_path())


def import_running():
    st = read_status()
    return st.get("state") == "running" and time.time() - st.get("updated", 0) < 300


# ------------------------------------------------------------------ الاستيراد

def run_import(path, academic_year, semester, team_id, user_id, filename, size_hint=0):
    """يُشغَّل في خيط خلفي: يقرأ الملف، يستبدل سجل المدارس الموجودة، ثم يستخرج الحاصلين على صفر للفريق."""
    from django.db import close_old_connections

    from schools.models import School
    from schools.roster import family_for_subject

    from .models import StudentMark

    close_old_connections()
    try:
        _write_status(state="running", step="قراءة الملف…", rows=0, stored=0, file=filename,
                      team=team_id, year=academic_year, semester=semester, error="", started=time.time())
        schools = {str(c).strip().lstrip("0"): sid for sid, c in School.objects.values_list("id", "code") if c}
        rows = iter_rows(path)
        cols = None
        for header in rows:
            if is_register(header):
                cols = detect(header)
                break
        if cols is None:
            raise ValueError("لم أتعرف على أعمدة سجل الدرجات (رمز المدرسة، رقم الطالب، اسم الطالب، المادة، الدرجة).")

        def g(r, f):
            i = cols.get(f)
            return r[i] if i is not None and i < len(r) else ""

        # الكتابة على دفعات صغيرة أثناء القراءة (كل دفعة معاملة قصيرة) حتى لا تُقفل قاعدة البيانات
        # أمام بقية المستخدمين، ودون الاحتفاظ بالسجل كاملًا في الذاكرة
        objs, seen_schools, unknown, n, stored = [], set(), set(), 0, 0
        fam_cache = {}

        def flush():
            nonlocal objs, stored
            if objs:
                StudentMark.objects.bulk_create(objs, batch_size=1000)
                stored += len(objs)
                objs = []
                time.sleep(0.05)

        for r in rows:
            n += 1
            code = _txt(g(r, "school_code")).lstrip("0")
            sid = schools.get(code)
            if sid is None:
                if code:
                    unknown.add(code)
                continue
            subject = _txt(g(r, "subject"))
            name = _txt(g(r, "student_name"))
            if not subject or not name:
                continue
            if sid not in seen_schools:
                # أول ظهور للمدرسة في الملف: يُحذف سجلها السابق لنفس العام والفصل (على دفعات)
                flush()
                old = StudentMark.objects.filter(academic_year=academic_year, semester=semester, school_id=sid)
                while True:
                    ids = list(old.values_list("id", flat=True)[:2000])
                    if not ids:
                        break
                    StudentMark.objects.filter(id__in=ids).delete()
                seen_schools.add(sid)
            if subject not in fam_cache:
                fam_cache[subject] = family_for_subject(subject)
            edu = _txt(g(r, "edu_system"))
            objs.append(StudentMark(
                academic_year=academic_year, semester=semester, school_id=sid, school_code=code,
                student_id=_txt(g(r, "student_id"))[:20], serial_no=_txt(g(r, "serial_no"))[:30],
                student_name=name[:255], section=_txt(g(r, "section"))[:20], subject=subject[:150],
                family=fam_cache[subject], bilingual=bilingual_flag(edu), edu_system=edu[:60],
                mark=_mark(g(r, "mark")), absent=_txt(g(r, "absent")) in ("1", "true", "نعم"),
                action=_txt(g(r, "action"))[:150],
                exam_type=_txt(g(r, "exam_type")).upper()[:10], approved=_txt(g(r, "approved"))[:10],
            ))
            if len(objs) >= 2000:
                flush()
            if n % 10000 == 0:
                _write_status(rows=n, stored=stored, step="استيراد السجل…")
        flush()
        _write_status(rows=n, stored=stored, step="استخراج الحاصلين على صفر…")
        zeros = extract_zeros(team_id, academic_year, semester, user_id)
        _write_status(state="done", step="اكتمل", rows=n, stored=stored, schools=len(seen_schools),
                      unknown=len(unknown), zeros_added=zeros["added"], zeros_found=zeros["found"])
    except Exception as e:  # noqa: BLE001
        _write_status(state="error", error=str(e) or e.__class__.__name__)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
        close_old_connections()


def save_upload(uploaded):
    """حفظ الملف المرفوع في ملف مؤقت (بالبث) وإرجاع مساره."""
    ext = os.path.splitext(uploaded.name or "")[1].lower() or ".xlsx"
    fd, path = tempfile.mkstemp(prefix="marks_", suffix=ext)
    with os.fdopen(fd, "wb") as f:
        for chunk in uploaded.chunks():
            f.write(chunk)
    return path


def upload_is_register(path):
    if not path.lower().endswith((".xlsx", ".xlsm", ".csv", ".txt")):
        return False
    try:
        return is_register(file_header(path))
    except Exception:  # noqa: BLE001
        return False


def start_import(path, filename, academic_year, semester, team_id, user):
    """يبدأ استيراد سجل الدرجات في الخلفية (الملف محفوظ مسبقًا في path)."""
    _write_status(state="running", step="بدء الاستيراد…", rows=0, stored=0, file=filename, error="",
                  team=team_id, year=academic_year, semester=semester)
    t = threading.Thread(target=run_import, args=(path, academic_year, semester, team_id, user.pk, filename),
                         daemon=True)
    t.start()


def extract_zeros(team_id, academic_year, semester, user_id=None):
    """الحاصلون على صفر فعلًا (الدرجة 0 وليست فارغة) في مدارس الفريق ← كشف الحاصلين على صفر."""
    from .models import StudentMark, ZeroGradeStudent

    period = {"team": team_id, "academic_year": academic_year, "semester": semester}
    existing = {
        (r.school_name, r.seat_number, r.student_name, r.subject)
        for r in ZeroGradeStudent.objects.filter(**period)
    }
    qs = (StudentMark.objects.filter(academic_year=academic_year, semester=semester, school__team=team_id, mark=0)
          .select_related("school").order_by("school__name", "student_name", "subject"))
    found = added = 0
    for m in qs:
        found += 1
        key = (m.school.name, m.student_id, m.student_name, m.subject)
        if key in existing:
            continue
        existing.add(key)
        reason = m.action or ("غائب" if m.absent else "")
        ZeroGradeStudent.objects.create(
            **period, school_name=m.school.name, seat_number=m.student_id, student_name=m.student_name,
            subject=m.subject, reason=reason, source="file", created_by_id=user_id,
        )
        added += 1
    return {"found": found, "added": added}


def register_summary(team_id):
    """فترات السجل المستورد لمدارس الفريق: [(العام، الفصل، عدد الصفوف، عدد الأصفار)]."""
    from django.db.models import Count, Q

    from .models import StudentMark

    return list(
        StudentMark.objects.filter(school__team=team_id)
        .values("academic_year", "semester")
        .annotate(n=Count("id"), zeros=Count("id", filter=Q(mark=0)), schools=Count("school", distinct=True))
        .order_by("-academic_year", "-semester")
    )


# ------------------------------------------------------------------ السجل في الاستمارة

def teacher_sections(text):
    """أرقام الشعب من نص الكشف («12/1، 12/3» أو «1،2» أو «2-4-6») لمطابقة عمود الشعبة؛ الحروف لا تُطابق."""
    t = (text or "").translate(ARABIC_DIGITS)
    t = re.sub(r"(?<!\d)12\s*[/\\\-]\s*(?=\d)", "", t)  # 12/1 ← 1
    t = re.sub(r"(?<!\d)12(?=\s*[A-Za-z\u0621-\u064a])", "", t)  # 12أ / 12A: رقم الصف وليس شعبة
    out = []
    for n in re.findall(r"\d+", t):
        v = int(n)
        if 1 <= v <= 20 and str(v) not in out:
            out.append(str(v))
    return out


# ------------------------------------------------------------------ واجهات JSON

def _subject_filter(subject_key):
    """مادة الاستمارة ← (العائلة، ثنائي اللغة أم لا)."""
    from schools.roster import family_for_form

    key = (subject_key or "").strip()
    return family_for_form(key), key.endswith("_bilingual")


def marks_status(request, team_id):
    from django.http import JsonResponse

    from django.core.exceptions import PermissionDenied

    from .views import _require_team_access

    if not request.user.is_authenticated:
        return JsonResponse({"state": "auth"}, status=403)
    try:
        _require_team_access(request, team_id)
    except PermissionDenied:
        return JsonResponse({"state": "auth"}, status=403)
    st = read_status()
    if st.get("state") == "running" and time.time() - st.get("updated", 0) > 300:
        st["state"] = "error"
        st["error"] = "توقف الاستيراد دون اكتمال (ربما أُعيد تشغيل الخادم). أعد رفع الملف."
    return JsonResponse(st)


def marks_register_api(request, team_id):
    """طلبة المدرسة في مادة الاستمارة مرتبين تصاعديًا بالدرجة، مع شعب المعلم إن عُرفت."""
    from django.http import JsonResponse

    from schools.models import TeacherRoster
    from schools.roster import norm_file

    from .models import StudentMark

    from django.core.exceptions import PermissionDenied

    from schools.models import School

    from .views import _require_team_access

    if not request.user.is_authenticated:
        return JsonResponse({"ok": False, "error": "auth"}, status=403)
    try:
        _require_team_access(request, team_id)
    except PermissionDenied:
        return JsonResponse({"ok": False, "error": "لا صلاحية"}, status=403)
    try:
        school_id = int(request.GET.get("school") or 0)
    except ValueError:
        school_id = 0
    # بيانات الطلبة: مدارس الفريق فقط
    if school_id and not School.objects.filter(pk=school_id, team=team_id).exists():
        return JsonResponse({"ok": False, "error": "المدرسة ليست من مدارس الفريق."}, status=403)
    family, bilingual = _subject_filter(request.GET.get("subject"))
    if not school_id or not family:
        return JsonResponse({"ok": False, "error": "اختر المدرسة أولًا."})

    base = StudentMark.objects.filter(school_id=school_id, family=family)
    period = base.values("academic_year", "semester").order_by("-imported_at").first()
    if not period:
        has_any = StudentMark.objects.filter(school_id=school_id).exists()
        return JsonResponse({"ok": True, "students": [], "empty": True,
                             "message": ("لا توجد درجات لهذه المادة في سجل المدرسة."
                                         if has_any else "لم يُستورد سجل الدرجات لهذه المدرسة بعد (من صفحة «الحاصلون على صفر»).")})
    qs = base.filter(**period)
    picked = qs.filter(bilingual=bilingual)
    if picked.exists():
        qs = picked
    rows = list(qs.order_by("id").values("student_id", "serial_no", "student_name", "section", "mark", "absent", "action", "subject"))

    sections, sections_text = [], ""
    f = norm_file(request.GET.get("file"))
    if f:
        for r in TeacherRoster.objects.filter(school_id=school_id).exclude(section_names=""):
            if norm_file(r.file_number) == f:
                sections_text = r.section_names
                sections = teacher_sections(r.section_names)
                if r.family == family:
                    break

    def fmt(m):
        return format(m, "f").rstrip("0").rstrip(".") if "." in format(m, "f") else format(m, "f")

    # كل صف في الملف درجة أداة تقويم؛ تُجمع درجات الطالب في صف واحد بترتيب الملف
    students = {}
    for r in rows:
        k = r["student_id"] or r["student_name"]
        st = students.get(k)
        if st is None:
            st = students[k] = {"id": r["student_id"], "serial": r["serial_no"], "name": r["student_name"],
                                "section": r["section"], "marks": [], "absent": False, "action": ""}
        st["marks"].append(fmt(r["mark"]) if r["mark"] is not None else None)
        st["absent"] = st["absent"] or r["absent"]
        st["action"] = st["action"] or r["action"]
    out = []
    for st in students.values():
        vals = [float(m) for m in st["marks"] if m is not None]
        st["total"] = (round(sum(vals), 2) if vals else None)
        st["min"] = (int(min(vals)) if min(vals).is_integer() else min(vals)) if vals else None
        st["zero"] = any(v == 0 for v in vals)
        if st["total"] is not None and float(st["total"]).is_integer():
            st["total"] = int(st["total"])
        out.append(st)
    # الترتيب تصاعديًا بأدنى درجة أداة لدى الطالب (الصفر والدرجات المنخفضة أولًا)
    out.sort(key=lambda s: (s["min"] is None, s["min"] if s["min"] is not None else 0, s["total"] or 0, s["name"]))
    mark_vals = [float(r["mark"]) for r in rows if r["mark"] is not None]
    return JsonResponse({
        "ok": True,
        "students": out,
        "subject": rows[0]["subject"] if rows else "",
        "period": period,
        "teacher_sections": sections,
        "teacher_sections_text": sections_text,
        "stats": {
            "count": len(out),
            "zeros": sum(1 for s in out if s["zero"]),
            "empty": sum(1 for s in out if s["total"] is None),
            "min": min(mark_vals) if mark_vals else None,
            "max": max(mark_vals) if mark_vals else None,
            "avg": round(sum(mark_vals) / len(mark_vals), 1) if mark_vals else None,
            "mark_max": max(mark_vals) if mark_vals else None,
            "tools": max((len(s["marks"]) for s in out), default=0),
        },
    })


# ------------------------------------------------------------------ اعتماد التقويم (ExamType = T)

def approval_data(team_id, academic_year=None, semester=None):
    """حالة اعتماد التقويم لمدارس الفريق من السجل: المعتمد = صفوف نوع التقويم T.

    وحدة العد: (طالب، مادة)؛ تُعد غير معتمدة إن لم يكن لها أي صف T في السجل.
    """
    from collections import defaultdict

    from schools.models import School

    from .models import StudentMark

    periods = register_summary(team_id)
    if not periods:
        return {"periods": [], "schools": [], "missing": [], "period": None}
    period = next((p for p in periods if p["academic_year"] == academic_year and p["semester"] == semester), periods[0])
    qs = StudentMark.objects.filter(school__team=team_id, academic_year=period["academic_year"], semester=period["semester"])
    has_type = qs.exclude(exam_type="").exists()

    pairs = defaultdict(lambda: {"t": False, "section": "", "name": ""})
    for sid, subj, stu, name, sec, et in qs.values_list("school_id", "subject", "student_id", "student_name", "section", "exam_type").iterator():
        p = pairs[(sid, subj, stu or name)]
        p["t"] = p["t"] or et == "T"
        p["section"] = p["section"] or sec
        p["name"] = p["name"] or name

    schools = {s.id: s for s in School.objects.filter(team=team_id)}
    agg = {}
    for (sid, subj, stu), p in pairs.items():
        a = agg.setdefault(sid, {"pairs": 0, "ok": 0, "students": set(), "pending_students": set(), "subjects": {}})
        a["pairs"] += 1
        a["students"].add(stu)
        sj = a["subjects"].setdefault(subj, {"name": subj, "total": 0, "pending": 0, "sections": set(), "names": []})
        sj["total"] += 1
        if p["t"]:
            a["ok"] += 1
        else:
            a["pending_students"].add(stu)
            sj["pending"] += 1
            if p["section"]:
                sj["sections"].add(p["section"])
            sj["names"].append((p["section"], p["name"]))

    out = []
    for sid, a in agg.items():
        s = schools.get(sid)
        if s is None:
            continue
        subs = sorted(a["subjects"].values(), key=lambda x: (-x["pending"], x["name"]))
        for x in subs:
            x["sections"] = sorted(x["sections"], key=lambda v: (len(v), v))
            x["names"] = [n for _, n in sorted(x["names"], key=lambda t: (len(t[0]), t[0], t[1]))]
        pending = a["pairs"] - a["ok"]
        out.append({
            "school": s,
            "pairs": a["pairs"], "ok": a["ok"], "pending": pending,
            "pct": round(a["ok"] * 100 / a["pairs"]) if a["pairs"] else 0,
            "students": len(a["students"]), "pending_students": len(a["pending_students"]),
            "subjects": len(subs), "pending_subjects": sum(1 for x in subs if x["pending"]),
            "subject_rows": [x for x in subs if x["pending"]],
            "status": "done" if not pending else ("none" if not a["ok"] else "partial"),
        })
    # غير المعتمدة أولًا (الأكثر نقصًا)، ثم المعتمدة جزئيًا، ثم المعتمدة بالكامل
    out.sort(key=lambda r: ({"none": 0, "partial": 1, "done": 2}[r["status"]], -r["pending"], r["school"].name))
    missing = sorted((s for sid, s in schools.items() if sid not in agg), key=lambda s: s.name)
    return {
        "periods": periods, "period": period, "schools": out, "missing": missing, "has_type": has_type,
        "totals": {
            "schools": len(out),
            "done": sum(1 for r in out if r["status"] == "done"),
            "partial": sum(1 for r in out if r["status"] == "partial"),
            "none": sum(1 for r in out if r["status"] == "none"),
            "pending": sum(r["pending"] for r in out),
            "pending_students": sum(r["pending_students"] for r in out),
            "pct": round(sum(r["ok"] for r in out) * 100 / max(1, sum(r["pairs"] for r in out))),
        },
    }


def assessment_approval(request, team_id):
    from django.contrib.auth.views import redirect_to_login
    from django.shortcuts import render

    from .views import TEAMS, _require_team_access

    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), "/login/")
    _require_team_access(request, team_id)
    team = next((t for t in TEAMS if t["id"] == team_id), {"id": team_id, "name": f"الفريق {team_id}"})
    data = approval_data(team_id, request.GET.get("year"), request.GET.get("semester"))
    return render(request, "dashboard/assessment_approval.html", {
        **data, "team": team, "team_id": team_id, "show_done": request.GET.get("all") == "1",
        "page_title": "اعتماد التقويم",
    })
