
from django.urls import path
from . import views

urlpatterns = [

    # استمارة الفيزياء الإلكترونية
    path(
        "examiners/physics/<int:team_id>/",
        views.physics_form,
        name="physics_form"
    ),

    # تصدير استمارة الفيزياء بصيغة Word
    path(
        "examiners/physics/<int:team_id>/export/<int:audit_id>/word/",
        views.export_physics_word,
        name="export_physics_word"
    ),

    # تصدير استمارة الفيزياء بصيغة PDF
    path(
        "examiners/physics/<int:team_id>/export/<int:audit_id>/pdf/",
        views.export_physics_pdf,
        name="export_physics_pdf"
    ),

    # الصفحة الرئيسية لمكتبة الاستمارات
    path(
        "",
        views.forms_library_home,
        name="forms_library_home"
    ),

    # تنزيل الاستمارات الفارغة
    path(
        "download/<int:form_id>/<str:file_type>/",
        views.download_blank_form,
        name="download_blank_form"
    ),

    

path(
    "examiners/physics/<int:team_id>/print/<int:audit_id>/",
    views.print_physics_page,
    name="print_physics_page",
),

path(
    "examiners/physics/<int:team_id>/saved/",
    views.saved_physics_forms,
    name="saved_physics_forms",
),

path(
    "examiners/physics/<int:team_id>/delete/<int:audit_id>/",
    views.delete_saved_physics_form,
    name="delete_saved_physics_form",
),


path(
    "examiners/<int:team_id>/teacher-roster/",
    views.teacher_roster,
    name="teacher_roster",
),

path(
    "examiners/<int:team_id>/student-lookup/",
    views.student_lookup,
    name="student_lookup",
),

path(
    "examiners/<int:team_id>/teacher-lookup/",
    views.teacher_lookup,
    name="teacher_lookup",
),

path(
    "examiners/<int:team_id>/saved-forms/",
    views.saved_forms_home,
    name="saved_forms_home",
),

]