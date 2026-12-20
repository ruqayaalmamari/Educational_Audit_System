"""
استمارة غير المستكمل لأدوات التقويم المستمر — نسخة إلكترونية:
تُنشأ لكل طالب، وتُعبّأ في الصفحة نفسها (تُحفظ فورًا)، وكل خانة توقيع
إما إلكترونية (لوحة توقيع) أو ورقية (تُترك فارغة ليوقّع عليها في النسخة المطبوعة).
"""

import base64
import json
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

ROWS = 5          # عدد أدوات التقويم في الاستمارة الرسمية
ACTIONS = [       # الإجراءات المتبعة مع الطالب لكل أداة
    "تواصل المعلم مع الطالب/ـة.",
    "تواصل المدرسة مع ولي أمر الطالب/ـة.",
    "أخرى",
]
SIGNERS = [("teacher", "معلم المادة"), ("senior", "المعلم الأول"), ("principal", "مدير المدرسة")]
SUBJECTS = [
    "التربية الإسلامية", "اللغة العربية", "الرياضيات المتقدمة", "الرياضيات الأساسية",
    "اللغة الإنجليزية", "مهارات اللغة الإنجليزية", "الأحياء", "الفيزياء", "الكيمياء",
    "العلوم البيئية", "هذا وطني", "الجغرافيا والتقنيات الحديثة", "العالم من حولي",
    "تقنية المعلومات", "الفنون التشكيلية", "المهارات الموسيقية", "الرياضة المدرسية",
]
GRADES = ["الثاني عشر"]


def tools_map():
    """أدوات التقويم لكل مادة (بأسماء المواد كما تظهر في الاختيار) — نفس أدوات استمارة الفحص والتدقيق."""
    from forms_library.models import PhysicsAudit
    from forms_library.subject_forms import get_subject_tools

    from .materials_receipt import COLUMNS

    keys = {}
    for key, label in list(PhysicsAudit.SUBJECT_CHOICES) + list(COLUMNS):
        keys.setdefault(label, key)
    out = {}
    for label, key in keys.items():
        names = []
        for tool in get_subject_tools(key):
            name = tool[0]
            if name not in names:
                names.append(name)
        out[label] = names
    return out


def subjects_for(team_id):
    """مواد الاختيار: فرق المدارس الخاصة تضم أيضًا المواد ثنائية اللغة وفروع الإنجليزية وغيرها."""
    from forms_library.models import PhysicsAudit

    from .views import TEAMS

    team = next((t for t in TEAMS if t["id"] == team_id), {})
    if "الخاصة" not in team.get("scope", ""):
        return SUBJECTS
    return [label for _, label in PhysicsAudit.SUBJECT_CHOICES]


def _blank_rows():
    return [
        {"tool": "", "status": "", "other": "", "f": [{"date": ""} for _ in ACTIONS]}
        for _ in range(ROWS)
    ]


def _norm_rows(rows):
    base = _blank_rows()
    for i, r in enumerate((rows or [])[:ROWS]):
        if not isinstance(r, dict):
            continue
        b = base[i]
        b["tool"] = str(r.get("tool") or "")
        b["status"] = r.get("status") if r.get("status") in ("y", "n") else ""
        b["other"] = str(r.get("other") or "")
        for j, f in enumerate((r.get("f") or [])[:len(ACTIONS)]):
            if isinstance(f, dict):
                b["f"][j]["date"] = str(f.get("date") or "")
    return base


def _valid_slot(slot):
    if slot in dict(SIGNERS):
        return True
    # r0a1s / r4a2p
    return (
        len(slot) == 5 and slot[0] == "r" and slot[1].isdigit() and int(slot[1]) < ROWS
        and slot[2] == "a" and slot[3].isdigit() and int(slot[3]) < len(ACTIONS)
        and slot[4] in "sp"
    )


def _can_delete(user, form, team_id):
    from .visit_plan import can_edit_plan

    return form.created_by_id == user.id or can_edit_plan(user, team_id)


@login_required
def incomplete_forms(request, team_id):
    """قائمة استمارات غير المستكملين للفريق في الفصل، وإنشاء استمارة جديدة."""
    from schools.models import School

    from .audit import log_action
    from .models import IncompleteToolsForm
    from .views import _report_query, _require_team_access, _zero_period

    _require_team_access(request, team_id)
    data, year = _zero_period(request, team_id)
    period = {"team": team_id, "academic_year": year, "semester": data["semester"]}
    query = urlencode({"year": data["academic_year"], "semester": data["semester"]})

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            name = request.POST.get("student_name", "").strip()
            if not name:
                messages.error(request, "اكتب اسم الطالب.")
            else:
                form = IncompleteToolsForm.objects.create(
                    **period,
                    school_name=request.POST.get("school_name", "").strip()[:255],
                    student_name=name[:255],
                    grade=request.POST.get("grade", "").strip()[:50],
                    section=request.POST.get("section", "").strip()[:20],
                    subject=request.POST.get("subject", "").strip()[:150],
                    rows=_blank_rows(),
                    created_by=request.user,
                )
                log_action("create", target_type="استمارة غير المستكمل", target_id=form.pk,
                           description=f"{name} – {form.subject}", team=team_id)
                return redirect(f"{reverse('incomplete_form_edit', args=[team_id, form.pk])}?{query}")
        elif action == "delete":
            form = IncompleteToolsForm.objects.filter(pk=request.POST.get("id"), team=team_id).first()
            if form and _can_delete(request.user, form, team_id):
                log_action("delete", target_type="استمارة غير المستكمل", target_id=form.pk,
                           description=f"{form.student_name} – {form.subject}", team=team_id)
                form.delete()
                messages.success(request, "حُذفت الاستمارة.")
        return redirect(f"{reverse('incomplete_forms', args=[team_id])}?{query}")

    forms = list(IncompleteToolsForm.objects.filter(**period).prefetch_related("signatures"))
    total_slots = len(SIGNERS)
    for f in forms:
        rows = _norm_rows(f.rows)
        f.tools_count = sum(1 for r in rows if r["tool"].strip())
        sigs = {s.slot for s in f.signatures.all()}
        f.signed_footer = sum(1 for k, _ in SIGNERS if k in sigs)
        f.footer_total = total_slots
        f.can_delete = _can_delete(request.user, f, team_id)

    groups = {}
    for f in forms:
        groups.setdefault(f.school_name or "— بدون مدرسة —", []).append(f)

    school_names = sorted(
        set(School.objects.filter(team=team_id).values_list("name", flat=True))
        | {f.school_name for f in forms if f.school_name}
    )
    return render(request, "dashboard/incomplete_forms.html", {
        **data,
        "query": _report_query(data),
        "team_id": team_id,
        "groups": sorted(groups.items()),
        "forms_count": len(forms),
        "school_names": school_names,
        "subjects": subjects_for(team_id),
        "grades": GRADES,
    })


@login_required
def incomplete_form_edit(request, team_id, pk):
    """الاستمارة نفسها: تعبئة فورية وتوقيعات إلكترونية أو ورقية، وطباعة A4."""
    from schools.models import School

    from .audit import log_action
    from .models import IncompleteSignature, IncompleteToolsForm
    from .views import _grade_report_data, _require_team_access

    _require_team_access(request, team_id)
    form = get_object_or_404(IncompleteToolsForm, pk=pk, team=team_id)

    if request.method == "POST":
        try:
            p = json.loads(request.body or "{}")
        except ValueError:
            return JsonResponse({"ok": False}, status=400)

        if "sig" in p:
            slot, mode = str(p.get("sig") or ""), p.get("mode", "")
            if not _valid_slot(slot):
                return JsonResponse({"ok": False}, status=400)
            if mode == "":
                IncompleteSignature.objects.filter(form=form, slot=slot).delete()
                return JsonResponse({"ok": True})
            if mode == "electronic":
                raw_uri = str(p.get("data") or "")
                prefix = "data:image/png;base64,"
                try:
                    raw = base64.b64decode(raw_uri[len(prefix):], validate=True) if raw_uri.startswith(prefix) else b""
                except Exception:
                    raw = b""
                if not (raw.startswith(b"\x89PNG") and 200 < len(raw) <= 600 * 1024):
                    return JsonResponse({"ok": False, "error": "توقيع غير صالح"}, status=400)
                IncompleteSignature.objects.update_or_create(
                    form=form, slot=slot,
                    defaults={"mode": "electronic", "image": raw, "signed_at": timezone.now(),
                              "signed_by": request.user},
                )
            elif mode == "paper":
                IncompleteSignature.objects.update_or_create(
                    form=form, slot=slot,
                    defaults={"mode": "paper", "image": None, "signed_at": None, "signed_by": request.user},
                )
            else:
                return JsonResponse({"ok": False}, status=400)
            form.save(update_fields=["updated_at"])
            return JsonResponse({"ok": True})

        field, value = p.get("field", ""), p.get("value", "")
        value = str(value if value is not None else "")
        if field in ("school_name", "student_name", "grade", "section", "subject"):
            if field == "student_name" and not value.strip():
                return JsonResponse({"ok": False, "error": "اسم الطالب مطلوب"}, status=400)
            setattr(form, field, value.strip()[:255])
        elif field in dict(SIGNERS):
            signers = dict(form.signers or {})
            signers[field] = value.strip()[:150]
            form.signers = signers
        elif field.startswith("row."):
            # row.<i>.tool | row.<i>.status | row.<i>.other | row.<i>.date.<j>
            parts = field.split(".")
            try:
                i = int(parts[1])
            except (IndexError, ValueError):
                return JsonResponse({"ok": False}, status=400)
            if not 0 <= i < ROWS:
                return JsonResponse({"ok": False}, status=400)
            rows = _norm_rows(form.rows)
            key = parts[2] if len(parts) > 2 else ""
            if key in ("tool", "other"):
                rows[i][key] = value[:300]
            elif key == "status" and value in ("", "y", "n"):
                rows[i]["status"] = value
            elif key == "date" and len(parts) == 4 and parts[3].isdigit() and int(parts[3]) < len(ACTIONS):
                rows[i]["f"][int(parts[3])]["date"] = value[:20]
            else:
                return JsonResponse({"ok": False}, status=400)
            form.rows = rows
        else:
            return JsonResponse({"ok": False}, status=400)
        form.save()
        log_action("update", target_type="استمارة غير المستكمل", target_id=form.pk,
                   description=f"{form.student_name} – {form.subject}", team=team_id)
        return JsonResponse({"ok": True})

    sigs = {}
    for s in form.signatures.all():
        uri = ""
        if s.mode == "electronic" and s.image:
            uri = "data:image/png;base64," + base64.b64encode(bytes(s.image)).decode()
        sigs[s.slot] = {"mode": s.mode, "uri": uri}

    rows = _norm_rows(form.rows)
    view_rows = []
    for i, r in enumerate(rows):
        acts = []
        for j, label in enumerate(ACTIONS):
            acts.append({
                "j": j, "n": j + 1, "label": label, "date": r["f"][j]["date"],
                "s_slot": f"r{i}a{j}s", "p_slot": f"r{i}a{j}p",
                "s": sigs.get(f"r{i}a{j}s", {}), "p": sigs.get(f"r{i}a{j}p", {}),
            })
        view_rows.append({"i": i, "tool": r["tool"], "status": r["status"], "other": r["other"], "acts": acts})

    signers = form.signers or {}
    footer = [
        {"key": k, "label": label, "name": signers.get(k, ""), "sig": sigs.get(k, {})}
        for k, label in SIGNERS
    ]
    data = _grade_report_data(request, team_id)
    school_names = sorted(
        set(School.objects.filter(team=team_id).values_list("name", flat=True)) | {form.school_name} - {""}
    )
    return render(request, "dashboard/incomplete_form.html", {
        **data,
        "team_id": team_id,
        "f": form,
        "rows": view_rows,
        "footer": footer,
        "school_names": school_names,
        "subjects": subjects_for(team_id),
        "tools_map": tools_map(),
        "grades": GRADES,
        "back_query": urlencode({"year": data["academic_year"], "semester": form.semester}),
        "semester_label": "الأول" if form.semester == "first" else "الثاني",
    })
