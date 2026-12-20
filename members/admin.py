from django.contrib import admin
from .models import TeamMember, MemberAccess



@admin.register(MemberAccess)
class MemberAccessAdmin(admin.ModelAdmin):


    list_display = (
        "user",
        "member",
        "get_file_number",
        "get_team",
        "get_account_status",
        "must_change_password",
        "credentials_delivered",
        "credentials_delivered_at",
    )

    list_filter = (
        "user__is_active",
        "must_change_password",
        "credentials_delivered",
    )

    readonly_fields = (
        "credentials_delivered",
        "credentials_delivered_at",
    )

    @admin.display(description="الفريق")
    def get_team(self, obj):
        return obj.member.get_team_display()

    @admin.display(description="رقم الملف الوظيفي")
    def get_file_number(self, obj):
        return obj.member.file_number or "غير متوفر"

    @admin.display(description="حالة الحساب", boolean=True)
    def get_account_status(self, obj):
        return obj.user.is_active


@admin.register(TeamMember)
class TeamMemberAdmin(admin.ModelAdmin):
    list_display = ("name", "file_number", "team", "role", "specialization", "phone")
    list_filter = ("team", "role")
    search_fields = ("name", "file_number", "phone")
