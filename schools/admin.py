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
