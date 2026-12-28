from django.contrib import admin
from django.urls import path, include
from django.contrib.auth import views as auth_views
from members.accounts import (
    MemberPasswordChangeView,
    MemberPasswordResetView,
    MemberPasswordResetDoneView,
    MemberPasswordResetConfirmView,
    MemberPasswordResetCompleteView,
)
from members.views import (
    manage_member_accounts,
    activate_member_account,
)
from dashboard.views import (
    home,
    indicators,
    grade_adjustments_report,
    grade_adjustments_names,
    final_report,
    final_report_export,
    zero_grades,
    zero_grades_export,
    grade_adjustments_subject,
    grade_adjustments_print,
    grade_adjustments_summary,
    grade_adjustments_summary_export,
    technical_notes_list,
    technical_notes_count,
    technical_notes_export,
    public_library,
    team_detail,
    team_followup,
    member_home,
    confirm_credentials,
)

from dashboard import profile as member_profile
from schools import portal as school_portal
from dashboard import teachers as team_teachers_view
from dashboard import school_summary as school_summary_view
from dashboard import school_report as school_report_view
from dashboard import marks_register as marks_register_view
from dashboard import materials_receipt as materials_receipt_view
from dashboard import incomplete_forms as incomplete_forms_view
from dashboard import school_students
from dashboard import team_import
from dashboard import team_load
from dashboard import school_send
from dashboard import stamps as school_stamps
from dashboard import evidence as audit_evidence
from dashboard import certificates
from dashboard import admin_views, approval_tasks, approvals, visit_plan, forum, mail, report_signoff, reviews, signatures, system_admin

class HomeFirstLoginView(auth_views.LoginView):
    """بعد تسجيل الدخول ينتقل العضو دائمًا إلى الصفحة الرئيسية
    (مرورًا بتأكيد الاستلام أو تغيير كلمة المرور عند الحاجة)،
    ولا يُنقل إلى الصفحة التي كان يحاول فتحها قبل الدخول."""

    def get_redirect_url(self):
        return ""


urlpatterns = [
    path("teams/<int:team_id>/visit-plan/", visit_plan.visit_plan, name="visit_plan"),
    path("schools/plan-pdf/<str:token>/", visit_plan.plan_pdf_public, name="visit_plan_pdf_public"),
    path("teams/<int:team_id>/certificates/", certificates.certificates, name="certificates"),
    path("teams/<int:team_id>/certificates/print/", certificates.certificates_print, name="certificates_print"),
    path("teams/<int:team_id>/certificates/publish/", certificates.certificates_publish, name="certificates_publish"),
    path("teams/<int:team_id>/teacher-load/", team_load.team_load, name="team_load"),
    path("teams/<int:team_id>/students/", school_students.school_students, name="school_students"),
    path("teams/<int:team_id>/teachers/", team_teachers_view.team_teachers, name="team_teachers"),
    path("teams/<int:team_id>/roster-review/", team_teachers_view.roster_review, name="roster_review"),
    path("teams/<int:team_id>/school-summary/", school_summary_view.school_summary, name="school_summary"),
    path("teams/<int:team_id>/school-report/", school_report_view.school_report, name="school_report"),
    path("teams/<int:team_id>/marks-status/", marks_register_view.marks_status, name="marks_status"),
    path("teams/<int:team_id>/marks-register/", marks_register_view.marks_register_api, name="marks_register"),
    path("teams/<int:team_id>/assessment-approval/", marks_register_view.assessment_approval, name="assessment_approval"),
    path("teams/<int:team_id>/materials-receipt/", materials_receipt_view.materials_receipt, name="materials_receipt"),
    path("me/", member_profile.my_profile, name="my_profile"),
    path("approval-tasks/", approval_tasks.approval_tasks, name="approval_tasks"),
    path("approval-tasks/unsign/", approval_tasks.unsign_task, name="approval_task_unsign"),
path(
    "forms/",
    include("forms_library.urls")
),
path(
        "manage-accounts/activate/<int:user_id>/",
        activate_member_account,
        name="activate_member_account",
    ),
path(
        "manage-accounts/",
        system_admin.accounts,
        name="manage_member_accounts",
    ),
    path("manage-accounts/action/", system_admin.account_action, name="account_action"),
    path("manage-accounts/export/", system_admin.accounts_export, name="accounts_export"),
    path("system-admin/", system_admin.admin_home, name="system_admin"),
    path("system-admin/school-portal/", school_portal.portal_admin, name="school_portal_admin"),
    path("system-admin/school-portal/export/", school_portal.portal_export, name="school_portal_export"),
    path("system-admin/school-portal/import/", school_portal.portal_import, name="school_portal_import"),
    path("schools/", school_portal.portal_home, name="school_portal"),
    path("schools/data/", school_portal.portal_data, name="school_portal_data"),
    path("schools/booking/", school_portal.portal_booking, name="school_portal_booking"),
    path("schools/certificates/", school_portal.portal_certificates, name="school_portal_certificates"),
    path("schools/certificates/print/", school_portal.portal_certificate_print, name="school_portal_certificate_print"),
    path("forum/", forum.forum, name="forum"),
    path("mail/", mail.mailbox, name="mailbox"),
    path("mail/action/", mail.mail_action, name="mail_action"),
    path("mail/file/<int:message_id>/", mail.mail_file, name="mail_file"),
    path("forum/action/", forum.forum_action, name="forum_action"),
    path("forum/file/<int:post_id>/", forum.forum_file, name="forum_file"),
    path("teams/<int:team_id>/accounts/", system_admin.team_accounts, name="team_accounts"),
    path("teams/<int:team_id>/accounts/action/", system_admin.team_account_action, name="team_account_action"),
    path("teams/<int:team_id>/accounts/export/", system_admin.team_accounts_export, name="team_accounts_export"),
    path("teams/<int:team_id>/accounts/import/", team_import.team_import, name="team_import"),
path(
    "confirm-credentials/",
    confirm_credentials,
    name="confirm_credentials",
),
    path(
    "logout/",
    auth_views.LogoutView.as_view(next_page="/login/"),
    name="logout"
),

    path(
    "login/",
    HomeFirstLoginView.as_view(
        template_name="registration/login.html",
        next_page="/member-home/"
    ),
    name="login"
),
    path("member-home/", member_home, name="member_home"),
    path("admin/", admin.site.urls),
    path("activity-log/", admin_views.activity_log, name="activity_log"),
    path("my-signature/", signatures.my_signature, name="my_signature"),
    path("teams/<int:team_id>/approvals/", approvals.approvals_page, name="approvals"),
    path("teams/<int:team_id>/approvals/bulk/", approvals.bulk_approval, name="bulk_approval"),
    path("teams/<int:team_id>/approvals/return/", reviews.return_audit, name="return_audit"),
    path("teams/<int:team_id>/returned/", reviews.returned_forms, name="returned_forms"),
    path("teams/<int:team_id>/reports/grade-adjustments-signoff/", report_signoff.signoff_action, name="report_signoff"),
    path("my-signature/image/", signatures.my_signature_image, name="my_signature_image"),
    path("system-admin/signature/<int:user_id>/", signatures.signature_image_admin, name="signature_image_admin"),
    path("forms/examiners/<int:team_id>/approve/<int:audit_id>/", signatures.toggle_approval, name="toggle_approval"),
    path("forms/examiners/<int:team_id>/teacher-refused/<int:audit_id>/", signatures.toggle_teacher_refused, name="toggle_teacher_refused"),
    path("forms/examiners/<int:team_id>/send-school/<int:audit_id>/", school_send.send_to_school, name="send_to_school"),
    path("stamp/<int:audit_id>/info/", school_stamps.stamp_info, name="stamp_info"),
    path("stamp/<int:audit_id>/image.png", school_stamps.stamp_image, name="stamp_image"),
    path("stamp/<int:audit_id>/upload/", school_stamps.stamp_upload, name="stamp_upload"),
    path("stamp/<int:audit_id>/delete/", school_stamps.stamp_delete, name="stamp_delete"),
    path("s/<str:token>/", school_stamps.stamp_phone, name="stamp_phone"),
    path("evidence/<int:audit_id>/", audit_evidence.evidence_list, name="evidence_list"),
    path("evidence/<int:audit_id>/upload/", audit_evidence.evidence_upload, name="evidence_upload"),
    path("evidence/file/<int:evidence_id>/", audit_evidence.evidence_file, name="evidence_file"),
    path("evidence/file/<int:evidence_id>/delete/", audit_evidence.evidence_delete, name="evidence_delete"),
    path("evidence/file/<int:evidence_id>/note/", audit_evidence.evidence_note, name="evidence_note"),
    path("teams/<int:team_id>/evidence/", audit_evidence.evidence_box, name="evidence_box"),
    path("s/<str:token>/upload/", school_stamps.stamp_phone_upload, name="stamp_phone_upload"),
    path("trash/", admin_views.trash, name="trash"),
    path("trash/<int:record_id>/restore/", admin_views.trash_restore, name="trash_restore"),
    path("trash/<int:record_id>/purge/", admin_views.trash_purge, name="trash_purge"),

    path("", home, name="home"),

    path(
        "teams/<int:team_id>/",
        team_detail,
        name="team_detail"
    ),

    # متابعة الفاحصين (المقرر ورئيس الفريق والمشرف العام)
    path(
        "library/",
        public_library,
        name="public_library"
    ),

    path(
        "indicators/",
        indicators,
        name="indicators"
    ),

    # التقارير: كشف تعديل الدرجات لكل فريق
    path(
        "teams/<int:team_id>/reports/technical-notes/",
        technical_notes_list,
        name="technical_notes_list"
    ),
path(
        "teams/<int:team_id>/reports/technical-notes-count/",
        technical_notes_count,
        name="technical_notes_count"
    ),
path(
        "teams/<int:team_id>/reports/technical-notes/<str:report>/export/<str:fmt>/",
        technical_notes_export,
        name="technical_notes_export"
    ),
path(
        "teams/<int:team_id>/reports/student-names/",
        grade_adjustments_names,
        name="grade_adjustments_names"
    ),
path(
        "teams/<int:team_id>/zero-grades/",
        zero_grades,
        name="zero_grades"
    ),
path(
        "teams/<int:team_id>/incomplete-tools/",
        incomplete_forms_view.incomplete_forms,
        name="incomplete_forms"
    ),
path(
        "teams/<int:team_id>/incomplete-tools/<int:pk>/",
        incomplete_forms_view.incomplete_form_edit,
        name="incomplete_form_edit"
    ),
path(
        "teams/<int:team_id>/zero-grades/export/<str:fmt>/",
        zero_grades_export,
        name="zero_grades_export"
    ),
path(
        "final-report/<str:school_type>/",
        final_report,
        name="final_report"
    ),
path(
        "final-report/<str:school_type>/export/<str:fmt>/",
        final_report_export,
        name="final_report_export"
    ),
path(
        "teams/<int:team_id>/reports/grade-adjustments-summary/",
        grade_adjustments_summary,
        name="grade_adjustments_summary"
    ),
path(
        "teams/<int:team_id>/reports/grade-adjustments-summary/export/<str:fmt>/",
        grade_adjustments_summary_export,
        name="grade_adjustments_summary_export"
    ),
path(
        "teams/<int:team_id>/reports/grade-adjustments/",
        grade_adjustments_report,
        name="grade_adjustments_report"
    ),

    path(
        "teams/<int:team_id>/reports/grade-adjustments/<str:subject>/",
        grade_adjustments_subject,
        name="grade_adjustments_subject"
    ),

    path(
        "teams/<int:team_id>/reports/grade-adjustments/<str:subject>/export/",
        grade_adjustments_print,
        name="grade_adjustments_print"
    ),

    path(
        "teams/<int:team_id>/follow-up/",
        team_followup,
        name="team_followup"
    ),

    path(
        "password-reset/",
        MemberPasswordResetView.as_view(),
        name="password_reset"
    ),
    path(
        "password-reset/sent/",
        MemberPasswordResetDoneView.as_view(),
        name="password_reset_done"
    ),
    path(
        "reset/<uidb64>/<token>/",
        MemberPasswordResetConfirmView.as_view(),
        name="password_reset_confirm"
    ),
    path(
        "reset/done/",
        MemberPasswordResetCompleteView.as_view(),
        name="password_reset_complete"
    ),

   path(
    "change-password/",
    MemberPasswordChangeView.as_view(),
    name="change_password"
),

    path(
        "password-changed/",
        auth_views.PasswordChangeDoneView.as_view(
            template_name="registration/password_changed.html"
        ),
        name="password_changed"
    ),
]


# عرض ملفات التنسيق والصور عند التشغيل خارج وضع التطوير (التشغيل التجريبي)
from django.conf import settings as _settings

if not _settings.DEBUG:
    from django.urls import re_path
    from django.views.static import serve

    urlpatterns += [
        re_path(
            r"^static/(?P<path>.*)$",
            serve,
            {"document_root": _settings.STATIC_ROOT},
        ),
    ]
