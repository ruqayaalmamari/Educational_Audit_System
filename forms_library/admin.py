
from django.contrib import admin
from .models import BlankForm


@admin.register(BlankForm)
class BlankFormAdmin(admin.ModelAdmin):

    list_display = (
        "name",
        "category",
        "uploaded_at",
    )

    list_filter = (
        "category",
    )

    search_fields = ("name",)

    readonly_fields = ("uploaded_at",)

    fields = (
        "name",
        "category",
        "word_file",
        "pdf_file",
        "uploaded_at",
    )

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    # عند الدخول من صفحة المكتبة يعود المدير إليها بعد الحفظ أو الحذف
    def _back_to_library(self, request):
        from django.shortcuts import redirect
        if request.GET.get("from") == "library":
            return redirect("public_library")
        return None

    def response_add(self, request, obj, post_url_continue=None):
        if "_addanother" not in request.POST and "_continue" not in request.POST:
            back = self._back_to_library(request)
            if back:
                return back
        return super().response_add(request, obj, post_url_continue)

    def response_change(self, request, obj):
        if "_addanother" not in request.POST and "_continue" not in request.POST:
            back = self._back_to_library(request)
            if back:
                return back
        return super().response_change(request, obj)

    def response_delete(self, request, obj_display, obj_id):
        back = self._back_to_library(request)
        if back:
            return back
        return super().response_delete(request, obj_display, obj_id)


from .models import PhysicsAudit, PhysicsGradeAdjustment


class PhysicsGradeAdjustmentInline(admin.TabularInline):
    model = PhysicsGradeAdjustment
    extra = 0


@admin.register(PhysicsAudit)
class PhysicsAuditAdmin(admin.ModelAdmin):
    """جميع الاستمارات المحفوظة لكل الفرق — للمدير صلاحية التعديل والحذف."""
    list_display = ("id", "subject", "school", "teacher_name", "examiner", "team", "is_completed", "updated_at")
    list_filter = ("team", "subject", "is_completed", "academic_year")
    search_fields = ("teacher_name", "teacher_file_number", "school__name", "examiner__username")
    inlines = [PhysicsGradeAdjustmentInline]
