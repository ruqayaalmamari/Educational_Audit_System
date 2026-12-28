from django.contrib import admin
from .models import School


@admin.register(School)
class SchoolAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "team", "directorate")
    list_filter = ("team", "directorate")
    search_fields = ("name", "code")

from .models import Student  # noqa: E402


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ("name", "student_id", "school_name", "section", "track")
    list_filter = ("is_private", "track")
    search_fields = ("name", "student_id", "serial_no", "school_name")


# ---------------- بوابة المدارس: الحجز والمواعيد ----------------
from django.urls import reverse  # noqa: E402
from django.utils.html import format_html  # noqa: E402

from .models import BookingChange, BookingWindow, SchoolDataSubmission, SchoolRepresentative, SchoolVisit  # noqa: E402


@admin.register(BookingWindow)
class BookingWindowAdmin(admin.ModelAdmin):
    list_display = ("is_open", "start_date", "end_date", "settings_page")
    fields = ("is_open", "start_date", "end_date", "weekdays", "closed_dates", "note")

    @admin.display(description="صفحة الإعدادات الكاملة")
    def settings_page(self, obj):
        return format_html('<a href="{}">فتح إعدادات بوابة المدارس ←</a>', reverse("school_portal_admin"))


@admin.register(SchoolVisit)
class SchoolVisitAdmin(admin.ModelAdmin):
    """مواعيد فحص المدارس: تغيير التاريخ من هنا يُرسل تنبيهًا للمدرسة كما في خطة الزيارات."""
    list_display = ("school", "team", "visit_date", "booked_by", "booked_phone", "booked_at")
    list_filter = ("team", "visit_date")
    search_fields = ("school__name", "school__code")
    list_editable = ("visit_date",)
    date_hierarchy = "visit_date"
    autocomplete_fields = ("school",)

    def save_model(self, request, obj, form, change):
        old = SchoolVisit.objects.filter(pk=obj.pk).values_list("visit_date", flat=True).first() if obj.pk else None
        super().save_model(request, obj, form, change)
        if change and old and old != obj.visit_date:
            try:
                from .portal import notify_change, staff_name
                notify_change(request, obj.school, old, obj.visit_date, staff_name(request.user), "")
            except Exception:  # noqa: BLE001
                pass


@admin.register(BookingChange)
class BookingChangeAdmin(admin.ModelAdmin):
    list_display = ("at", "school", "old_date", "new_date", "by_name", "by_phone", "email_status")
    list_filter = ("email_status", "school__team")
    search_fields = ("school__name", "by_name", "by_phone")
    readonly_fields = [f.name for f in BookingChange._meta.fields]

    def has_add_permission(self, request):
        return False


@admin.register(SchoolDataSubmission)
class SchoolDataSubmissionAdmin(admin.ModelAdmin):
    list_display = ("submitted_at", "school", "teachers", "reps", "summary")
    list_filter = ("school__team",)
    search_fields = ("school__name",)


@admin.register(SchoolRepresentative)
class SchoolRepresentativeAdmin(admin.ModelAdmin):
    list_display = ("school", "name", "job_title", "phone", "email")
    list_filter = ("school__team",)
    search_fields = ("school__name", "name", "phone", "email")


from .models import CertificatePublication  # noqa: E402


@admin.register(CertificatePublication)
class CertificatePublicationAdmin(admin.ModelAdmin):
    list_display = ("team", "year", "semester", "published_at", "published_by")
    list_filter = ("team", "year", "semester")
