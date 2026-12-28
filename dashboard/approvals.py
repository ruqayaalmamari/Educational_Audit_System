"""صفحة اعتماد الاستمارات لرئيس الفريق (كل المواد في مكان واحد)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .signatures import is_team_leader, signature_bytes, team_leader_user


def _team(team_id):
    from .views import TEAMS

    team = next((t for t in TEAMS if t["id"] == team_id), None)
    if team is None:
        raise Http404("الفريق غير موجود")
    return team


def pending_count(team_id):
    from forms_library.models import PhysicsAudit

    return PhysicsAudit.objects.filter(
        team=team_id, approved_at__isnull=True, returned_at__isnull=True, teacher_refused_at__isnull=True
    ).count()


def _edited_after_approval(audit_ids):
    """الاستمارات التي اعتُمدت ثم عُدّلت فأُلغي اعتمادها تلقائيًا."""
    from .models import ActivityLog

    last = {}
    logs = (
        ActivityLog.objects.filter(
            target_type="اعتماد استمارة",
            target_id__in=[str(i) for i in audit_ids],
        )
        .order_by("created_at", "id")
        .values_list("target_id", "description")
    )
    for target_id, description in logs:
        last[target_id] = description.startswith("اعتماد:")
    return {int(k) for k, approved in last.items() if approved}


@login_required(login_url="/login/")
def approvals_page(request, team_id):
    from forms_library.models import PhysicsAudit
    from members.models import MemberAccess

    team = _team(team_id)
    if not is_team_leader(request.user, team_id):
        raise PermissionDenied("صفحة الاعتماد متاحة لرئيس الفريق فقط")

    all_audits = PhysicsAudit.objects.filter(team=team_id)
    total = all_audits.count()
    approved_total = all_audits.filter(approved_at__isnull=False).count()
    returned_total = all_audits.filter(returned_at__isnull=False).count()

    tab = request.GET.get("tab", "pending")
    subject = request.GET.get("subject", "")
    examiner = request.GET.get("examiner", "")
    school = request.GET.get("school", "")

    audits = all_audits.select_related("school")
    if tab == "approved":
        audits = audits.filter(approved_at__isnull=False).order_by("-approved_at")
    elif tab == "returned":
        audits = audits.filter(returned_at__isnull=False).order_by("-returned_at")
    else:
        tab = "pending"
        audits = audits.filter(approved_at__isnull=True, returned_at__isnull=True, teacher_refused_at__isnull=True).order_by("-updated_at")
    if subject:
        audits = audits.filter(subject=subject)
    if examiner.isdigit():
        audits = audits.filter(examiner_id=int(examiner))
    if school.isdigit():
        audits = audits.filter(school_id=int(school))

    audits = list(audits[:500])

    names = dict(
        MemberAccess.objects.filter(member__team=team_id)
        .values_list("user_id", "member__name")
    )
    edited = _edited_after_approval([a.id for a in audits]) if tab == "pending" else set()

    for audit in audits:
        audit.examiner_display = names.get(audit.examiner_id, "")
        audit.approver_display = names.get(audit.approved_by_id, "") or (
            "مدير النظام" if audit.approved_by_id else ""
        )
        audit.edited_after_approval = audit.id in edited

    # إرسال نسخة من الاستمارة المعتمدة للمدرسة (بريد / واتساب)
    from .school_send import contacts_for, email_configured
    contacts_for(audits)

    # خيارات التصفية من استمارات الفريق
    base = all_audits.values_list("subject", "examiner_id", "school_id", "school__name")
    subjects, examiners, schools = set(), set(), {}
    for subj, ex, sid, sname in base:
        subjects.add(subj)
        examiners.add(ex)
        schools[sid] = sname
    subject_names = dict(PhysicsAudit.SUBJECT_CHOICES)

    return render(request, "dashboard/approvals.html", {
        "team": team,
        "page_title": "اعتماد الاستمارات",
        "audits": audits,
        "tab": tab,
        "filters": {"subject": subject, "examiner": examiner, "school": school},
        "subject_options": sorted(
            ((k, subject_names.get(k, k)) for k in subjects), key=lambda x: x[1]
        ),
        "examiner_options": sorted(
            ((uid, names.get(uid, "")) for uid in examiners), key=lambda x: x[1]
        ),
        "school_options": sorted(schools.items(), key=lambda x: x[1] or ""),
        "total": total,
        "approved_total": approved_total,
        "pending_total": all_audits.filter(approved_at__isnull=True, returned_at__isnull=True, teacher_refused_at__isnull=True).count(),
        "returned_total": returned_total,
        "percent": round(approved_total / total * 100) if total else 0,
        "has_signature": signature_bytes(team_leader_user(team_id)) is not None,
        "query": request.GET.urlencode(),
        "email_ready": email_configured(),
    })


@login_required(login_url="/login/")
@require_POST
def bulk_approval(request, team_id):
    from forms_library.models import PhysicsAudit
    from .audit import log_action

    _team(team_id)
    if not is_team_leader(request.user, team_id):
        raise PermissionDenied("الاعتماد متاح لرئيس الفريق فقط")

    ids = [int(i) for i in request.POST.getlist("ids") if i.isdigit()]
    action = request.POST.get("action", "approve")
    audits = list(PhysicsAudit.objects.filter(team=team_id, pk__in=ids).select_related("school"))

    ajax = request.headers.get("X-Requested-With") == "fetch"
    if not audits:
        if ajax:
            from django.http import JsonResponse

            return JsonResponse({"ok": False, "error": "لم تحدد أي استمارة."}, status=400)
        messages.warning(request, "لم تحدد أي استمارة.")
    else:
        now = timezone.now()
        for audit in audits:
            from .reviews import add_review

            if action == "unapprove":
                PhysicsAudit.objects.filter(pk=audit.pk).update(approved_at=None, approved_by=None)
                prefix = "إلغاء اعتماد: "
                add_review(audit, "unapproved", request.user)
            else:
                PhysicsAudit.objects.filter(pk=audit.pk).update(
                    approved_at=now, approved_by=request.user, returned_at=None
                )
                prefix = "اعتماد: "
                add_review(audit, "approved", request.user)
            log_action(
                "update",
                target_type="اعتماد استمارة",
                target_id=audit.pk,
                description=prefix + str(audit),
                team=team_id,
            )
        if ajax:
            from django.http import JsonResponse

            return JsonResponse({
                "ok": True,
                "count": len(audits),
                "action": action,
                "has_signature": signature_bytes(team_leader_user(team_id)) is not None,
            })
        if action == "unapprove":
            messages.success(request, f"تم إلغاء اعتماد {len(audits)} استمارة.")
        else:
            messages.success(request, f"تم اعتماد {len(audits)} استمارة.")
            if signature_bytes(team_leader_user(team_id)) is None:
                messages.warning(
                    request,
                    "لا يوجد توقيع محفوظ لرئيس الفريق؛ أضفه من صفحة «توقيعي» ليظهر في الاستمارات المعتمدة.",
                )

    next_url = request.POST.get("next", "")
    if not next_url.startswith("/") or next_url.startswith("//"):
        next_url = f"/teams/{team_id}/approvals/"
    return redirect(next_url)
