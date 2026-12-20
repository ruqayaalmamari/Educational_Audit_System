from django.apps import AppConfig


class DashboardConfig(AppConfig):
    name = 'dashboard'
    # جداول هذا التطبيق أُنشئت بمعرّف AutoField
    default_auto_field = "django.db.models.AutoField"

    def ready(self):
        # سجل العمليات وسلة المحذوفات
        from . import audit

        audit.connect()
