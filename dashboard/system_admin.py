"""
لوحة إدارة النظام وإدارة حسابات الأعضاء (لمدير النظام فقط).
"""

import csv
import io
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from members.models import MemberAccess, TeamMember

from .audit import log_action
from .models import ActivityLog, DeletedRecord, MemberSignature

TEAM_NAMES = dict(TeamMember.TEAM_CHOICES)
# الأدوار التي يديرها رئيس الفريق في فريقه
TEAM_MANAGED_ROLES = ("examiner", "secretary")


def managed_roles(user):
    """الأدوار التي يدير المستخدم حساباتها في فريقه:
    رئيس الفريق: الفاحصون والمقرر · المقرر: الفاحصون."""
    if user.is_superuser:
        return TEAM_MANAGED_ROLES
    access = MemberAccess.objects.select_related("member").filter(user=user).first()
    if access and access.member.role == "secretary":
        return ("examiner",)
    if access and access.member.role == "supervisor":
        return ("examiner", "secretary", "leader")
    return TEAM_MANAGED_ROLES
ROLE_NAMES = dict(TeamMember.ROLE_CHOICES)


def _require_superuser(request):
    if not request.user.is_superuser:
        raise PermissionDenied("هذه الصفحة متاحة لمدير النظام فقط")


def _default_password():
    from members.accounts import DEFAULT_MEMBER_PASSWORD

    return DEFAULT_MEMBER_PASSWORD


def _human_size(num):
    for unit in ("بايت", "ك.ب", "م.ب", "ج.ب"):
        if num < 1024:
            return f"{num:.0f} {unit}" if unit == "بايت" else f"{num:.1f} {unit}"
        num /= 1024
    return f"{num:.1f} ت.ب"


# ==================================================================
# لوحة الإدارة
# ==================================================================
@login_required(login_url="/login/")
def admin_home(request):
    _require_superuser(request)
    from forms_library.models import PhysicsAudit

    if request.method == "POST" and request.POST.get("action") == "backup":
        from django.core.management import call_command

        out = io.StringIO()
        try:
            call_command("backup_data", stdout=out)
            messages.success(request, "تم إنشاء نسخة احتياطية جديدة بنجاح.")
            log_action("create", target_type="نسخة احتياطية", description="نسخة احتياطية يدوية من لوحة الإدارة")
        except Exception as exc:
            messages.error(request, f"تعذر إنشاء النسخة الاحتياطية: {exc}")
        return redirect("system_admin")

    now = timezone.now()
    today = timezone.localdate()
    week_ago = now - timedelta(days=7)

    accesses = list(MemberAccess.objects.select_related("user", "member"))
    members_total = TeamMember.objects.count()
    signed = set(MemberSignature.objects.values_list("user_id", flat=True))

    audits = PhysicsAudit.objects.all()
    forms_total = audits.count()
    approved_total = audits.filter(approved_at__isnull=False).count()

    logins_today = (
        ActivityLog.objects.filter(action="login", created_at__date=today)
        .values("user_id").distinct().count()
    )

    stats = {
        "members": members_total,
        "accounts": len(accesses),
        "no_account": members_total - len(accesses),
        "active": sum(1 for a in accesses if a.user.is_active),
        "disabled": sum(1 for a in accesses if not a.user.is_active),
        "activated": sum(1 for a in accesses if a.user.is_active and not a.must_change_password),
        "pending_activation": sum(1 for a in accesses if a.user.is_active and a.must_change_password),
        "signatures": sum(1 for a in accesses if a.user_id in signed),
        "logins_today": logins_today,
        "failed_week": ActivityLog.objects.filter(action="login_failed", created_at__gte=week_ago).count(),
        "forms": forms_total,
        "approved": approved_total,
        "approval_rate": round(approved_total / forms_total * 100) if forms_total else 0,
        "forms_week": audits.filter(updated_at__gte=week_ago).count(),
        "trash": DeletedRecord.objects.filter(restored_at__isnull=True).count(),
    }
    stats["activation_rate"] = (
        round(stats["activated"] / stats["accounts"] * 100) if stats["accounts"] else 0
    )

    teams = []
    for tid, name in TeamMember.TEAM_CHOICES:
        team_acc = [a for a in accesses if a.member.team == tid]
        team_forms = audits.filter(team=tid)
        f_total = team_forms.count()
        f_appr = team_forms.filter(approved_at__isnull=False).count()
        activated = sum(1 for a in team_acc if a.user.is_active and not a.must_change_password)
        teams.append({
            "id": tid,
            "name": name,
            "members": TeamMember.objects.filter(team=tid).count(),
            "accounts": len(team_acc),
            "activated": activated,
            "activation_rate": round(activated / len(team_acc) * 100) if team_acc else 0,
            "forms": f_total,
            "approved": f_appr,
            "approval_rate": round(f_appr / f_total * 100) if f_total else 0,
        })

    # معلومات النظام
    db_path = Path(settings.DATABASES["default"]["NAME"])
    backup_dir = Path(getattr(settings, "BACKUP_DIR", ""))
    backups = sorted(backup_dir.glob("audit_backup_*.zip")) if backup_dir and backup_dir.exists() else []
    last_backup = backups[-1] if backups else None
    system = {
        "db_path": str(db_path),
        "db_size": _human_size(db_path.stat().st_size) if db_path.exists() else "—",
        "in_onedrive": "OneDrive" in str(db_path),
        "backup_dir": str(backup_dir),
        "backups": len(backups),
        "last_backup": (
            timezone.make_aware(
                __import__("datetime").datetime.fromtimestamp(last_backup.stat().st_mtime)
            ) if last_backup else None
        ),
        "last_backup_size": _human_size(last_backup.stat().st_size) if last_backup else "",
        "email": "smtp" in str(getattr(settings, "MAILERS", {})).lower(),
        "mode": "عام (عبر الإنترنت)" if not settings.DEBUG else "تطوير (محلي)",
        "media_root": str(getattr(settings, "MEDIA_ROOT", "")),
    }
    if system["last_backup"]:
        system["backup_age_days"] = (now - system["last_backup"]).days

    recent = ActivityLog.objects.exclude(action__in=["login", "logout"])[:12]

    # التواقيع الإلكترونية: من أضاف توقيعه وأين استُخدم
    sig_rows = []
    sig_dates = dict(MemberSignature.objects.values_list("user_id", "updated_at"))
    examiner_forms = {}
    for uid in PhysicsAudit.objects.values_list("examiner_id", flat=True):
        examiner_forms[uid] = examiner_forms.get(uid, 0) + 1
    approved_by_team = {}
    for tid in PhysicsAudit.objects.filter(approved_at__isnull=False).values_list("team", flat=True):
        approved_by_team[tid] = approved_by_team.get(tid, 0) + 1
    for a in sorted(accesses, key=lambda x: (x.member.team or 0, x.member.list_order, x.member.name)):
        saved = sig_dates.get(a.user_id)
        as_examiner = examiner_forms.get(a.user_id, 0)
        as_leader = approved_by_team.get(a.member.team, 0) if a.member.role == "leader" else 0
        sig_rows.append({
            "name": a.member.name,
            "user_id": a.user_id,
            "team": TEAM_NAMES.get(a.member.team, "جميع الفرق"),
            "role": ROLE_NAMES.get(a.member.role, a.member.role),
            "saved": saved,
            "as_examiner": as_examiner,
            "as_leader": as_leader,
            "used": bool(saved and (as_examiner or as_leader)),
        })
    sig_summary = {
        "saved": sum(1 for r in sig_rows if r["saved"]),
        "used": sum(1 for r in sig_rows if r["used"]),
        "missing": sum(1 for r in sig_rows if not r["saved"]),
        "leaders_missing": [r["name"] for r in sig_rows if not r["saved"] and r["role"] == ROLE_NAMES.get("leader")],
    }

    return render(request, "dashboard/system_admin.html", {
        "team": {"name": "لوحة الإدارة", "scope": "صلاحيات مدير النظام"},
        "nav_active": "admin",
        "stats": stats,
        "teams": teams,
        "system": system,
        "recent": recent,
        "sig_rows": sig_rows,
        "final_reports": _final_reports_status(),
        "sig_summary": sig_summary,
    })


def _final_reports_status():
    from .final_report import SCHOOL_TYPES, report_signers
    from .models import FinalReport

    rows = []
    for report in FinalReport.objects.order_by("-academic_year", "-semester", "school_type"):
        signers = report_signers(report.school_type, report)
        rows.append({
            "report": report,
            "label": SCHOOL_TYPES[report.school_type]["label"],
            "semester_name": "الثاني" if report.semester == "second" else "الأول",
            "signers": signers,
            "signed": sum(1 for x in signers if x["signed"]),
            "locked": bool((report.signatures or {}).get("supervisor")),
        })
    return rows


# ==================================================================
# إدارة الحسابات
# ==================================================================
def _status(access):
    if access is None:
        return "none", "بدون حساب"
    if not access.user.is_active:
        return "disabled", "معطّل"
    if access.must_change_password:
        return "pending", "بانتظار التفعيل"
    return "active", "مفعّل"


def can_manage_team_accounts(user, team_id):
    """مدير النظام، ورئيس الفريق والمقرر لفريقهما فقط."""
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    access = MemberAccess.objects.select_related("member").filter(user=user).first()
    if access and access.member.role == "supervisor":
        return True
    return bool(
        access and access.member.role in ("leader", "secretary") and access.member.team == team_id
    )


def _require_team_manager(request, team_id):
    if team_id not in TEAM_NAMES:
        from django.http import Http404

        raise Http404("الفريق غير موجود")
    if not can_manage_team_accounts(request.user, team_id):
        raise PermissionDenied("إدارة حسابات الفريق متاحة لرئيس الفريق والمقرر فقط")


@login_required(login_url="/login/")
def accounts(request):
    _require_superuser(request)
    return _accounts_page(request)


@login_required(login_url="/login/")
def team_accounts(request, team_id):
    _require_team_manager(request, team_id)
    return _accounts_page(request, scope_team=team_id)


def _accounts_page(request, scope_team=None):
    roles_allowed = managed_roles(request.user)
    members = TeamMember.objects.all().order_by("team", "list_order", "name")
    if scope_team:
        members = members.filter(team=scope_team)
    members = list(members)
    access_by_member = {
        a.member_id: a for a in MemberAccess.objects.select_related("user")
    }
    signed = set(MemberSignature.objects.values_list("user_id", flat=True))
    last_seen = {}
    for user_id, created in ActivityLog.objects.filter(action="login").values_list("user_id", "created_at"):
        if user_id and (user_id not in last_seen or created > last_seen[user_id]):
            last_seen[user_id] = created

    rows = []
    counts = {"active": 0, "pending": 0, "disabled": 0, "none": 0}
    for m in members:
        access = access_by_member.get(m.id)
        code, label = _status(access)
        counts[code] += 1
        user = access.user if access else None
        rows.append({
            "member": m,
            "access": access,
            "user": user,
            "status": code,
            "status_label": label,
            "team_name": TEAM_NAMES.get(m.team, "—") if m.team else "جميع الفرق",
            "role_name": ROLE_NAMES.get(m.role, m.role),
            "signed": bool(user and user.id in signed),
            "last_login": (user.last_login if user and user.last_login else last_seen.get(user.id) if user else None),
            # رئيس الفريق يدير حسابات الفاحصين والمقرر في فريقه
            "manageable": (not scope_team) or m.role in roles_allowed,
            "role_options": (
                list(TeamMember.ROLE_CHOICES) if not scope_team
                else [(r, ROLE_NAMES[r]) for r in roles_allowed]
            ),
        })

    # الترتيب: رئيس الفريق ثم المقرر، ثم الحسابات المفعّلة، ثم بانتظار التفعيل، ثم المعطلة، ثم بلا حساب
    role_rank = {"supervisor": 0, "leader": 1, "secretary": 2}
    status_rank = {"active": 0, "pending": 1, "disabled": 2, "none": 3}
    rows.sort(key=lambda r: (
        r["member"].team or 0,
        role_rank.get(r["member"].role, 3),
        status_rank.get(r["status"], 4),
    ))

    from django.urls import reverse

    from .team_import import can_import_team

    if scope_team:
        context = {
            "team": {"name": "إدارة حسابات " + TEAM_NAMES[scope_team], "scope": "حسابات الفاحصين والمقرر"},
            "page_title": "إدارة حسابات الفريق",
            "scope_team": scope_team,
            "scope_team_name": TEAM_NAMES[scope_team],
            "teams": [(scope_team, TEAM_NAMES[scope_team])],
            "roles": [(r, ROLE_NAMES[r]) for r in roles_allowed],
            "scope_note": (
                "تستطيع إضافة فاحصي فريقك وتعديل بياناتهم وإعادة تعيين كلمات مرورهم وتعطيل حساباتهم."
                if roles_allowed == ("examiner",) else
                "بصفتك المشرف العام تستطيع إدارة حسابات أعضاء الفريق جميعًا وتعديل وظائفهم (فاحص، مقرر، رئيس فريق)."
                if "leader" in roles_allowed else
                "تستطيع إضافة الفاحصين والمقرر في فريقك وتعديل بياناتهم وإعادة تعيين كلمات مرورهم وتعطيل حساباتهم."
            ),
            "action_url": reverse("team_account_action", args=[scope_team]),
            "export_url": reverse("team_accounts_export", args=[scope_team]),
            "import_url": reverse("team_import", args=[scope_team]) if can_import_team(request.user, scope_team) else "",
        }
    else:
        context = {
            "team": {"name": "إدارة الحسابات", "scope": "أعضاء الفرق وحساباتهم"},
            "page_title": "إدارة الحسابات",
            "nav_active": "admin",
            "scope_team": None,
            "teams": TeamMember.TEAM_CHOICES,
            "roles": TeamMember.ROLE_CHOICES,
            "action_url": reverse("account_action"),
            "export_url": reverse("accounts_export"),
        }
    context.update({
        "rows": rows,
        "counts": counts,
        "total": len(rows),
        "default_password": _default_password(),
    })
    return render(request, "members/manage_accounts.html", context)


def _apply_member_fields(member, data):
    member.name = data.get("name", member.name).strip() or member.name
    member.file_number = data.get("file_number", member.file_number or "").strip()
    member.phone = data.get("phone", member.phone or "").strip()
    member.specialization = data.get("specialization", member.specialization or "").strip()
    role = data.get("role", member.role)
    if role in ROLE_NAMES:
        member.role = role
    team = data.get("team", "")
    member.team = int(team) if str(team).isdigit() and int(team) in TEAM_NAMES else None
    if member.role != "supervisor" and member.team is None:
        raise ValueError("يجب اختيار الفريق لهذا الدور.")


def _create_account(member, email=""):
    User = get_user_model()
    username = (member.file_number or "").strip()
    if not username:
        raise ValueError("أدخل رقم الملف أولًا؛ فهو اسم المستخدم لتسجيل الدخول.")
    if User.objects.filter(username=username).exists():
        raise ValueError(f"اسم المستخدم {username} مستخدم لحساب آخر.")
    user = User.objects.create_user(
        username=username,
        password=_default_password(),
        email=email,
        is_active=True,
    )
    MemberAccess.objects.create(
        user=user, member=member,
        must_change_password=True, credentials_delivered=True,
    )
    return user


def _reset_password(access):
    access.user.set_password(_default_password())
    access.user.is_active = True
    access.user.save(update_fields=["password", "is_active"])
    access.must_change_password = True
    access.credentials_delivered = True
    access.save()


@login_required(login_url="/login/")
@require_POST
def account_action(request):
    _require_superuser(request)
    return _account_action(request)


@login_required(login_url="/login/")
@require_POST
def team_account_action(request, team_id):
    _require_team_manager(request, team_id)
    return _account_action(request, scope_team=team_id)


def _ensure_single_leader(member, request):
    """رئيس واحد لكل فريق: عند تعيين رئيس جديد يصبح الرئيس السابق فاحصًا."""
    if member.role != "leader" or not member.team:
        return
    for old in TeamMember.objects.filter(team=member.team, role="leader").exclude(pk=member.pk):
        old.role = "examiner"
        old.save(update_fields=["role"])
        messages.info(request, f"أصبح {old.name} فاحصًا بعد تعيين {member.name} رئيسًا للفريق.")


def _scoped_member(data, scope_team, roles=TEAM_MANAGED_ROLES):
    """العضو المطلوب؛ وفي نطاق الفريق: من الأدوار التي يديرها المستخدم فقط."""
    extra = {"team": scope_team, "role__in": roles} if scope_team else {}
    return get_object_or_404(TeamMember, pk=data.get("member_id"), **extra)


def _force_scope(member, scope_team):
    if scope_team:
        member.team = scope_team
        member.role = "examiner"


def _account_action(request, scope_team=None):
    roles_allowed = managed_roles(request.user)
    action = request.POST.get("action", "")
    data = request.POST

    try:
        with transaction.atomic():
            if action == "create":
                member = TeamMember()
                if scope_team:
                    data = data.copy()
                    data["team"] = str(scope_team)
                    if data.get("role") not in roles_allowed:
                        data["role"] = "examiner"
                _apply_member_fields(member, data)
                if not member.name:
                    raise ValueError("اسم العضو مطلوب.")
                member.list_order = (
                    TeamMember.objects.filter(team=member.team).order_by("-list_order")
                    .values_list("list_order", flat=True).first() or 0
                ) + 1
                member.save()
                if data.get("with_account"):
                    _create_account(member, data.get("email", "").strip())
                    messages.success(request, f"تمت إضافة {member.name} وإنشاء حسابه بكلمة المرور الافتراضية.")
                else:
                    messages.success(request, f"تمت إضافة {member.name}.")

            elif action == "edit":
                member = _scoped_member(data, scope_team, roles_allowed)
                old_file = member.file_number
                if scope_team:
                    data = data.copy()
                    data["team"] = str(scope_team)
                    if data.get("role") not in roles_allowed:
                        data["role"] = "examiner"
                _apply_member_fields(member, data)
                member.save()
                _ensure_single_leader(member, request)
                access = MemberAccess.objects.filter(member=member).select_related("user").first()
                if access:
                    user = access.user
                    user.email = data.get("email", user.email).strip()
                    if member.file_number and member.file_number != old_file:
                        User = get_user_model()
                        if User.objects.filter(username=member.file_number).exclude(pk=user.pk).exists():
                            raise ValueError("رقم الملف الجديد مستخدم لحساب آخر.")
                        user.username = member.file_number
                    user.save()
                messages.success(request, f"تم حفظ بيانات {member.name}.")

            elif action == "set_role":
                member = _scoped_member(data, scope_team, roles_allowed)
                new_role = data.get("role", "")
                allowed = roles_allowed if scope_team else tuple(ROLE_NAMES)
                if new_role not in allowed:
                    raise ValueError("لا تملك صلاحية تعيين هذه الوظيفة.")
                if new_role != member.role:
                    old_name = ROLE_NAMES.get(member.role, member.role)
                    member.role = new_role
                    if new_role == "supervisor":
                        member.team = None
                    elif member.team is None:
                        raise ValueError("اختر فريق العضو أولًا من «تعديل».")
                    member.save(update_fields=["role", "team"])
                    _ensure_single_leader(member, request)
                    log_action("update", target_type="وظيفة عضو", target_id=member.pk,
                               description=f"{member.name}: {old_name} ← {ROLE_NAMES.get(new_role)}",
                               team=member.team)
                    messages.success(request, f"تم تغيير وظيفة {member.name} إلى «{ROLE_NAMES.get(new_role)}».")

            elif action == "create_account":
                member = _scoped_member(data, scope_team, roles_allowed)
                _create_account(member, data.get("email", "").strip())
                messages.success(request, f"تم إنشاء حساب {member.name} بكلمة المرور الافتراضية.")

            elif action in ("reset", "disable", "enable"):
                ids = data.getlist("member_ids") or [data.get("member_id")]
                ids = [int(i) for i in ids if i and str(i).isdigit()]
                done = 0
                accesses = MemberAccess.objects.filter(member_id__in=ids).select_related("user", "member")
                if scope_team:
                    accesses = accesses.filter(member__team=scope_team, member__role__in=roles_allowed)
                for access in accesses:
                    if access.user.is_superuser:
                        continue
                    if action == "reset":
                        _reset_password(access)
                    elif action == "disable":
                        access.user.is_active = False
                        access.user.save(update_fields=["is_active"])
                    else:
                        access.user.is_active = True
                        access.user.save(update_fields=["is_active"])
                    done += 1
                    log_action(
                        "update",
                        target_type="حساب عضو",
                        target_id=access.user_id,
                        description={
                            "reset": "إعادة تعيين كلمة المرور: ",
                            "disable": "تعطيل الحساب: ",
                            "enable": "تفعيل الحساب: ",
                        }[action] + access.member.name,
                        team=access.member.team,
                    )
                verb = {"reset": "إعادة تعيين كلمة المرور لـ", "disable": "تعطيل", "enable": "تفعيل"}[action]
                if done:
                    messages.success(request, f"تم {verb} {done} حساب.")
                else:
                    messages.warning(request, "لم يُحدد أي حساب.")

            elif action == "delete_member":
                member = _scoped_member(data, scope_team, roles_allowed)
                access = MemberAccess.objects.filter(member=member).select_related("user").first()
                name = member.name
                if access:
                    user = access.user
                    if user.is_superuser:
                        raise ValueError("لا يمكن حذف حساب مدير النظام.")
                    access.delete()
                    user.is_active = False
                    user.save(update_fields=["is_active"])
                member.delete()
                messages.success(request, f"تم حذف العضو {name} (يمكن استرجاعه من سلة المحذوفات).")
            else:
                messages.error(request, "إجراء غير معروف.")
    except ValueError as exc:
        messages.error(request, str(exc))
    except Exception as exc:
        messages.error(request, f"تعذر تنفيذ العملية: {exc.__class__.__name__}")

    next_url = request.POST.get("next", "")
    if not next_url.startswith("/") or next_url.startswith("//"):
        next_url = f"/teams/{scope_team}/accounts/" if scope_team else "/manage-accounts/"
    return redirect(next_url)


@login_required(login_url="/login/")
def accounts_export(request):
    _require_superuser(request)
    return _accounts_export()


@login_required(login_url="/login/")
def team_accounts_export(request, team_id):
    _require_team_manager(request, team_id)
    return _accounts_export(scope_team=team_id)


def _accounts_export(scope_team=None):
    buffer = io.StringIO()
    buffer.write("﻿")
    writer = csv.writer(buffer)
    writer.writerow(["الاسم", "رقم الملف (اسم المستخدم)", "الفريق", "الدور", "التخصص", "الهاتف", "البريد", "حالة الحساب", "آخر دخول"])
    access_by_member = {a.member_id: a for a in MemberAccess.objects.select_related("user")}
    members = TeamMember.objects.all().order_by("team", "list_order", "name")
    if scope_team:
        members = members.filter(team=scope_team)
    for m in members:
        a = access_by_member.get(m.id)
        writer.writerow([
            m.name, m.file_number, TEAM_NAMES.get(m.team, "جميع الفرق"), ROLE_NAMES.get(m.role, m.role),
            m.specialization, m.phone, a.user.email if a else "",
            _status(a)[1],
            timezone.localtime(a.user.last_login).strftime("%Y-%m-%d %H:%M") if a and a.user.last_login else "",
        ])
    response = HttpResponse(buffer.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="team{scope_team}_accounts.csv"' if scope_team
        else 'attachment; filename="accounts.csv"'
    )
    return response
