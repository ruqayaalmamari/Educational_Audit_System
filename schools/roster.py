"""قوائم المعلمين الخاضعين للفحص: ربط مواد الكشوف بمواد الاستمارات وحساب التغطية."""

import re
from collections import defaultdict


def _norm(text):
    text = (text or "").strip()
    text = re.sub("[ً-ْـ]", "", text)  # التشكيل والتطويل
    text = text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه").replace("ى", "ي")
    return re.sub(r"\s+", " ", text)


# مادة الكشف ← «عائلة» مادة الاستمارة (تشمل المسار العادي وثنائي اللغة)
_RULES = [
    # أسماء المواد ثنائية اللغة بالإنجليزية
    ("Physics", "physics"), ("Chemistry", "chemistry"), ("Biology", "biology"),
    ("Advanced Mathematics", "advanced_math"), ("Basic Mathematics", "basic_math"),
    # اللغة الإنجليزية ثلاث مواد: English Core / English Electives / English Bilingual
    ("English Elective", "english_elective"), ("English Bilingual", "english_core"),
    ("English Core", "english_core"), ("English Language", "english_core"),
    ("موسيق", "music"),
    ("مهارات", "english_elective"),
    ("هذا وطني", "social_studies"),
    ("انجليزي", "english_core"),
    ("فيزياء", "physics"),
    ("كيمياء", "chemistry"),
    ("احياء", "biology"),
    ("بيئ", "environmental_science"),
    ("رياضيات المتقدمه", "advanced_math"),
    ("رياضيات الاساسيه", "basic_math"),
    ("تقنيه المعلومات", "ict"),
    ("لغه العربيه", "arabic_language"),
    ("تربيه الاسلاميه", "islamic_education"),
    ("دراسات الاجتماعيه", "social_studies"),
    ("تاريخ", "history"),
    ("العالم من حولي", "history"),
    ("دراسات الاعمال", "business_studies"),
    ("اقتصاد", "economics"),
    ("中文", "chinese"), ("صيني", "chinese"), ("chinese", "chinese"), ("CHINESE", "chinese"), ("Chinese", "chinese"),
    ("GERMAN", "german"), ("German", "german"), ("german", "german"), ("الماني", "german"),
    ("FRENCH", "french"), ("French", "french"), ("french", "french"), ("فرنسي", "french"),
    ("جغرافيا", "geography"),
    ("فنون", "fine_arts"),
    ("رياضه المدرسيه", "school_sports"),
]

FAMILY_LABELS = {
    "physics": "الفيزياء",
    "chemistry": "الكيمياء",
    "biology": "الأحياء",
    "environmental_science": "العلوم البيئية",
    "advanced_math": "الرياضيات المتقدمة",
    "basic_math": "الرياضيات الأساسية",
    "ict": "تقنية المعلومات",
    "arabic_language": "اللغة العربية",
    "islamic_education": "التربية الإسلامية",
    "social_studies": "الدراسات الاجتماعية",
    "history": "التاريخ",
    "geography": "الجغرافيا",
    "fine_arts": "الفنون التشكيلية",
    "music": "المهارات الموسيقية",
    "school_sports": "الرياضة المدرسية",
    "english_core": "اللغة الإنجليزية",
    "english_elective": "اللغة الإنجليزية (مهارات)",
    "business_studies": "دراسات الأعمال",
    "economics": "الاقتصاد",
    "chinese": "اللغة الصينية (中文 选修)",
    "german": "اللغة الألمانية (GERMAN)",
    "french": "اللغة الفرنسية (FRENCH)",
}

# أسماء المواد ثنائية اللغة (ثنائي) بالإنجليزية
BILINGUAL_EN = {
    "physics": "Physics",
    "chemistry": "Chemistry",
    "biology": "Biology",
    "advanced_math": "Advanced Mathematics",
    "basic_math": "Basic Mathematics",
    "english_core": "English Bilingual",
}

# أسماء المواد الموحّدة كما في قائمة بوابة المدارس، بمفتاح مادة الاستمارة.
# تُستخدم في استمارات الفحص وكشف البيانات الخام وكشف استلام المواد.
ICT_NAME = "تقنية المعلومات وتكنولوجيا الاتصالات (ICT)"
SUBJECT_NAMES = {
    "islamic_education": "التربية الإسلامية",
    "arabic_language": "اللغة العربية",
    "advanced_math": "الرياضيات المتقدمة",
    "advanced_math_bilingual": "Advanced Mathematics",
    "basic_math": "الرياضيات الأساسية",
    "basic_math_bilingual": "Basic Mathematics",
    "english_core": "English Core",
    "english_elective": "English Electives",
    "english_bilingual": "English Bilingual",
    "biology": "الأحياء",
    "biology_bilingual": "Biology",
    "physics": "الفيزياء",
    "physics_bilingual": "Physics",
    "chemistry": "الكيمياء",
    "chemistry_bilingual": "Chemistry",
    "environmental_science": "العلوم البيئية",
    "social_studies": "الدراسات الاجتماعية (هذا وطني)",
    "geography": "الجغرافيا والتقنيات الحديثة",
    "history": "العالم من حولي",
    "business_studies": "دراسات الأعمال",
    "economics": "الاقتصاد",
    "ict": ICT_NAME,
    "ict_bilingual": "Information and Communication Technology",
    "fine_arts": "الفنون التشكيلية",
    "music": "المهارات الموسيقية",
    "school_sports": "الرياضة المدرسية",
    "chinese": "اللغة الصينية (中文 选修)",
    "german": "اللغة الألمانية (GERMAN)",
    "french": "اللغة الفرنسية (FRENCH)",
}

# ترتيب المواد في كشف البيانات الخام وكشف استلام المواد: كل مادة ثنائية اللغة بجانب مادتها
SUBJECT_ORDER = [
    "islamic_education", "arabic_language", "advanced_math", "advanced_math_bilingual", "basic_math",
    "basic_math_bilingual", "english_core", "english_elective", "english_bilingual", "biology", "biology_bilingual",
    "physics", "physics_bilingual", "chemistry", "chemistry_bilingual", "environmental_science", "social_studies",
    "geography", "history", "business_studies", "economics", "ict", "ict_bilingual", "fine_arts", "music",
    "school_sports", "chinese", "german", "french",
]


def subject_key(subject_text, family=None):
    """مفتاح المادة (كما في SUBJECT_NAMES) لمادة معلم في الكشف: المواد الثنائية مستقلة عن مادتها العربية."""
    text = re.sub(r"\s+", " ", str(subject_text or "")).strip()
    family = family if family is not None else family_for_subject(text)
    if not family:
        return ""
    if "ثنائ" in text or text in BILINGUAL_EN.values() or text == "English Language":
        if family == "english_core":
            return "english_bilingual"
        cand = f"{family}_bilingual"
        return cand if cand in SUBJECT_NAMES else family
    return family


# فرق المدارس الخاصة: يُعرَّف المعلم بالرقم المدني
CIVIL_TEAMS = {3, 4}


def id_label(team):
    """عنوان عمود رقم المعلم حسب الفريق."""
    try:
        team = int(team)
    except (TypeError, ValueError):
        pass
    return "الرقم المدني" if team in CIVIL_TEAMS else "الرقم الوظيفي"


# مادة الاستمارة ← العائلة
_FORM_SPECIAL = {
    "english_bilingual": "english_core",
    "english_core": "english_core",
    "english_elective": "english_elective",
}


def family_for_subject(subject_text):
    """عائلة مادة الاستمارة لمادة مكتوبة في الكشف، أو "" إن لم توجد استمارة لها."""
    s = _norm(subject_text)
    for needle, family in _RULES:
        if _norm(needle) in s:
            return family
    return ""


def family_for_form(subject_key):
    key = (subject_key or "").strip()
    if key in _FORM_SPECIAL:
        return _FORM_SPECIAL[key]
    return key.replace("_bilingual", "")


def norm_file(v):
    """توحيد الرقم الوظيفي للمطابقة (بلا مسافات أو «.0» أو أصفار بادئة)."""
    v = str(v or "").strip()
    if v.endswith(".0"):
        v = v[:-2]
    return v.lstrip("0")


def audited_keys(team_id=None, school_ids=None):
    """مجموعة (المدرسة، الرقم الوظيفي، العائلة) لكل معلم سُلّمت له استمارة."""
    from forms_library.models import PhysicsAudit

    qs = PhysicsAudit.objects.exclude(teacher_file_number="")
    if team_id is not None:
        qs = qs.filter(team=team_id)
    if school_ids is not None:
        qs = qs.filter(school_id__in=school_ids)
    keys = set()
    files = set()
    for school_id, file_number, subject in qs.values_list("school_id", "teacher_file_number", "subject"):
        f = norm_file(file_number)
        keys.add((school_id, f, family_for_form(subject)))
        files.add((school_id, f))
    return keys, files


def is_audited(row, keys, files):
    f = norm_file(row.file_number)
    if row.family:
        return (row.school_id, f, row.family) in keys
    return (row.school_id, f) in files


def coverage_by_school(team_id):
    """{school_id: {"total", "done", "excluded", "no_form", "pct"}} للمعلمين الخاضعين للفحص."""
    from .models import TeacherRoster

    # معلمو «القاعدة فقط» (احتياطي) لا يدخلون في الكشف ولا في الحساب
    rows = list(TeacherRoster.objects.filter(team=team_id, reserve=False))
    keys, files = audited_keys(team_id)
    out = defaultdict(lambda: {"total": 0, "done": 0, "excluded": 0, "no_form": 0, "review": 0})
    # معلم سُلّمت له استمارة بمادة غير مادته في الكشف يُحسب مفحوصًا مرة واحدة
    # (كما تعرضه صفحة المعلمين وتقرير المدرسة)
    matched = {(r.school_id, norm_file(r.file_number)) for r in rows
               if not r.excluded and r.family and is_audited(r, keys, files)}
    counted_other = set()
    for r in rows:
        c = out[r.school_id]
        if r.pending_review and not r.excluded:
            c["review"] += 1
        if r.excluded:
            c["excluded"] += 1
            continue
        if not r.family:
            c["no_form"] += 1
            continue
        c["total"] += 1
        k = (r.school_id, norm_file(r.file_number))
        if is_audited(r, keys, files):
            c["done"] += 1
        elif k in files and k not in matched and k not in counted_other:
            counted_other.add(k)
            c["done"] += 1
    for c in out.values():
        c["pct"] = round(c["done"] / c["total"] * 100) if c["total"] else 0
    return dict(out)


def coverage_summary(team_id):
    cov = coverage_by_school(team_id)
    total = sum(c["total"] for c in cov.values())
    done = sum(c["done"] for c in cov.values())
    return {
        "has_roster": bool(cov),
        "schools": len(cov),
        "total": total,
        "done": done,
        "remaining": total - done,
        "excluded": sum(c["excluded"] for c in cov.values()),
        "review": sum(c["review"] for c in cov.values()),
        "pct": round(done / total * 100) if total else 0,
    }


def _name_tokens(name):
    return [w for w in _norm(name).replace("عبد ال", "عبدال").split() if len(w) > 1]


def name_similarity(a, b):
    """تشابه اسمين (0–1) بالمقاطع المشتركة وتسلسل الحروف."""
    from difflib import SequenceMatcher

    ta, tb = _name_tokens(a), _name_tokens(b)
    if not ta or not tb:
        return 0.0
    common = len(set(ta) & set(tb)) / min(len(ta), len(tb))
    seq = SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio()
    return max(common, seq)


def review_hints(row, school_rows, other_schools):
    """ملاحظات مساعدة للمعلم المضاف من استمارة.
    school_rows: معلمو المدرسة نفسها، other_schools: {الرقم الوظيفي: [أسماء المدارس]}."""
    hints = []
    elsewhere = [s for s in other_schools.get(row.file_number, [])]
    if elsewhere:
        hints.append({"kind": "moved", "text": "مسجّل في كشف: " + "، ".join(elsewhere[:2]) + " (ربما نُقل)"})
    candidates = []
    for o in school_rows:
        if o.pk == row.pk or o.pending_review or o.file_number == row.file_number:
            continue
        sim = name_similarity(row.name, o.name)
        same_family = o.family == row.family
        digits_close = (
            len(o.file_number) == len(row.file_number)
            and sum(1 for x, y in zip(o.file_number, row.file_number) if x != y) <= 2
        )
        if (same_family and sim >= 0.6) or (digits_close and sim >= 0.5) or sim >= 0.85:
            candidates.append((sim + (0.2 if same_family else 0), o))
    candidates.sort(key=lambda x: -x[0])
    for _, o in candidates[:2]:
        hints.append({"kind": "typo", "text": f"قد يكون: {o.name} – {o.file_number} ({o.subject})", "row": o})
    return hints


# ---------------- المراجعة (المقرر ورئيس الفريق) ----------------

REVIEW_KINDS = {
    "changed": "بيانات مختلفة",
}


def review_kind(row):
    """نوع المراجعة المطلوبة لسطر في الكشف، أو "" إن لم يحتج مراجعة."""
    if not row.pending_review or row.excluded or getattr(row, "reserve", False):
        return ""
    # المضافون من الاستمارات معتمدون تلقائيًا (ويمكن حذفهم)، فلا يحتاجون مراجعة
    return "changed" if row.diff_kind == "changed" else ""


def review_counts(team_id):
    """أعداد بطاقة «مراجعة كشوف المعلمين»."""
    from .models import School, TeacherRoster

    rows = list(TeacherRoster.objects.filter(team=team_id, reserve=False).only(
        "pending_review", "excluded", "diff_kind", "source", "school_id", "reserve", "from_db_form"))
    counts = {k: 0 for k in REVIEW_KINDS}
    excluded = 0
    from_db = 0
    with_roster = set()
    for r in rows:
        with_roster.add(r.school_id)
        if r.excluded:
            excluded += 1
        elif r.from_db_form:
            from_db += 1
        k = review_kind(r)
        if k:
            counts[k] += 1
    schools = list(School.objects.filter(team=team_id).values_list("id", "school_type"))
    missing_schools = [t for sid, t in schools if sid not in with_roster]
    by_type = {}
    for t in missing_schools:
        by_type[t or "غير محدد"] = by_type.get(t or "غير محدد", 0) + 1
    cov = coverage_summary(team_id)
    return {
        "counts": counts,
        "total_review": sum(counts.values()),
        "excluded": excluded,
        "from_db": from_db,
        "schools_total": len(schools),
        "schools_with": len(with_roster),
        "schools_without": len(missing_schools),
        "schools_without_by_type": sorted(by_type.items()),
        "coverage": cov,
    }


NOTIFY_BY_MAIL = False


def notify_reviewers(team_id, subject, body, sender=None, once_unread=True):
    """رسالة في البريد الداخلي لمقرري الفريق فقط (متابعة الكشوف من مهام المقرر). مع once_unread لا تُكرَّر إن وُجدت مثلها غير مقروءة."""
    # أُوقفت رسائل البريد الخاصة بكشوف المعلمين: المتابعة من زر «مراجعة كشوف المعلمين» فقط
    if not NOTIFY_BY_MAIL:
        return 0
    from dashboard.models import Message
    from members.models import MemberAccess

    users = MemberAccess.objects.filter(
        member__team=team_id, member__role="secretary", user__is_active=True
    ).values_list("user_id", flat=True)
    sent = 0
    for uid in set(users):
        if sender is not None and uid == getattr(sender, "id", None):
            continue
        if once_unread and Message.objects.filter(
            recipient_id=uid, subject=subject, read_at__isnull=True, recipient_deleted=False
        ).exists():
            continue
        Message.objects.create(sender=sender, recipient_id=uid, subject=subject[:200], body=body)
        sent += 1
    return sent
