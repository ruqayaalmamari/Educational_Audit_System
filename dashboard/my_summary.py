"""مختصر إنجاز العضو الحالي للصفحة الرئيسية."""

from datetime import timedelta

from django.utils import timezone


ANIMALS = [
    "🦁", "🐯", "🐼", "🐨", "🦊", "🐻", "🐰", "🐸", "🐵", "🦉",
    "🐬", "🐳", "🦒", "🐘", "🦓", "🐧", "🦜", "🐢", "🦋", "🐝",
    "🐞", "🦌", "🐫", "🦩", "🐿️", "🦔", "🐱", "🐶", "🐴", "🦭",
]


def my_summary(user):
    if not user.is_authenticated:
        return None

    from forms_library.models import PhysicsAudit, PhysicsGradeAdjustment
    from members.models import MemberAccess

    from .models import ForumPost

    access = MemberAccess.objects.select_related("member").filter(user=user).first()
    member = access.member if access else None

    audits = PhysicsAudit.objects.filter(examiner=user)
    forms = audits.count()
    approved = audits.filter(approved_at__isnull=False).count()
    week_ago = timezone.now() - timedelta(days=7)
    last = audits.order_by("-updated_at").values_list("updated_at", flat=True).first()

    # ترتيب العضو بين جميع أعضاء الفرق حسب عدد الاستمارات المحفوظة
    from django.db.models import Count

    counts = list(
        PhysicsAudit.objects.values("examiner_id").annotate(n=Count("id")).values_list("examiner_id", "n")
    )
    participants = len(counts)
    rank = None
    if forms:
        rank = 1 + sum(1 for _uid, n in counts if n > forms)

    summary = {
        "rank": rank,
        "rank_medal": {1: "🥇", 2: "🥈", 3: "🥉"}.get(rank, ""),
        "participants": participants,
        # رسم حيوان ثابت لكل عضو (يُختار عشوائيًا مرة واحدة حسب رقم الحساب)
        "avatar": ANIMALS[(user.id * 7) % len(ANIMALS)],
        "name": member.name if member else "مدير النظام",
        "role": member.get_role_display() if member else "مدير النظام",
        "forms": forms,
        "forms_week": audits.filter(updated_at__gte=week_ago).count(),
        "approved": approved,
        "approval_rate": round(approved / forms * 100) if forms else 0,
        "schools": audits.values("school_id").distinct().count(),
        "teachers": audits.exclude(teacher_file_number="").values("teacher_file_number").distinct().count(),
        "subjects": audits.values("subject").distinct().count(),
        "adjustments": PhysicsGradeAdjustment.objects.filter(audit__examiner=user).count(),
        "last": last,
        "posts": ForumPost.objects.filter(author=user).count(),
        "approvals_done": PhysicsAudit.objects.filter(approved_by=user).count(),
        "returned": audits.filter(returned_at__isnull=False).count(),
        "is_leader": bool(member and member.role == "leader") or user.is_superuser,
    }
    # رئيس الفريق: مختصر إشرافي على فريقه
    if member and member.role == "leader" and member.team:
        from members.models import TeamMember

        from .final_report import team_school_type, user_signer_key
        from .models import FinalReport

        team_audits = PhysicsAudit.objects.filter(team=member.team)
        team_total = team_audits.count()
        team_approved = team_audits.filter(approved_at__isnull=False).count()
        team_returned = team_audits.filter(returned_at__isnull=False).count()
        examiners = TeamMember.objects.filter(team=member.team, role="examiner")
        examiner_users = set(
            MemberAccess.objects.filter(member__in=examiners).values_list("user_id", flat=True)
        )
        active_examiners = len(set(team_audits.values_list("examiner_id", flat=True)) & examiner_users)
        team_members = TeamMember.objects.filter(team=member.team).count()
        activated = MemberAccess.objects.filter(
            member__team=member.team, must_change_password=False, user__is_active=True
        ).count()

        school_type = team_school_type(member.team)
        key = user_signer_key(user, school_type) if school_type else None
        report = (
            FinalReport.objects.filter(school_type=school_type).order_by("-academic_year", "-semester").first()
            if school_type else None
        )
        if report is None:
            final_state = "لم يُبدأ"
        elif key and key in (report.signatures or {}):
            final_state = "معتمد نهائيًا" if "supervisor" in (report.signatures or {}) else "وقّعته"
        else:
            final_state = "بانتظار توقيعك"

        summary.update({
            "mode": "leader",
            "team_id": member.team,
            "team_total": team_total,
            "team_approved": team_approved,
            "team_pending": team_total - team_approved - team_returned,
            "team_returned": team_returned,
            "team_rate": round(team_approved / team_total * 100) if team_total else 0,
            "examiners": examiners.count(),
            "active_examiners": active_examiners,
            "team_members": team_members,
            "activated": activated,
            "final_state": final_state,
            "final_type": school_type,
            "alerts_sent": ForumPost.objects.filter(author=user, kind__in=("alert", "circular")).count(),
        })
    elif member and member.role == "supervisor":
        # المشرف العام: مختصر إشرافي على الفرق الأربعة
        from schools.models import School

        from .final_report import pending_signatures_for
        from .models import FinalReport, ReportSignoff
        from .report_signoff import pending_signoffs_for

        all_audits = PhysicsAudit.objects.all()
        total = all_audits.count()
        approved_all = all_audits.filter(approved_at__isnull=False).count()
        schools_total = School.objects.count()
        visited = all_audits.values("school_id").distinct().count()
        grades_signed = sum(
            1 for sigs in ReportSignoff.objects.values_list("signatures", flat=True)
            if (sigs or {}).get("supervisor", {}).get("user_id") == user.id
        )
        finals_signed = sum(
            1 for sigs in FinalReport.objects.values_list("signatures", flat=True)
            if (sigs or {}).get("supervisor", {}).get("user_id") == user.id
        )
        summary.update({
            "mode": "supervisor",
            "all_total": total,
            "all_week": all_audits.filter(updated_at__gte=week_ago).count(),
            "all_approved": approved_all,
            "all_rate": round(approved_all / total * 100) if total else 0,
            "active_teams": all_audits.values("team").distinct().count(),
            "schools_total": schools_total,
            "schools_visited": visited,
            "grades_signed": grades_signed,
            "grades_pending": len(pending_signoffs_for(user)),
            "finals_signed": finals_signed,
            "finals_pending": len(pending_signatures_for(user)),
            "alerts_sent": ForumPost.objects.filter(author=user, kind__in=("alert", "circular")).count(),
        })
    elif member and member.role == "secretary" and member.team:
        # المقرر: مختصر متابعة لأعمال الفريق
        from members.models import TeamMember
        from schools.models import School

        from .models import ZeroGradeStudent

        team_audits = PhysicsAudit.objects.filter(team=member.team)
        examiners = TeamMember.objects.filter(team=member.team, role="examiner")
        examiner_users = set(
            MemberAccess.objects.filter(member__in=examiners).values_list("user_id", flat=True)
        )
        active = len(set(team_audits.values_list("examiner_id", flat=True)) & examiner_users)
        schools_total = School.objects.filter(team=member.team).count()
        visited = team_audits.values("school_id").distinct().count()
        summary.update({
            "mode": "secretary",
            "team_id": member.team,
            "team_total": team_audits.count(),
            "team_week": team_audits.filter(updated_at__gte=week_ago).count(),
            "examiners": examiners.count(),
            "active_examiners": active,
            "inactive_examiners": examiners.count() - active,
            "schools_total": schools_total,
            "schools_visited": visited,
            "coverage": round(visited / schools_total * 100) if schools_total else 0,
            "team_adjustments": PhysicsGradeAdjustment.objects.filter(audit__team=member.team).count(),
            "zero_students": ZeroGradeStudent.objects.filter(team=member.team).count(),
            "alerts_sent": ForumPost.objects.filter(author=user, kind__in=("alert", "circular")).count(),
        })
    else:
        summary["mode"] = "member"

    return summary
