"""استيراد أعضاء الفريق من ملف Excel (يستبدل أعضاء الفريق الحاليين).

أعمدة الملف (الصف الأول عناوين):
الاسم · رقم الملف · رقم الهاتف · المادة · الوظيفة · البريد الالكتروني · المهمة
"""

import re

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse

from members.models import MemberAccess, TeamMember

from .audit import log_action

TEAM_NAMES = dict(TeamMember.TEAM_CHOICES)
ROLE_NAMES = dict(TeamMember.ROLE_CHOICES)
SESSION_KEY = "team_import_rows"

HEADERS = ["الاسم", "رقم الملف", "رقم الهاتف", "المادة", "الوظيفة", "البريد الالكتروني", "المهمة"]
ROLE_MAP = {
    "رئيس اللجنة": "leader", "رئيس الفريق": "leader", "رئيس": "leader",
    "مقرر": "secretary", "المقرر": "secretary", "مقررة": "secretary",
    "عضو": "examiner", "فاحص": "examiner", "فاحصة": "examiner",
    "مشرف عام": "supervisor", "المشرف العام": "supervisor",
}


def can_import_team(user, team_id):
    """رئيس الفريق لفريقه، والمشرف العام ومدير النظام لكل الفرق."""
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    access = MemberAccess.objects.select_related("member").filter(user=user).first()
    if not access:
        return False
    m = access.member
    return m.role == "supervisor" or (m.role == "leader" and m.team == team_id)


def _guard(request, team_id):
    if team_id not in TEAM_NAMES:
        raise Http404("الفريق غير موجود")
    if not can_import_team(request.user, team_id):
        raise PermissionDenied("استيراد أعضاء الفريق لرئيس الفريق والمشرف العام ومدير النظام")


# ---------- قراءة الملف ----------
def _clean(v):
    return re.sub(r"\s+", " ", str(v or "").replace("\xa0", " ")).strip()


def _num(v):
    s = _clean(v).replace(" ", "")
    if re.fullmatch(r"\d+(\.0+)?", s):
        return s.split(".")[0]
    if re.fullmatch(r"\d+(\.\d+)?[eE]\+?\d+", s):
        try:
            return str(int(float(s)))
        except ValueError:
            return s
    return s


def _hkey(h):
    h = _clean(h).replace("إ", "ا").replace("أ", "ا").replace("ـ", "")
    return h.replace("الالكتروني", "الالكتروني")


def _find_header(rows):
    for i, r in enumerate(rows[:15]):
        keys = [_hkey(c) for c in r]
        if "الاسم" in keys and "المهمة" in keys:
            return i, keys
    return None, None


def _col_index(keys):
    idx = {}
    for i, k in enumerate(keys):
        if k == "الاسم":
            idx.setdefault("name", i)
        elif k.startswith("رقم الملف") or k == "الرقم الوظيفي":
            idx.setdefault("file", i)
        elif k.startswith("رقم الهاتف") or k == "الهاتف":
            idx.setdefault("phone", i)
        elif k == "المادة":
            idx.setdefault("subject", i)
        elif k in ("الوظيفة", "المسمى الوظيفي"):
            idx.setdefault("job", i)
        elif k.startswith("البريد"):
            idx.setdefault("email", i)
        elif k == "المهمة":
            idx.setdefault("role", i)
    return idx


def parse_team_file(data, team_id):
    """يعيد (صفوف الأعضاء، اسم الورقة، ملاحظات). يرفع ValueError عند خطأ في الملف."""
    from schools.students import StudentFileError, read_workbook

    try:
        sheets = read_workbook(data)
    except StudentFileError as e:
        raise ValueError(str(e))
    valid = []
    for name, rows in sheets.items():
        hi, keys = _find_header(rows)
        if hi is not None:
            valid.append((name, rows, hi, keys))
    if not valid:
        raise ValueError("لم أجد في الملف جدولًا بعناوين الأعمدة (الاسم … المهمة) في الصف الأول.")
    notes = []
    # ملف الفرق الأربعة كاملًا: تؤخذ ورقة هذا الفريق
    if len(valid) >= 4:
        sheet = valid[team_id - 1]
        notes.append(f"الملف يحتوي {len(valid)} أوراق، فأُخذت الورقة رقم {team_id} «{sheet[0]}» الخاصة بهذا الفريق.")
    else:
        sheet = valid[0]
        if len(valid) > 1:
            notes.append(f"الملف يحتوي أكثر من ورقة، فأُخذت الورقة الأولى «{sheet[0]}».")
    name, rows, hi, keys = sheet
    idx = _col_index(keys)
    missing = [h for k, h in (("name", "الاسم"), ("file", "رقم الملف"), ("role", "المهمة")) if k not in idx]
    if missing:
        raise ValueError("أعمدة مطلوبة غير موجودة: " + "، ".join(missing))

    def cell(r, k):
        i = idx.get(k)
        return r[i] if i is not None and i < len(r) else ""

    out, errors, seen, skipped_sup = [], [], set(), 0
    for n, r in enumerate(rows[hi + 1:], start=hi + 2):
        nm = _clean(cell(r, "name"))
        if not nm or nm in ("_", "-"):
            continue
        if nm.startswith("#") or nm.startswith("="):
            raise ValueError(f"الصف {n}: الخلية تحتوي معادلة أو خطأ ({nm[:20]}). انسخ الجدول والصقه «قيمًا فقط» ثم أعد الرفع.")
        role_txt = _clean(cell(r, "role"))
        role = ROLE_MAP.get(role_txt)
        if role is None:
            errors.append(f"الصف {n}: مهمة غير معروفة «{role_txt or 'فارغة'}» للعضو {nm}.")
            continue
        if role == "supervisor":
            skipped_sup += 1
            continue
        fn = _num(cell(r, "file"))
        if not fn:
            errors.append(f"الصف {n}: رقم الملف فارغ للعضو {nm}.")
            continue
        if fn in seen:
            errors.append(f"الصف {n}: رقم الملف {fn} مكرر ({nm}).")
            continue
        seen.add(fn)
        subject = _clean(cell(r, "subject")).replace("ـ", "").strip()
        job = _clean(cell(r, "job"))
        out.append({
            "name": nm, "file": fn, "phone": _num(cell(r, "phone")),
            "subject": subject, "job": job, "spec": subject or job,
            "email": _clean(cell(r, "email")), "role": role,
        })
    if skipped_sup:
        notes.append("صف المشرف العام لا يُستورد ضمن الفريق (حسابه مستقل).")
    leaders = [r["name"] for r in out if r["role"] == "leader"]
    if len(leaders) > 1:
        errors.append("يوجد أكثر من رئيس للفريق في الملف: " + "، ".join(leaders))
    if not out and not errors:
        errors.append("لا توجد صفوف أعضاء في الجدول.")
    if errors:
        raise ValueError(" · ".join(errors))
    return out, name, notes


# ---------- خطة التغيير ----------
def _name_key(name):
    from members.management.commands.apply_team_lists import name_key

    return name_key(name)


def build_plan(rows, team_id, user):
    members = list(TeamMember.objects.all())
    by_fn = {_num(m.file_number): m for m in members if m.file_number}
    file_numbers = {r["file"] for r in rows}
    me = MemberAccess.objects.filter(user=user).values_list("member_id", flat=True).first()
    used, plan = set(), []
    for order, r in enumerate(rows, start=1):
        m = by_fn.get(r["file"])
        how = ""
        if m is None:
            key = _name_key(r["name"])
            cands = [x for x in members if x.team == team_id and x.pk not in used
                     and _num(x.file_number) not in file_numbers and _name_key(x.name) == key]
            if len(cands) == 1:
                m, how = cands[0], f"تصحيح رقم الملف {cands[0].file_number} ← {r['file']}"
        if m is not None and m.role == "supervisor":
            raise ValueError(f"رقم الملف {r['file']} خاص بالمشرف العام ولا يمكن إضافته عضوًا في فريق.")
        if m is not None:
            used.add(m.pk)
        changes = []
        if m is None:
            kind = "new"
        else:
            if m.team != team_id:
                kind = "moved"
                changes.append(f"من {TEAM_NAMES.get(m.team, '—')}")
            else:
                kind = "same"
            if m.role != r["role"]:
                changes.append(f"الدور: {ROLE_NAMES.get(m.role, m.role)} ← {ROLE_NAMES[r['role']]}")
            if _clean(m.name) != r["name"]:
                changes.append("الاسم")
            if (m.phone or "") != r["phone"] and r["phone"]:
                changes.append("الهاتف")
            if (m.specialization or "") != r["spec"] and r["spec"]:
                changes.append("المادة/الوظيفة")
            if how:
                changes.append(how)
            if kind == "same" and changes:
                kind = "updated"
        plan.append({"row": r, "member": m, "kind": kind, "changes": changes, "order": order})
    removed = [m for m in members if m.team == team_id and m.pk not in used]
    if me and any(m.pk == me for m in removed):
        raise ValueError("اسمك (رقم ملفك) غير موجود في الملف، والاستيراد يحذف من ليس فيه. أضف نفسك إلى الجدول بمهمتك ثم أعد الرفع.")
    return plan, removed, []


# ---------- الصفحات ----------
@login_required(login_url="/login/")
def team_import(request, team_id):
    _guard(request, team_id)
    back = reverse("team_accounts", args=[team_id])

    if request.method == "GET":
        if request.GET.get("template"):
            return _template_file(team_id)
        return redirect(back)

    step = request.POST.get("step", "preview")
    if step == "cancel":
        request.session.pop(SESSION_KEY, None)
        messages.info(request, "أُلغي الاستيراد ولم يتغير شيء.")
        return redirect(back)

    if step == "apply":
        saved = request.session.get(SESSION_KEY) or {}
        if saved.get("team") != team_id or not saved.get("rows"):
            messages.error(request, "انتهت صلاحية المعاينة، ارفع الملف مرة أخرى.")
            return redirect(back)
        try:
            result = _apply(request, team_id, saved["rows"])
        except ValueError as e:
            messages.error(request, str(e))
            return redirect(back)
        request.session.pop(SESSION_KEY, None)
        msg = (f"✔ تم استيراد {TEAM_NAMES[team_id]}: {result['total']} عضوًا — "
               f"جدد {result['new']}، منقولون من فرق أخرى {result['moved']}، محدَّثون {result['updated']}، "
               f"محذوفون {result['removed']}.")
        messages.success(request, msg)
        if result["accounts"]:
            messages.info(request, "حسابات جديدة (اسم المستخدم = رقم الملف، بكلمة المرور الافتراضية ويُطلب تغييرها عند أول دخول): "
                          + "، ".join(result["accounts"]))
        return redirect(back)

    # معاينة
    f = request.FILES.get("file")
    if not f:
        messages.error(request, "اختر ملف Excel أولًا.")
        return redirect(back)
    if not f.name.lower().endswith((".xlsx", ".xlsm")):
        messages.error(request, "الملف يجب أن يكون بصيغة Excel (xlsx).")
        return redirect(back)
    try:
        rows, sheet, notes = parse_team_file(f.read(), team_id)
        plan, removed, kept_self = build_plan(rows, team_id, request.user)
    except ValueError as e:
        messages.error(request, f"تعذر قراءة الملف: {e}")
        return redirect(back)
    request.session[SESSION_KEY] = {"team": team_id, "rows": rows}
    from forms_library.models import PhysicsAudit

    rem = []
    for m in removed:
        acc = MemberAccess.objects.filter(member=m).first()
        rem.append({"member": m, "role": ROLE_NAMES.get(m.role, m.role),
                    "forms": PhysicsAudit.objects.filter(examiner_id=acc.user_id).count() if acc else 0})
    for p in plan:
        p["role_name"] = ROLE_NAMES[p["row"]["role"]]
    counts = {k: sum(1 for p in plan if p["kind"] == k) for k in ("new", "moved", "updated", "same")}
    return render(request, "members/team_import_preview.html", {
        "team": {"name": "استيراد أعضاء " + TEAM_NAMES[team_id], "scope": "معاينة قبل التنفيذ"},
        "page_title": "استيراد أعضاء الفريق",
        "team_id": team_id,
        "team_name": TEAM_NAMES[team_id],
        "plan": plan,
        "removed": rem,
        "kept_self": kept_self,
        "counts": counts,
        "sheet": sheet,
        "notes": notes,
        "file_name": f.name,
    })


def _apply(request, team_id, rows):
    from .system_admin import _default_password

    User = get_user_model()
    plan, removed, _kept = build_plan(rows, team_id, request.user)
    res = {"total": len(plan), "new": 0, "moved": 0, "updated": 0, "removed": 0, "accounts": []}
    with transaction.atomic():
        # الحذف أولًا حتى لا يتعارض رئيس الفريق القديم مع الجديد
        for m in removed:
            access = MemberAccess.objects.select_related("user").filter(member=m).first()
            if access:
                if access.user.is_superuser:
                    continue
                user = access.user
                access.delete()
                user.is_active = False
                user.save(update_fields=["is_active"])
            m.delete()
            res["removed"] += 1
        for p in plan:
            r, m = p["row"], p["member"]
            if p["kind"] in res and p["kind"] != "total":
                res[p["kind"]] += 1
            if m is None:
                m = TeamMember()
            m.name, m.file_number, m.phone = r["name"], r["file"], r["phone"]
            m.specialization = r["spec"]
            m.team, m.role, m.list_order = team_id, r["role"], p["order"]
            m.save()
            access = MemberAccess.objects.select_related("user").filter(member=m).first()
            if access is None:
                user = User.objects.filter(username=r["file"]).first()
                if user is not None:
                    if MemberAccess.objects.filter(user=user).exists():
                        raise ValueError(f"اسم المستخدم {r['file']} مرتبط بعضو آخر.")
                    user.is_active = True
                    user.set_password(_default_password())
                    if r["email"]:
                        user.email = r["email"]
                    user.save()
                else:
                    user = User.objects.create_user(username=r["file"], password=_default_password(),
                                                    email=r["email"], is_active=True)
                MemberAccess.objects.create(user=user, member=m, must_change_password=True,
                                            credentials_delivered=True)
                res["accounts"].append(f"{r['name']} ({r['file']})")
            else:
                user, fields = access.user, []
                if r["email"] and user.email != r["email"]:
                    user.email = r["email"]; fields.append("email")
                if not user.is_superuser and user.username != r["file"] and \
                        not User.objects.filter(username=r["file"]).exclude(pk=user.pk).exists():
                    user.username = r["file"]; fields.append("username")
                if fields:
                    user.save(update_fields=fields)
    try:
        log_action("update", target_type="أعضاء الفريق", target_id=team_id, team=team_id,
                   description=f"استيراد أعضاء {TEAM_NAMES[team_id]} من Excel: {res['total']} عضوًا، "
                               f"جدد {res['new']}، محذوفون {res['removed']}")
    except Exception:
        pass
    return res


def _template_file(team_id):
    from .visit_plan_export import S_HEAD, S_TEXT, _sheet, _workbook

    rows = [[(h, S_HEAD) for h in HEADERS],
            [("مثال: الاسم الثلاثي", S_TEXT), ("16100000", S_TEXT), ("99000000", S_TEXT), ("الفيزياء", S_TEXT),
             ("مشرف مادة", S_TEXT), ("name@moe.om", S_TEXT), ("عضو", S_TEXT)]]
    data = _workbook([("أعضاء الفريق", _sheet(rows, [32, 13, 13, 18, 30, 28, 12], head_row=1))])
    resp = HttpResponse(data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="team{team_id}_members_template.xlsx"'
    return resp
