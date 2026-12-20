"""كشف الطلبة: قراءة ملف Excel (ورقة الحكومي وورقة الخاص) بنفس أعمدته، واستيراده وتصديره."""

import io
import re
import zipfile
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from xml.sax.saxutils import escape

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_RNS = "{http://schemas.openxmlformats.org/package/2006/relationships}"

# أعمدة الكشف بترتيبها في الملف، مع عناوين عربية للعرض
COLUMNS = [
    ("Region", "رمز المحافظة"), ("RegionName", "المحافظة"), ("SchoolOwnerID", "رمز الملكية"),
    ("SchoolOwnerShip", "ملكية المدرسة"), ("SchoolTypeID", "رمز نوع المدرسة"), ("arName", "نوع المدرسة"),
    ("EduSysID", "رمز النظام"), ("EduSysName", "النظام / المسار"), ("StageID", "رمز المرحلة"),
    ("arStageName", "المرحلة"), ("GradeID", "رمز الصف"), ("arGradeName", "الصف"), ("Class", "الشعبة"),
    ("SchoolCode", "رمز المدرسة"), ("arSchoolName", "اسم المدرسة"), ("UserName", "اسم المستخدم"),
    ("StudentID", "رقم الطالب"), ("StudentSerialNo", "الرقم التسلسلي"), ("arFirstName", "الاسم الأول"),
    ("arMiddleName", "اسم الأب"), ("arExtraName", "الجد"), ("arLastName", "القبيلة / العائلة"),
    ("studentname", "اسم الطالب"), ("enFirstName", "First name"), ("enMiddleName", "Middle name"),
    ("enExtraName", "Extra name"), ("enLastName", "Last name"), ("enFullName", "Full name"),
    ("NationalityID", "رمز الجنسية"), ("Nationality", "الجنسية"), ("GenderID", "رمز النوع"), ("Gender", "النوع"),
    ("ReligionID", "رمز الديانة"), ("Religion", "الديانة"), ("WilliyaCode", "رمز ولاية السكن"),
    ("Williya", "ولاية السكن"), ("TownCode", "رمز البلدة"), ("Town", "البلدة"), ("Address", "العنوان"),
    ("Email", "البريد الإلكتروني"), ("Birthdate", "تاريخ الميلاد"), ("BirthPlace", "مكان الميلاد"),
    ("CivilRec", "الرقم المدني"), ("RegisterationDate", "تاريخ التسجيل"), ("SchYear", "العام الدراسي"),
    ("RegistrationStatusID", "رمز حالة القيد"), ("RegistrationStatus", "حالة القيد"), ("Deleted", "محذوف"),
    ("IsCivilNumberReviewed", "مراجعة الرقم المدني"), ("SchoolWilaya", "ولاية المدرسة"),
    ("SchoolTown", "بلدة المدرسة"), ("TransactionDate", "تاريخ آخر حركة"), ("ElacAccountNumber", "رقم حساب إيلاك"),
    ("PropertyType", "نوع الملكية"), ("classid", "رمز الشعبة"), ("WorkingPeriodID", "الفترة"),
    ("enNationalty", "Nationality"), ("ResidenceExpDate", "انتهاء الإقامة"), ("LastUserUpdate", "آخر من عدّل"),
    ("AbsoluteIndex", "الترتيب المطلق"), ("mobile", "الهاتف النقال"), ("phone", "الهاتف"),
    ("School_w_code", "رمز ولاية المدرسة"),
]
LABELS = dict(COLUMNS)
KEYS = [k for k, _ in COLUMNS]
DATE_KEYS = {"Birthdate", "RegisterationDate", "TransactionDate", "ResidenceExpDate"}
# بيانات شخصية: تظهر لرئيس الفريق والمقرر والمشرف العام ومدير النظام فقط
SENSITIVE = {
    "UserName", "Address", "Email", "Birthdate", "BirthPlace", "CivilRec", "ElacAccountNumber",
    "ResidenceExpDate", "mobile", "phone", "WilliyaCode", "Williya", "TownCode", "Town", "LastUserUpdate",
}
# أعمدة الجدول المختصر
TABLE_KEYS = ["StudentID", "studentname", "Class", "Gender", "EduSysName", "Nationality", "RegistrationStatus"]

SHEET_GOV, SHEET_PRIVATE = "General", "Private"


class StudentFileError(Exception):
    pass


def _col(ref):
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _clean(v):
    s = "" if v is None else str(v).strip()
    if s.upper() == "NULL":
        return ""
    if re.fullmatch(r"-?\d+\.0", s):
        s = s[:-2]
    return s


def _excel_date(s):
    try:
        f = float(s)
    except ValueError:
        return s
    if not 1000 < f < 80000:
        return s
    d = datetime(1899, 12, 30) + timedelta(days=f)
    return d.strftime("%Y-%m-%d %H:%M") if f % 1 else d.strftime("%Y-%m-%d")


def read_workbook(data):
    """{اسم الورقة: [صفوف]} لكل أوراق ملف xlsx، دون مكتبات إضافية."""
    try:
        book = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise StudentFileError("الملف ليس ملف Excel صالحًا (xlsx).") from e
    names = set(book.namelist())
    shared = []
    if "xl/sharedStrings.xml" in names:
        root = ET.fromstring(book.read("xl/sharedStrings.xml"))
        for si in root.findall("m:si", _NS):
            shared.append("".join(t.text or "" for t in si.iter(f"{{{_NS['m']}}}t")))
    wb = ET.fromstring(book.read("xl/workbook.xml"))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(book.read("xl/_rels/workbook.xml.rels"))}
    out = {}
    for sh in wb.findall("m:sheets/m:sheet", _NS):
        target = (rels.get(sh.get(_REL)) or "").lstrip("/")
        path = target if target.startswith("xl/") else f"xl/{target}"
        if path not in names:
            continue
        rows = []
        for _ev, el in ET.iterparse(io.BytesIO(book.read(path))):
            if el.tag != f"{{{_NS['m']}}}row":
                continue
            vals = {}
            for c in el.findall("m:c", _NS):
                t = c.get("t")
                if t == "inlineStr":
                    txt = "".join(x.text or "" for x in c.iter(f"{{{_NS['m']}}}t"))
                else:
                    v = c.find("m:v", _NS)
                    txt = v.text if v is not None else ""
                    if t == "s" and txt:
                        txt = shared[int(txt)]
                vals[_col(c.get("r"))] = txt
            if vals:
                rows.append([vals.get(i, "") for i in range(max(vals) + 1)])
            el.clear()
        out[sh.get("name")] = rows
    return out


def parse_students(sheets):
    """صفوف الطلبة من كل الأوراق التي تحمل أعمدة الكشف. يُرجع (الصفوف، عدد المتجاهَل)."""
    found, skipped = [], 0
    for name, rows in sheets.items():
        if not rows:
            continue
        head = [_clean(h) for h in rows[0]]
        if "StudentID" not in head or "studentname" not in head or "SchoolCode" not in head:
            continue
        ix = {h: i for i, h in enumerate(head) if h}
        for r in rows[1:]:
            d = {}
            for k, i in ix.items():
                v = _clean(r[i]) if i < len(r) else ""
                if k in DATE_KEYS and v:
                    v = _excel_date(v)
                d[k] = v
            sid, code, nm = d.get("StudentID", ""), d.get("SchoolCode", ""), d.get("studentname", "")
            if not (sid.isdigit() and code.isdigit() and nm):
                skipped += 1
                continue
            if d.get("Deleted", "0") not in ("0", ""):
                skipped += 1
                continue
            private = (d.get("SchoolOwnerShip") == "خاص") or name.lower().startswith("priv")
            found.append({"sheet": SHEET_PRIVATE if private else SHEET_GOV, "data": d})
    if not found:
        raise StudentFileError("لم أجد في الملف ورقة بأعمدة كشف الطلبة (StudentID, studentname, SchoolCode …).")
    return found, skipped


def import_students(found, only_codes=None, year=""):
    """استبدال الطلبة. only_codes: رموز مدارس الفريق (يُستبدل طلبتها فقط)."""
    from django.db import transaction

    from .models import School, Student

    schools = {s.code.strip(): s for s in School.objects.all()}
    objs, seen, unmatched = [], set(), {}
    for row in found:
        d = row["data"]
        sid, code = d["StudentID"], d["SchoolCode"]
        if sid in seen or (only_codes is not None and code not in only_codes):
            continue
        seen.add(sid)
        school = schools.get(code)
        if school is None:
            unmatched[code] = d.get("arSchoolName", "")
        objs.append(Student(
            school=school, school_code=code, school_name=d.get("arSchoolName", "")[:255], student_id=sid,
            serial_no=d.get("StudentSerialNo", "")[:30], name=" ".join(d.get("studentname", "").split())[:255],
            gender=d.get("Gender", "")[:10], grade=d.get("arGradeName", "")[:50], section=d.get("Class", "")[:50],
            track=d.get("EduSysName", "")[:100], is_private=row["sheet"] == SHEET_PRIVATE,
            academic_year=(d.get("SchYear") or year)[:10], sheet=row["sheet"], data=d,
        ))
    with transaction.atomic():
        old = Student.objects.filter(source="file")
        if only_codes is not None:
            old = old.filter(school_code__in=only_codes)
        removed = old.count()
        old.delete()
        # طالب انتقل من مدرسة خارج النطاق: يُحدَّث سجله
        Student.objects.filter(student_id__in=[o.student_id for o in objs]).delete()
        Student.objects.bulk_create(objs, batch_size=500)
        # المضافون من الاستمارات وصار لهم وجود في الكشف الجديد: يُكتفى بسجل الكشف
        resolved = _resolve_form_students(objs)
    return {"imported": len(objs), "removed": removed, "unmatched": unmatched, "resolved": resolved}


# ------------------------------------------------------------------
# الطلبة المضافون من استمارات الفحص والتدقيق (غير الموجودين في الكشف)
# ------------------------------------------------------------------
_AR = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه", "ى": "ي", "ؤ": "و", "ئ": "ي", "ـ": None})


def norm_name(name):
    s = re.sub(r"[\u064B-\u0652]", "", (name or "").translate(_AR))
    s = re.sub(r"\bبن\b|\bبنت\b", " ", s)
    return " ".join(s.split())


def norm_no(v):
    v = re.sub(r"\s+", "", str(v or "")).translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    v = v[:-2] if v.endswith(".0") else v
    return v.lstrip("0")


def _resolve_form_students(file_objs):
    from .models import Student

    ids = {norm_no(o.student_id) for o in file_objs} | {norm_no(o.serial_no) for o in file_objs if o.serial_no}
    names = {(o.school_code, norm_name(o.name)) for o in file_objs}
    gone = [st.pk for st in Student.objects.filter(source="form")
            if (st.entered_number and norm_no(st.entered_number) in ids) or (st.school_code, norm_name(st.name)) in names]
    Student.objects.filter(pk__in=gone).delete()
    return len(gone)


def find_in_list(school, name, number):
    """طالب الكشف المطابق (بالرقم في أي مدرسة، أو بالاسم في المدرسة نفسها)."""
    from django.db.models import Q

    from .models import Student

    n = norm_no(number)
    if n:
        hit = Student.objects.filter(source="file").filter(
            Q(student_id=n) | Q(serial_no=n) | Q(student_id=str(number).strip())).first()
        if hit:
            return hit
    key = norm_name(name)
    if school is not None and key:
        for st in Student.objects.filter(source="file", school=school).only("id", "name", "student_id"):
            if norm_name(st.name) == key:
                return st
    return None


def sync_form_students(audit, added_by=""):
    """بعد حفظ الاستمارة: كل طالب في حالات التعديل غير موجود في الكشف يُضاف إلى قائمة الطلبة
    (مصدره «استمارة») ليظهر بالأحمر. يُرجع قائمة الأسماء المضافة."""
    from django.utils import timezone

    from .models import Student

    school = audit.school
    if school is None:
        return []
    added, keep = [], set()
    mine = list(Student.objects.filter(source="form", school=school))
    for i, adj in enumerate(audit.grade_adjustments.all(), 1):
        name = " ".join((adj.student_name or "").split())
        if not name:
            continue
        number = (adj.seat_number or "").strip()
        if find_in_list(school, name, number):
            continue
        key = norm_name(name)
        cur = next((st for st in mine if norm_name(st.name) == key
                    or (number and norm_no(st.entered_number) == norm_no(number))), None)
        if cur is not None:
            keep.add(cur.pk)
            changed = False
            if cur.audit_id is None:
                cur.audit = audit
                changed = True
            if number and cur.entered_number != number:
                cur.entered_number = number[:30]
                changed = True
            if changed:
                cur.save(update_fields=["audit", "entered_number"])
            continue
        sid = number if number and not Student.objects.filter(student_id=number).exists() else f"F{audit.pk}-{i}"
        if Student.objects.filter(student_id=sid).exists():
            sid = f"F{audit.pk}-{i}-{timezone.now():%H%M%S}"
        st = Student.objects.create(
            school=school, school_code=(school.code or "").strip(), school_name=school.name, student_id=sid[:20],
            name=name[:255], grade="الثاني عشر", source="form", added_by=added_by[:200], added_at=timezone.now(),
            audit=audit, entered_number=number[:30], is_private=False,
        )
        mine.append(st)
        keep.add(st.pk)
        added.append(name)
    # من حُذف من حالات التعديل في هذه الاستمارة ولا يرتبط بغيرها: يُزال من القائمة
    Student.objects.filter(source="form", audit=audit).exclude(pk__in=keep).delete()
    return added


# ------------------------------------------------------------------
# التصدير بنفس شكل الملف: ورقتا General و Private بالأعمدة نفسها
# ------------------------------------------------------------------
def _cell_ref(ci, ri):
    s, n = "", ci + 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return f"{s}{ri}"


def _sheet_xml(rows):
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
           '<sheetViews><sheetView workbookViewId="0" rightToLeft="1"><pane ySplit="1" topLeftCell="A2" '
           'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><sheetData>']
    for ri, row in enumerate(rows, 1):
        out.append(f'<row r="{ri}">')
        for ci, v in enumerate(row):
            if v == "" or v is None:
                continue
            v = str(v)
            if re.fullmatch(r"-?\d{1,15}", v) and not (len(v) > 1 and v.startswith("0")):
                out.append(f'<c r="{_cell_ref(ci, ri)}"><v>{v}</v></c>')
            else:
                style = ' s="1"' if ri == 1 else ""
                out.append(f'<c r="{_cell_ref(ci, ri)}" t="inlineStr"{style}>'
                           f'<is><t xml:space="preserve">{escape(v)}</t></is></c>')
        out.append("</row>")
    out.append("</sheetData></worksheet>")
    return "".join(out)


ADDED_SHEET = "مضافون من الاستمارات"
ADDED_HEAD = ["رقم الطالب المُدخل", "اسم الطالب", "رمز المدرسة", "اسم المدرسة", "أضافه", "تاريخ الإضافة"]


def export_xlsx(students, keys=None, added=None):
    """keys: الأعمدة المصدَّرة (افتراضيًا كل أعمدة الكشف). added: الطلبة المضافون من الاستمارات في ورقة مستقلة."""
    keys = list(keys or KEYS)
    sheets = {SHEET_GOV: [keys], SHEET_PRIVATE: [keys], ADDED_SHEET: [ADDED_HEAD]}
    for s in added or []:
        sheets[ADDED_SHEET].append([
            s.entered_number or s.student_id or "", s.name, s.school_code, s.school_name, s.added_by or "",
            s.added_at.strftime("%Y/%m/%d") if s.added_at else "",
        ])
    for s in students:
        d = s.data or {
            "StudentID": s.student_id, "StudentSerialNo": s.serial_no, "studentname": s.name, "Gender": s.gender,
            "SchoolCode": s.school_code, "arSchoolName": s.school_name, "arGradeName": s.grade, "Class": s.section,
            "EduSysName": s.track,
        }
        sheets[s.sheet or (SHEET_PRIVATE if s.is_private else SHEET_GOV)].append([d.get(k, "") for k in keys])
    names = [n for n in (SHEET_GOV, SHEET_PRIVATE, ADDED_SHEET) if len(sheets[n]) > 1] or [SHEET_GOV]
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
                             for i in range(1, len(names) + 1)) + "</Types>")
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                   "</Relationships>")
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name="{n}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(names, 1))
                   + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                             for i in range(1, len(names) + 1))
                   + f'<Relationship Id="rId{len(names) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                   "</Relationships>")
        z.writestr("xl/styles.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
                   '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
                   '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
                   '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
                   '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
                   '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
                   "</styleSheet>")
        for i, n in enumerate(names, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", _sheet_xml(sheets[n]))
    return buf.getvalue()


def today_str():
    return date.today().strftime("%Y%m%d")
