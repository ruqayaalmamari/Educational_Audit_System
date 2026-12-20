from django.contrib import admin

from .models import ActivityLog, DeletedRecord, FinalReport, ForumPost, ZeroGradeStudent


@admin.register(FinalReport)
class FinalReportAdmin(admin.ModelAdmin):
    list_display = ("school_type", "academic_year", "semester", "updated_at", "updated_by")


@admin.register(ZeroGradeStudent)
class ZeroGradeStudentAdmin(admin.ModelAdmin):
    list_display = ("student_name", "seat_number", "school_name", "subject", "team", "academic_year", "semester")
    list_filter = ("team", "academic_year", "semester")
    search_fields = ("student_name", "seat_number", "school_name")


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "username", "action", "target_type", "description", "team", "ip")
    list_filter = ("action", "target_type", "team")
    search_fields = ("username", "description", "ip")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(ForumPost)
class ForumPostAdmin(admin.ModelAdmin):
    list_display = ("created_at", "author_name", "kind", "channel", "team", "title", "pinned")
    list_filter = ("kind", "channel", "team", "pinned")
    search_fields = ("title", "body", "author_name")
