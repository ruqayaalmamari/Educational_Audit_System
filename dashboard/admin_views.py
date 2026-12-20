"""صفحات مدير النظام: سجل العمليات وسلة المحذوفات."""

from datetime import datetime, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .audit import (
    TRASH_DAYS,
    RestoreError,
    log_action,
    purge_old_records,
    restore_record,
)
from .models import ActivityLog, DeletedRecord

TEAM_NAMES = {
    1: "الفريق الأول",
    2: "الفريق الثاني",
    3: "الفريق الثالث",
    4: "الفريق الرابع",
}

ADMIN_HEADER = {"name": "إدارة النظام", "scope": "صلاحيات مدير النظام"}


def _require_superuser(request):
    if not request.user.is_superuser:
        raise PermissionDenied("هذه الصفحة متاحة لمدير النظام فقط")


def _parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


@login_required(login_url="/login/")
def activity_log(request):
    _require_superuser(request)

    logs = ActivityLog.objects.all()

    q = request.GET.get("q", "").strip()
    action = request.GET.get("action", "")
    target = request.GET.get("type", "")
    team = request.GET.get("team", "")
    date_from = _parse_date(request.GET.get("from"))
    date_to = _parse_date(request.GET.get("to"))

    if q:
        logs = logs.filter(
            Q(username__icontains=q)
            | Q(description__icontains=q)
            | Q(ip__icontains=q)
        )
    if action:
        logs = logs.filter(action=action)
    if target:
        logs = logs.filter(target_type=target)
    if team.isdigit():
        logs = logs.filter(team=int(team))
    if date_from:
        logs = logs.filter(created_at__date__gte=date_from)
    if date_to:
        logs = logs.filter(created_at__date__lte=date_to)

    page = Paginator(logs, 50).get_page(request.GET.get("page"))

    params = request.GET.copy()
    params.pop("page", None)

    today = timezone.localdate()
    stats = {
        "today": ActivityLog.objects.filter(created_at__date=today).count(),
        "deletes_week": ActivityLog.objects.filter(
            action="delete",
            created_at__gte=timezone.now() - timedelta(days=7),
        ).count(),
        "failed_week": ActivityLog.objects.filter(
            action="login_failed",
            created_at__gte=timezone.now() - timedelta(days=7),
        ).count(),
        "trash": DeletedRecord.objects.filter(restored_at__isnull=True).count(),
    }

    return render(request, "dashboard/activity_log.html", {
        "team": ADMIN_HEADER,
        "nav_active": "admin",
        "page": page,
        "query": params.urlencode(),
        "filters": {
            "q": q, "action": action, "type": target, "team": team,
            "from": request.GET.get("from", ""), "to": request.GET.get("to", ""),
        },
        "actions": ActivityLog.ACTION_CHOICES,
        "types": (
            ActivityLog.objects.exclude(target_type="")
            .values_list("target_type", flat=True)
            .distinct()
            .order_by("target_type")
        ),
        "teams": TEAM_NAMES,
        "stats": stats,
    })


@login_required(login_url="/login/")
def trash(request):
    _require_superuser(request)
    purge_old_records()

    show = request.GET.get("show", "deleted")
    records = DeletedRecord.objects.defer("data")
    if show == "restored":
        records = records.filter(restored_at__isnull=False)
    else:
        show = "deleted"
        records = records.filter(restored_at__isnull=True)

    target = request.GET.get("type", "")
    if target:
        records = records.filter(target_type=target)

    now = timezone.now()
    items = []
    for record in records[:500]:
        remaining = TRASH_DAYS - (now - record.deleted_at).days
        items.append({
            "record": record,
            "team_name": TEAM_NAMES.get(record.team, ""),
            "remaining": max(remaining, 0),
        })

    return render(request, "dashboard/trash.html", {
        "team": ADMIN_HEADER,
        "nav_active": "admin",
        "items": items,
        "show": show,
        "type": target,
        "types": (
            DeletedRecord.objects.values_list("target_type", flat=True)
            .distinct()
            .order_by("target_type")
        ),
        "trash_days": TRASH_DAYS,
        "deleted_count": DeletedRecord.objects.filter(restored_at__isnull=True).count(),
        "restored_count": DeletedRecord.objects.filter(restored_at__isnull=False).count(),
    })


@login_required(login_url="/login/")
@require_POST
def trash_restore(request, record_id):
    _require_superuser(request)
    record = get_object_or_404(DeletedRecord, pk=record_id)
    try:
        restore_record(record, request.user)
        messages.success(request, f"تم استرجاع: {record.target_type} – {record.description}")
    except RestoreError as exc:
        messages.error(request, str(exc))
    return redirect("trash")


@login_required(login_url="/login/")
@require_POST
def trash_purge(request, record_id):
    _require_superuser(request)
    record = get_object_or_404(DeletedRecord, pk=record_id)
    log_action(
        "purge",
        target_type=record.target_type,
        target_id=record.object_id,
        description=record.description,
        team=record.team,
    )
    record.delete()
    messages.success(request, "تم الحذف النهائي من السلة.")
    return redirect(request.POST.get("next") or "trash")
