"""
صلاحية دخول الفرق.

عضو الفريق يدخل فريقه فقط، والمشرف العام يطّلع على جميع الفرق.
"""


def can_access_team(access, team_id):
    if access is None:
        return False

    member = access.member

    if member.role == "supervisor":
        return True

    return member.team == team_id


def can_follow_team(user, team_id):
    """
    الاطلاع على استمارات جميع فاحصي الفريق ومتابعتها:
    مقرر الفريق ورئيسه لفريقهما، والمشرف العام ومدير النظام للجميع.
    """
    from members.models import MemberAccess

    if not user.is_authenticated:
        return False

    if user.is_superuser:
        return True

    access = MemberAccess.objects.filter(
        user=user
    ).select_related("member").first()

    if access is None:
        return False

    member = access.member

    if member.role == "supervisor":
        return True

    return (
        member.role in ("leader", "secretary")
        and member.team == team_id
    )
