"""
توثيق الأدلة: صور وملفات مربوطة بالاستمارة (اختياري).
- يرفعها فاحص الاستمارة (أو رئيس الفريق والمقرر والمشرف العام)، ملفًا أو أكثر، أو بالتقاط صورة مباشرة.
- تُحفظ في مجلد البيانات خارج الموقع، ولا تُعرض إلا لمن يحق له الاطلاع على الاستمارة.
- صندوق الأدلة: كل أدلة الفريق مرتبة حسب المدرسة ثم الاستمارة، مع تصفية.
"""

import mimetypes
import os
from collections import OrderedDict

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q, Sum
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

MAX_FILE = 25 * 1024 * 1024
MAX_FILES_PER_FORM = 60
ALLOWED_EXT = {
    ".jpg": "image", ".jpeg": "image", ".png": "image", ".webp": "image", ".gif": "image", ".heic": "image",
    ".pdf": "pdf",
    ".doc": "doc", ".docx": "doc", ".txt": "doc", ".rtf": "doc", ".ppt": "doc", ".pptx": "doc",
    ".xls": "sheet", ".xlsx": "sheet", ".csv": "sheet",
}
KIND_ICON = {"image": "🖼", "pdf": "📕", "doc": "📄", "sheet": "📊", "other": "📎"}


def _can_view(user, audit):
    if not user.is_authenticated:
        return False
    if user.is_superuser or audit.examiner_id == user.id:
        return True
    from members.access import can_follow_team

    from .signatures import is_team_leader

    return can_follow_team(user, audit.team) or is_team_leader(user, audit.team)


_can_edit = _can_view  # الرفع والحذف لنفس الفئة: فاحص الاستمارة ومن يتابع الفريق


def _audit(request, audit_id):
    from forms_library.models import PhysicsAudit

    audit = get_object_or_404(PhysicsAudit.objects.select_related("school"), pk=audit_id)
    if not _can_view(request.user, audit):
        raise PermissionDenied("الأدلة متاحة لفاحص الاستمارة ورئيس الفريق والمقرر")
    return audit


def _names(user_ids):
    from members.models import MemberAccess

    return dict(MemberAccess.objects.filter(user_id__in=user_ids).values_list("user_id", "member__name"))


def _size_label(n):
    if n >= 1024 * 1024:
        return f"{n / 1024 / 1024:.1f} م.ب"
    return f"{max(1, round(n / 1024))} ك.ب"


def _item(e, names, user):
    return {
        "id": e.id,
        "name": e.original_name,
        "kind": e.kind,
        "icon": KIND_ICON.get(e.kind, "📎"),
        "size": _size_label(e.size),
        "note": e.note,
        "at": timezone.localtime(e.uploaded_at).strftime("%Y/%m/%d %H:%M"),
        "by": names.get(e.uploaded_by_id, ""),
        "url": reverse("evidence_file", args=[e.id]),
        "can_delete": bool(user.is_superuser or e.uploaded_by_id == user.id or _can_edit(user, e.audit)),
    }


def evidence_counts(forms):
    """عدد الأدلة لكل استمارة في القائمة (للعلامة على الزر)."""
    from forms_library.models import AuditEvidence

    ids = [f.id for f in forms]
    try:
        counts = dict(
            AuditEvidence.objects.filter(audit_id__in=ids).values_list("audit_id").annotate(n=Count("id"))
        )
    except Exception:  # noqa: BLE001 — قبل تحديث قاعدة البيانات
        counts = {}
    for f in forms:
        f.evidence_count = counts.get(f.id, 0)


# ------------------------------------------------------------------
# نافذة أدلة الاستمارة
# ------------------------------------------------------------------
@login_required(login_url="/login/")
def evidence_list(request, audit_id):
    audit = _audit(request, audit_id)
    items = list(audit.evidence.all())
    names = _names({e.uploaded_by_id for e in items})
    return JsonResponse({
        "title": f"{audit.get_subject_display()} – {audit.teacher_name} – {audit.school.name if audit.school_id else ''}",
        "can_edit": _can_edit(request.user, audit),
        "max_mb": MAX_FILE // (1024 * 1024),
        "items": [_item(e, names, request.user) for e in items],
    })


@login_required(login_url="/login/")
@require_POST
def evidence_upload(request, audit_id):
    from forms_library.models import AuditEvidence

    audit = _audit(request, audit_id)
    if not _can_edit(request.user, audit):
        raise PermissionDenied
    files = request.FILES.getlist("files")
    note = (request.POST.get("note") or "").strip()[:300]
    if not files:
        return JsonResponse({"ok": False, "error": "لم يُختر أي ملف"}, status=400)
    existing = audit.evidence.count()
    saved, rejected = [], []
    for f in files:
        ext = os.path.splitext(f.name)[1].lower()
        kind = ALLOWED_EXT.get(ext)
        if kind is None:
            rejected.append(f"{f.name}: نوع غير مسموح")
            continue
        if f.size > MAX_FILE:
            rejected.append(f"{f.name}: أكبر من {MAX_FILE // (1024 * 1024)} م.ب")
            continue
        if existing + len(saved) >= MAX_FILES_PER_FORM:
            rejected.append(f"{f.name}: تجاوز الحد ({MAX_FILES_PER_FORM} ملفًا لكل استمارة)")
            continue
        e = AuditEvidence(
            audit=audit,
            original_name=os.path.basename(f.name)[:255] or "دليل",
            content_type=(f.content_type or mimetypes.guess_type(f.name)[0] or "")[:120],
            kind=kind,
            size=f.size,
            note=note,
            uploaded_by=request.user,
        )
        e.file.save(f.name, f, save=False)
        e.save()
        saved.append(e)
    if saved:
        try:
            from .audit import log_action

            log_action(
                "create",
                target_type="أدلة استمارة",
                target_id=audit.pk,
                description=f"توثيق {len(saved)} دليل للاستمارة: {audit}",
                team=audit.team,
            )
        except Exception:
            pass
    names = _names({request.user.id})
    return JsonResponse({
        "ok": bool(saved),
        "saved": [_item(e, names, request.user) for e in saved],
        "rejected": rejected,
    })


@login_required(login_url="/login/")
def evidence_file(request, evidence_id):
    from forms_library.models import AuditEvidence

    e = get_object_or_404(AuditEvidence.objects.select_related("audit"), pk=evidence_id)
    if not _can_view(request.user, e.audit):
        raise PermissionDenied
    try:
        fh = e.file.open("rb")
    except (FileNotFoundError, OSError):
        raise Http404("الملف غير موجود في مجلد البيانات")
    inline = e.kind in ("image", "pdf") and not request.GET.get("download")
    response = FileResponse(
        fh, as_attachment=not inline, filename=e.original_name,
        content_type=e.content_type or mimetypes.guess_type(e.original_name)[0] or "application/octet-stream",
    )
    response["Cache-Control"] = "private, max-age=3600"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required(login_url="/login/")
@require_POST
def evidence_delete(request, evidence_id):
    from forms_library.models import AuditEvidence

    e = get_object_or_404(AuditEvidence.objects.select_related("audit"), pk=evidence_id)
    if not (request.user.is_superuser or e.uploaded_by_id == request.user.id or _can_edit(request.user, e.audit)):
        raise PermissionDenied
    name, audit = e.original_name, e.audit
    try:
        e.file.delete(save=False)
    except Exception:
        pass
    e.delete()
    try:
        from .audit import log_action

        log_action("delete", target_type="أدلة استمارة", target_id=audit.pk,
                   description=f"حذف دليل «{name}» من الاستمارة: {audit}", team=audit.team)
    except Exception:
        pass
    return JsonResponse({"ok": True})


@login_required(login_url="/login/")
@require_POST
def evidence_note(request, evidence_id):
    from forms_library.models import AuditEvidence

    e = get_object_or_404(AuditEvidence.objects.select_related("audit"), pk=evidence_id)
    if not _can_edit(request.user, e.audit):
        raise PermissionDenied
    e.note = (request.POST.get("note") or "").strip()[:300]
    e.save(update_fields=["note"])
    return JsonResponse({"ok": True, "note": e.note})


# ------------------------------------------------------------------
# صندوق الأدلة
# ------------------------------------------------------------------
@login_required(login_url="/login/")
def evidence_box(request, team_id):
    from forms_library.models import AuditEvidence, PhysicsAudit
    from members.access import can_access_team, can_follow_team
    from members.models import MemberAccess

    if team_id not in (1, 2, 3, 4):
        raise Http404
    user = request.user
    if not user.is_superuser:
        access = MemberAccess.objects.filter(user=user).first()
        if access is None or not can_access_team(access, team_id):
            raise PermissionDenied("لا تملك صلاحية الاطلاع على أدلة هذا الفريق")
    follower = user.is_superuser or can_follow_team(user, team_id)

    qs = AuditEvidence.objects.filter(audit__team=team_id).select_related("audit", "audit__school")
    if not follower:
        qs = qs.filter(audit__examiner=user)

    # خيارات التصفية (قبل التصفية)
    base = list(qs.values_list("audit__school_id", "audit__school__name", "audit__subject", "audit__examiner_id").distinct())
    subject_names = dict(PhysicsAudit.SUBJECT_CHOICES)
    schools = sorted({(s, n) for s, n, _, _ in base if s}, key=lambda x: x[1] or "")
    subjects = sorted({(k, subject_names.get(k, k)) for _, _, k, _ in base}, key=lambda x: x[1])
    ex_names = _names({e for _, _, _, e in base})
    examiners = sorted({(e, ex_names.get(e, "")) for _, _, _, e in base}, key=lambda x: x[1])

    f = {k: request.GET.get(k, "") for k in ("school", "subject", "examiner", "kind", "q")}
    if f["school"].isdigit():
        qs = qs.filter(audit__school_id=int(f["school"]))
    if f["subject"]:
        qs = qs.filter(audit__subject=f["subject"])
    if f["examiner"].isdigit():
        qs = qs.filter(audit__examiner_id=int(f["examiner"]))
    if f["kind"] == "image":
        qs = qs.filter(kind="image")
    elif f["kind"] == "files":
        qs = qs.exclude(kind="image")
    if f["q"]:
        qs = qs.filter(Q(audit__teacher_name__icontains=f["q"]) | Q(original_name__icontains=f["q"]) | Q(note__icontains=f["q"]))

    items = list(qs.order_by("audit__school__name", "audit__teacher_name", "audit_id", "uploaded_at"))
    names = _names({e.uploaded_by_id for e in items} | {e.audit.examiner_id for e in items})

    # مدرسة ← استمارة ← أدلة
    groups = OrderedDict()
    for e in items:
        a = e.audit
        sk = a.school_id or 0
        school = groups.setdefault(sk, {"name": a.school.name if a.school_id else "—", "forms": OrderedDict(), "count": 0})
        form = school["forms"].setdefault(a.id, {
            "audit": a,
            "subject": a.get_subject_display(),
            "examiner": names.get(a.examiner_id, ""),
            "images": [], "files": [],
        })
        it = _item(e, names, user)
        (form["images"] if e.kind == "image" else form["files"]).append(it)
        school["count"] += 1
    for g in groups.values():
        g["forms"] = list(g["forms"].values())

    totals = qs.aggregate(n=Count("id"), size=Sum("size"))
    from .approvals import _team

    return render(request, "dashboard/evidence_box.html", {
        "team_id": team_id,
        "team": _team(team_id),
        "page_title": "صندوق الأدلة",
        "groups": list(groups.values()),
        "filters": f,
        "schools": schools, "subjects": subjects, "examiners": examiners,
        "total": totals["n"] or 0,
        "total_size": _size_label(totals["size"] or 0) if totals["size"] else "0",
        "images_count": sum(1 for e in items if e.kind == "image"),
        "forms_count": len({e.audit_id for e in items}),
        "follower": follower,
    })
