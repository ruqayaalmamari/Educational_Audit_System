from django.db import models
from django.conf import settings
from django.utils import timezone

class TeamMember(models.Model):
    TEAM_CHOICES = [
        (1, "الفريق الأول"),
        (2, "الفريق الثاني"),
        (3, "الفريق الثالث"),
        (4, "الفريق الرابع"),
    ]

    ROLE_CHOICES = [
        ("leader", "رئيس الفريق"),
        ("secretary", "المقرر"),
        ("examiner", "فاحص"),
        ("supervisor", "مشرف عام"),
    ]

    name = models.CharField(
        "اسم العضو", max_length=255
    )

    file_number = models.CharField(
        "رقم الملف", max_length=30, blank=True
    )

    phone = models.CharField(
        "رقم الهاتف", max_length=30, blank=True
    )

    specialization = models.CharField(
        "التخصص أو المسمى الوظيفي",
        max_length=255, blank=True
    )

    # المشرف العام لا يتبع فريقًا محددًا (يطّلع على جميع الفرق)
    team = models.IntegerField(
        "الفريق", choices=TEAM_CHOICES,
        null=True, blank=True
    )

    role = models.CharField(
        "الدور في الفريق",
        max_length=20,
        choices=ROLE_CHOICES,
        default="examiner"
    )

    list_order = models.PositiveIntegerField(
        "الترتيب في القائمة", default=0
    )

    class Meta:
        verbose_name = "عضو فريق"
        verbose_name_plural = "أعضاء الفرق"
        ordering = ["team", "list_order", "name"]

    def __str__(self):
        return self.name

    from django.conf import settings


class MemberAccess(models.Model):

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        verbose_name="حساب المستخدم"
    )

    member = models.OneToOneField(
        "TeamMember",
        on_delete=models.PROTECT,
        verbose_name="عضو الفريق"
    )

    must_change_password = models.BooleanField(
        "يجب تغيير كلمة المرور",
        default=True
    )
    credentials_delivered = models.BooleanField(
        default=False,
        verbose_name="تم تسليم بيانات الدخول"
    )

    credentials_delivered_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="تاريخ تسليم بيانات الدخول"
    )

    def save(self, *args, **kwargs):
        if self.credentials_delivered:
            if self.credentials_delivered_at is None:
                self.credentials_delivered_at = timezone.now()
        else:
            self.credentials_delivered_at = None

        super().save(*args, **kwargs)


    class Meta:
        verbose_name = "صلاحية عضو"
        verbose_name_plural = "صلاحيات الأعضاء"

    def __str__(self):
        return f"{self.user.username} - {self.member.get_team_display()}"