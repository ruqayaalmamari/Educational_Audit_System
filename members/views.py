
from django.contrib.auth import get_user_model
from django.contrib.admin.views.decorators import staff_member_required
from django.views.decorators.http import require_POST
from django.shortcuts import redirect
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from members.models import MemberAccess


@login_required(login_url="/login/")
def manage_member_accounts(request):

    # السماح للمشرف العام فقط
    if not request.user.is_superuser:
        raise PermissionDenied(
            "هذه الصفحة مخصصة للمشرف العام فقط"
        )

    # جلب حسابات أعضاء الفرق الأربعة
    accounts = MemberAccess.objects.select_related(
        "user",
        "member"
    ).order_by("member__team", "user__username")

    
    # إحصاءات الحسابات حسب الفريق
    team_stats = []

    for team_number in range(1, 5):
        team_accounts = accounts.filter(
            member__team=team_number
        )

        team_stats.append({
            "team": team_number,
            "total": team_accounts.count(),
            "active": team_accounts.filter(
                user__is_active=True
            ).count(),
            "activation_percentage": round(
    team_accounts.filter(user__is_active=True).count()
    / team_accounts.count() * 100, 1
) if team_accounts.count() > 0 else 0,
            "inactive": team_accounts.filter(
                user__is_active=False
            ).count(),
            "delivered": team_accounts.filter(
                credentials_delivered=True
            ).count(),
            "not_delivered": team_accounts.filter(
    credentials_delivered=False
).count(),
        })

    context = {
        "accounts": accounts,
        "total_accounts": accounts.count(),
        "active_accounts": accounts.filter(
            user__is_active=True
        ).count(),
        "inactive_accounts": accounts.filter(
            user__is_active=False
        ).count(),
        "delivered_accounts": accounts.filter(
            credentials_delivered=True
        ).count(),
        "team_stats": team_stats,
    }


    return render(
        request,
        "members/manage_accounts.html",
        context
    )

@staff_member_required(login_url="/login/")
@require_POST
def activate_member_account(request, user_id):

    # السماح للمشرف العام فقط
    if not request.user.is_superuser:
        raise PermissionDenied(
            "غير مصرح لك بتفعيل حسابات الأعضاء"
        )

    User = get_user_model()

    # التأكد من أن الحساب مرتبط بعضو فريق
    access = MemberAccess.objects.filter(
        user_id=user_id
    ).select_related("user").first()

    if access is None:
        raise PermissionDenied(
            "هذا الحساب غير مرتبط بعضو فريق"
        )

    user = access.user

    # لا نغير الحسابات المفعلة مسبقًا
    if not user.is_active:
        user.is_active = True
        user.save(update_fields=["is_active"])

    return redirect("manage_member_accounts")
