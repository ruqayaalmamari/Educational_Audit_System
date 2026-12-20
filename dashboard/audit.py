"""
سجل العمليات وسلة المحذوفات.

- كل إضافة أو تعديل أو حذف على البيانات المهمة يُسجَّل في ActivityLog
  مع اسم المستخدم ووقت العملية وعنوان الجهاز.
- كل حذف لبيانات مهمة (استمارة، ملف مكتبة، طالب، عضو، مدرسة...) تُحفظ
  نسخة كاملة منه ومن بياناته المرتبطة في DeletedRecord، فيمكن للمدير
  استرجاعه خلال TRASH_DAYS يومًا.
"""

import json
import threading
from datetime import timedelta

from django.contrib.auth.signals import (
    user_logged_in,
    user_logged_out,
    user_login_failed,
)
from django.core import serializers
from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_delete
from django.utils import timezone

TRASH_DAYS = 30

_local = threading.local()


# ------------------------------------------------------------------
# المستخدم الحالي (يُحفظ لكل طلب حتى تعرف الإشارات من قام بالعملية)
# ------------------------------------------------------------------
class CurrentRequestMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        _local.request = request
        _local.captured = set()
        _local.records = []
        try:
            return self.get_response(request)
        finally:
            _local.request = None
            _local.captured = set()
            _local.records = []


def _request():
    return getattr(_local, "request", None)


def _current_user():
    request = _request()
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        return user
    return None


def _client_ip(request):
    if request is None:
        return ""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return (
        request.META.get("HTTP_CF_CONNECTING_IP")
        or request.META.get("REMOTE_ADDR")
        or ""
    )[:64]


def _user_label(user):
    if user is None:
        return "النظام"
    if user.is_superuser:
        return f"مدير النظام ({user.username})"
    try:
        from members.models import MemberAccess

        access = MemberAccess.objects.select_related("member").filter(
            user=user
        ).first()
        if access and access.member:
            return f"{access.member.name} ({user.username})"
    except Exception:
        pass
    full = user.get_full_name()
    return f"{full} ({user.username})" if full else user.username


# ------------------------------------------------------------------
# النماذج المتابَعة
# ------------------------------------------------------------------
def _subject(obj):
    getter = getattr(obj, "get_subject_display", None)
    return getter() if getter else getattr(obj, "subject", "")


def _describe_audit(obj):
    school = getattr(getattr(obj, "school", None), "name", "") or ""
    parts = [str(_subject(obj)), school]
    if obj.teacher_name:
        parts.append(f"المعلم: {obj.teacher_name}")
    return " – ".join(p for p in parts if p)


def _describe_zero(obj):
    parts = [obj.student_name]
    if obj.seat_number:
        parts.append(f"رقم الجلوس {obj.seat_number}")
    if obj.school_name:
        parts.append(obj.school_name)
    return " – ".join(parts)


def _describe_final(obj):
    kind = getattr(obj, "get_school_type_display", None)
    kind = kind() if kind else obj.school_type
    return f"التقرير الختامي ({kind}) {obj.academic_year} – الفصل {obj.semester}"


def _describe_member(obj):
    role = getattr(obj, "get_role_display", None)
    role = role() if role else ""
    return f"{obj.name} – {role}" if role else obj.name


TRACKED = {
    # label: (الاسم المعروض، الوصف، الفريق، يُحفظ في السلة، تُسجَّل التعديلات)
    "forms_library.physicsaudit": (
        "استمارة فحص وتدقيق", _describe_audit,
        lambda o: o.team, True, True,
    ),
    "forms_library.blankform": (
        "ملف في المكتبة", lambda o: o.name,
        lambda o: None, True, True,
    ),
    "dashboard.zerogradestudent": (
        "طالب (صفر / غير مستكمل)", _describe_zero,
        lambda o: o.team, True, True,
    ),
    "dashboard.finalreport": (
        "تقرير ختامي", _describe_final,
        lambda o: None, True, True,
    ),
    "members.teammember": (
        "عضو فريق", _describe_member,
        lambda o: o.team, True, True,
    ),
    "schools.school": (
        "مدرسة", lambda o: o.name,
        lambda o: getattr(o, "team", None), True, True,
    ),
    "dashboard.forumpost": (
        "منشور في لوحة النقاش", lambda o: (o.title or o.body[:80]),
        lambda o: o.team, True, False,
    ),
    "members.memberaccess": (
        "حساب عضو", lambda o: str(o.member) if o.member_id else str(o.pk),
        lambda o: None, False, True,
    ),
    "auth.user": (
        "حساب مستخدم", lambda o: o.username,
        lambda o: None, False, False,
    ),
}


def _config(instance):
    return TRACKED.get(instance._meta.label_lower)


def _safe(fn, obj, default=""):
    try:
        value = fn(obj)
        return value if value is not None else default
    except Exception:
        return default


def log_action(action, *, target_type="", target_id="", description="",
               team=None, user=None, username=None):
    """تسجيل عملية في سجل العمليات (لا يوقف العمل إن فشل)."""
    from .models import ActivityLog

    request = _request()
    if user is None:
        user = _current_user()
    try:
        with transaction.atomic():
            ActivityLog.objects.create(
                user=user,
                username=(username or _user_label(user))[:150],
                action=action,
                target_type=target_type[:100],
                target_id=str(target_id or "")[:50],
                description=(description or "")[:1000],
                team=team if isinstance(team, int) else None,
                ip=_client_ip(request),
            )
    except Exception:
        pass


# ------------------------------------------------------------------
# الإشارات
# ------------------------------------------------------------------
def _on_save(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    cfg = _config(instance)
    if cfg is None:
        return
    title, describe, team_of, _trash, log_updates = cfg
    if not created and not log_updates:
        return
    log_action(
        "create" if created else "update",
        target_type=title,
        target_id=instance.pk,
        description=_safe(describe, instance),
        team=_safe(team_of, instance, None),
    )


def _on_pre_delete(sender, instance, using=None, **kwargs):
    """حفظ نسخة كاملة من العنصر وما يرتبط به قبل حذفه."""
    cfg = _config(instance)
    if cfg is None or not cfg[3]:
        return

    captured = getattr(_local, "captured", None)
    if captured is None:
        captured = _local.captured = set()

    key = (instance._meta.label_lower, instance.pk)
    if key in captured:
        # جزء من عنصر أكبر حُفظ للتو (مثلاً استمارة داخل مدرسة محذوفة)
        return

    try:
        from django.contrib.admin.utils import NestedObjects
        from .models import DeletedRecord

        collector = NestedObjects(using=using or "default")
        collector.collect([instance])

        objects = [instance]
        for model, items in collector.data.items():
            for obj in items:
                captured.add((obj._meta.label_lower, obj.pk))
                if obj is not instance and not (
                    obj._meta.label_lower == key[0] and obj.pk == instance.pk
                ):
                    objects.append(obj)

        # Django يرسل إشارة الحذف للعناصر التابعة قبل العنصر الأصلي؛
        # فإن كان عنصر تابع قد حُفظ وحده قبل قليل نزيل نسخته المنفردة
        # لأنه صار محفوظًا ضمن نسخة العنصر الأكبر.
        keys = {(o._meta.label_lower, o.pk) for o in objects}
        earlier = getattr(_local, "records", None)
        if earlier is None:
            earlier = _local.records = []
        stale = [pk for pk, root in earlier if root in keys and root != key]
        if stale:
            with transaction.atomic():
                DeletedRecord.objects.filter(pk__in=stale).delete()
            _local.records = [r for r in earlier if r[0] not in stale]

        title, describe, team_of, _t, _l = cfg
        user = _current_user()
        with transaction.atomic():
            record = DeletedRecord.objects.create(
                target_type=title,
                model_label=instance._meta.label_lower,
                object_id=str(instance.pk),
                description=_safe(describe, instance)[:1000],
                team=_safe(team_of, instance, None),
                related_count=len(objects) - 1,
                data=serializers.serialize("json", objects),
                deleted_by=user,
                deleted_by_name=_user_label(user)[:150],
            )
        _local.records.append((record.pk, key))
    except Exception:
        # لا نمنع الحذف إن تعذّر حفظ النسخة، لكن يبقى في السجل
        pass


def _on_post_delete(sender, instance, **kwargs):
    cfg = _config(instance)
    if cfg is None:
        return
    title, describe, team_of, _trash, _l = cfg
    log_action(
        "delete",
        target_type=title,
        target_id=instance.pk,
        description=_safe(describe, instance),
        team=_safe(team_of, instance, None),
    )


def _on_login(sender, request, user, **kwargs):
    _local.request = request
    log_action("login", user=user, description="تسجيل دخول")


def _on_logout(sender, request, user, **kwargs):
    if user is not None:
        log_action("logout", user=user, description="تسجيل خروج")


def _on_login_failed(sender, credentials, request=None, **kwargs):
    name = str((credentials or {}).get("username", ""))[:60]
    _local.request = request
    log_action(
        "login_failed",
        username=f"محاولة باسم: {name}" if name else "مجهول",
        description="محاولة دخول فاشلة",
    )


def connect():
    post_save.connect(_on_save, dispatch_uid="audit_save")
    pre_delete.connect(_on_pre_delete, dispatch_uid="audit_pre_delete")
    post_delete.connect(_on_post_delete, dispatch_uid="audit_post_delete")
    user_logged_in.connect(_on_login, dispatch_uid="audit_login")
    user_logged_out.connect(_on_logout, dispatch_uid="audit_logout")
    user_login_failed.connect(_on_login_failed, dispatch_uid="audit_login_failed")


# ------------------------------------------------------------------
# الاسترجاع والتنظيف
# ------------------------------------------------------------------
class RestoreError(Exception):
    pass


def restore_record(record, user):
    """إعادة العنصر المحذوف وكل ما كان مرتبطًا به."""
    if record.restored_at:
        raise RestoreError("تم استرجاع هذا العنصر مسبقًا.")

    try:
        with transaction.atomic():
            for item in serializers.deserialize("json", record.data):
                item.save()
            record.restored_at = timezone.now()
            record.restored_by = user
            record.save(update_fields=["restored_at", "restored_by"])
    except Exception as exc:
        raise RestoreError(
            "تعذّر الاسترجاع، ربما أُضيف عنصر بنفس البيانات بعد الحذف "
            f"أو حُذف عنصر يرتبط به. ({exc.__class__.__name__})"
        )

    log_action(
        "restore",
        user=user,
        target_type=record.target_type,
        target_id=record.object_id,
        description=record.description,
        team=record.team,
    )


def purge_old_records():
    """الحذف النهائي لما مضى عليه أكثر من TRASH_DAYS يومًا في السلة."""
    from .models import DeletedRecord

    limit = timezone.now() - timedelta(days=TRASH_DAYS)
    DeletedRecord.objects.filter(deleted_at__lt=limit).delete()


def record_summary(record):
    """أسماء أنواع العناصر المرتبطة المحفوظة مع العنصر."""
    try:
        items = json.loads(record.data)
    except Exception:
        return {}
    counts = {}
    for item in items[1:]:
        counts[item.get("model", "")] = counts.get(item.get("model", ""), 0) + 1
    return counts
