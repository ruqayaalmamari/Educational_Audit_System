from django.conf import settings
from django.db import models

# Create your models here.


class FinalReport(models.Model):
    """
    التقرير الختامي لرئيس فريق الفحص والتدقيق النهائي لنوع مدارس
    (حكومية/خاصة) في عام وفصل: يُحفظ هنا الجزء اليدوي (الصعوبات والمقترحات)،
    أما أعداد المعلمين فتُحسب تلقائيًا من استمارات الفحص والتدقيق.
    """

    SCHOOL_TYPE_CHOICES = [
        ("government", "المدارس الحكومية"),
        ("private", "المدارس الخاصة"),
    ]

    school_type = models.CharField(
        "نوع المدارس", max_length=20, choices=SCHOOL_TYPE_CHOICES
    )
    academic_year = models.CharField("العام الدراسي", max_length=20)
    semester = models.CharField("الفصل الدراسي", max_length=10)
    difficulties = models.JSONField(
        "الصعوبات والمقترحات", default=list, blank=True
    )
    # تواقيع رئيسي الفريقين والمشرف العام: {"leader_1": {"user_id": 5, "at": "..."}, ...}
    signatures = models.JSONField("التواقيع", default=dict, blank=True)
    updated_at = models.DateTimeField("آخر تحديث", auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="آخر من حدّث",
    )

    class Meta:
        verbose_name = "التقرير الختامي لرئيس الفريق"
        verbose_name_plural = "التقارير الختامية لرؤساء الفرق"
        constraints = [
            models.UniqueConstraint(
                fields=["school_type", "academic_year", "semester"],
                name="unique_final_report_period",
            )
        ]

    def __str__(self):
        return f"{self.get_school_type_display()} – {self.academic_year} – {self.semester}"


class ZeroGradeStudent(models.Model):
    """طالب حاصل على درجة (صفر) في التقويم المستمر ضمن كشف الفريق."""

    team = models.IntegerField("الفريق")
    academic_year = models.CharField("العام الدراسي", max_length=20)
    semester = models.CharField("الفصل الدراسي", max_length=10)
    school_name = models.CharField("اسم المدرسة", max_length=255, blank=True)
    seat_number = models.CharField("رقم الجلوس", max_length=30, blank=True)
    student_name = models.CharField("اسم الطالب", max_length=255)
    subject = models.CharField("المادة", max_length=150, blank=True)
    reason = models.TextField("الأسباب", blank=True)
    source = models.CharField(
        "المصدر", max_length=10, default="manual",
        choices=[("file", "ملف مرفوع"), ("manual", "إدخال يدوي")],
    )
    created_at = models.DateTimeField("تاريخ الإضافة", auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="أضافه",
    )

    class Meta:
        verbose_name = "طالب حاصل على صفر"
        verbose_name_plural = "الطلبة الحاصلون على صفر"
        ordering = ["school_name", "id"]

    def __str__(self):
        return f"{self.student_name} – {self.subject}"


class ActivityLog(models.Model):
    """سجل العمليات: من أضاف أو عدّل أو حذف ماذا ومتى."""

    ACTION_CHOICES = [
        ("create", "إضافة"),
        ("update", "تعديل"),
        ("delete", "حذف"),
        ("restore", "استرجاع"),
        ("purge", "حذف نهائي"),
        ("login", "دخول"),
        ("logout", "خروج"),
        ("login_failed", "محاولة دخول فاشلة"),
    ]

    created_at = models.DateTimeField("الوقت", auto_now_add=True, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="المستخدم",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="activity_logs",
    )
    username = models.CharField("اسم المستخدم", max_length=150, blank=True)
    action = models.CharField("العملية", max_length=20, choices=ACTION_CHOICES, db_index=True)
    target_type = models.CharField("النوع", max_length=100, blank=True)
    target_id = models.CharField("المعرّف", max_length=50, blank=True)
    description = models.TextField("التفاصيل", blank=True)
    team = models.IntegerField("الفريق", null=True, blank=True)
    ip = models.CharField("عنوان الجهاز", max_length=64, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "عملية"
        verbose_name_plural = "سجل العمليات"

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.username} {self.get_action_display()}"


class DeletedRecord(models.Model):
    """سلة المحذوفات: نسخة كاملة من العنصر المحذوف وما يرتبط به."""

    deleted_at = models.DateTimeField("وقت الحذف", auto_now_add=True, db_index=True)
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="حذفه",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    deleted_by_name = models.CharField("اسم من حذفه", max_length=150, blank=True)
    target_type = models.CharField("النوع", max_length=100)
    model_label = models.CharField(max_length=100)
    object_id = models.CharField(max_length=50)
    description = models.TextField("الوصف", blank=True)
    team = models.IntegerField("الفريق", null=True, blank=True)
    related_count = models.PositiveIntegerField("عناصر مرتبطة", default=0)
    data = models.TextField()
    restored_at = models.DateTimeField("وقت الاسترجاع", null=True, blank=True)
    restored_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="استرجعه",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        ordering = ["-deleted_at", "-id"]
        verbose_name = "عنصر محذوف"
        verbose_name_plural = "سلة المحذوفات"

    def __str__(self):
        return f"{self.target_type}: {self.description}"


class MemberSignature(models.Model):
    """التوقيع الإلكتروني للعضو (صورة PNG شفافة)."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name="المستخدم",
        on_delete=models.CASCADE,
        related_name="signature",
    )
    image = models.BinaryField("صورة التوقيع")
    updated_at = models.DateTimeField("آخر تحديث", auto_now=True)

    class Meta:
        verbose_name = "توقيع عضو"
        verbose_name_plural = "تواقيع الأعضاء"

    def __str__(self):
        return f"توقيع {self.user}"


class ForumPost(models.Model):
    """منشورات لوحة النقاش وردودها (الرد منشور له parent)."""

    CHANNEL_CHOICES = [("general", "عام"), ("team", "الفريق")]
    KIND_CHOICES = [
        ("alert", "تنبيه"),
        ("circular", "تعميم"),
        ("question", "استفسار"),
        ("note", "ملاحظة"),
    ]

    channel = models.CharField("القناة", max_length=10, choices=CHANNEL_CHOICES, default="general", db_index=True)
    team = models.IntegerField("الفريق", null=True, blank=True, db_index=True)
    kind = models.CharField("النوع", max_length=10, choices=KIND_CHOICES, default="note")
    title = models.CharField("العنوان", max_length=200, blank=True)
    body = models.TextField("النص")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="الكاتب",
        null=True, blank=True, on_delete=models.SET_NULL, related_name="forum_posts",
    )
    author_name = models.CharField("اسم الكاتب", max_length=255, blank=True)
    author_role = models.CharField("وظيفة الكاتب", max_length=255, blank=True)
    parent = models.ForeignKey(
        "self", verbose_name="رد على", null=True, blank=True,
        on_delete=models.CASCADE, related_name="replies",
    )
    pinned = models.BooleanField("مثبت", default=False)
    attachment = models.FileField("مرفق", upload_to="forum/%Y/%m/", blank=True)
    attachment_name = models.CharField("اسم المرفق", max_length=255, blank=True)
    emailed = models.BooleanField("أُرسل بالبريد", default=False)
    edited = models.BooleanField("عُدّل", default=False)
    created_at = models.DateTimeField("تاريخ النشر", auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField("آخر تعديل", auto_now=True)
    last_activity = models.DateTimeField("آخر نشاط", null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["-pinned", "-last_activity", "-id"]
        verbose_name = "منشور"
        verbose_name_plural = "لوحة النقاش"

    def __str__(self):
        return self.title or self.body[:60]


class ForumRead(models.Model):
    """قراءة المنشور و«تم الاطلاع» لكل مستخدم."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    post = models.ForeignKey(ForumPost, on_delete=models.CASCADE, related_name="reads")
    read_at = models.DateTimeField("آخر قراءة")
    acknowledged_at = models.DateTimeField("تم الاطلاع", null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "post"], name="unique_forum_read"),
        ]
        verbose_name = "قراءة منشور"
        verbose_name_plural = "قراءات المنشورات"


class Message(models.Model):
    """البريد الداخلي بين الأعضاء (رسالة لكل مستلم، والرسائل الجماعية تشترك في group)."""

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="المرسل",
        null=True, on_delete=models.SET_NULL, related_name="sent_messages",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="المستلم",
        on_delete=models.CASCADE, related_name="received_messages",
    )
    group = models.CharField("مجموعة الإرسال", max_length=40, db_index=True, blank=True)
    subject = models.CharField("الموضوع", max_length=200)
    body = models.TextField("النص")
    attachment = models.FileField("مرفق", upload_to="mail/%Y/%m/", blank=True)
    attachment_name = models.CharField("اسم المرفق", max_length=255, blank=True)
    reply_to = models.ForeignKey(
        "self", verbose_name="ردًا على", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    created_at = models.DateTimeField("تاريخ الإرسال", auto_now_add=True, db_index=True)
    read_at = models.DateTimeField("تاريخ القراءة", null=True, blank=True)
    sender_deleted = models.BooleanField(default=False)
    recipient_deleted = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "رسالة"
        verbose_name_plural = "البريد الداخلي"

    def __str__(self):
        return self.subject


class ReportSignoff(models.Model):
    """اعتماد الكشوف (رئيس الفريق ثم المشرف العام) لكل فريق وعام وفصل."""

    report = models.CharField("الكشف", max_length=40)
    team = models.IntegerField("الفريق")
    academic_year = models.CharField("العام الدراسي", max_length=20)
    semester = models.CharField("الفصل الدراسي", max_length=10)
    signatures = models.JSONField("التواقيع", default=dict, blank=True)
    fingerprint = models.CharField("بصمة البيانات", max_length=120, blank=True)
    updated_at = models.DateTimeField("آخر تحديث", auto_now=True)

    class Meta:
        verbose_name = "اعتماد كشف"
        verbose_name_plural = "اعتماد الكشوف"
        constraints = [
            models.UniqueConstraint(
                fields=["report", "team", "academic_year", "semester"],
                name="unique_report_signoff",
            )
        ]

    def __str__(self):
        return f"{self.report} – الفريق {self.team} – {self.academic_year}"


class IncompleteToolsForm(models.Model):
    """استمارة غير المستكمل لأدوات التقويم المستمر (نسخة إلكترونية تُعبّأ وتُوقّع)."""

    team = models.IntegerField("الفريق")
    academic_year = models.CharField("العام الدراسي", max_length=20)
    semester = models.CharField("الفصل الدراسي", max_length=10)
    school_name = models.CharField("المدرسة", max_length=255, blank=True)
    student_name = models.CharField("اسم الطالب", max_length=255)
    grade = models.CharField("الصف", max_length=50, blank=True)
    section = models.CharField("الشعبة", max_length=20, blank=True)
    subject = models.CharField("المادة", max_length=150, blank=True)
    # خمسة صفوف: {"tool", "status": y/n, "other", "f": [{"date"}×3]}
    rows = models.JSONField("أدوات التقويم والمتابعة", default=list, blank=True)
    # أسماء الموقّعين أسفل الاستمارة: {"teacher": "...", "senior": "...", "principal": "..."}
    signers = models.JSONField("الموقّعون", default=dict, blank=True)
    created_at = models.DateTimeField("تاريخ الإنشاء", auto_now_add=True)
    updated_at = models.DateTimeField("آخر تحديث", auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="+", verbose_name="أنشأها",
    )

    class Meta:
        verbose_name = "استمارة غير المستكمل لأدوات التقويم"
        verbose_name_plural = "استمارات غير المستكمل لأدوات التقويم"
        ordering = ["school_name", "student_name", "id"]

    def __str__(self):
        return f"{self.student_name} – {self.subject}"


class IncompleteSignature(models.Model):
    """توقيع في الاستمارة: إلكتروني (صورة) أو ورقي (يوقّع على النسخة المطبوعة)."""

    form = models.ForeignKey(IncompleteToolsForm, on_delete=models.CASCADE, related_name="signatures")
    # r{صف}a{إجراء}s = الطالب ، r{صف}a{إجراء}p = ولي الأمر ، teacher/senior/principal
    slot = models.CharField(max_length=20)
    mode = models.CharField(max_length=12, choices=[("electronic", "إلكتروني"), ("paper", "ورقي")])
    image = models.BinaryField(null=True, blank=True)
    signed_at = models.DateTimeField(null=True, blank=True)
    signed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )

    class Meta:
        unique_together = [("form", "slot")]


class StudentMark(models.Model):
    """درجة طالب في مادة من سجل التقويم المستمر المستورد (ملف البوابة التعليمية)."""

    academic_year = models.CharField("العام الدراسي", max_length=20, db_index=True)
    semester = models.CharField("الفصل الدراسي", max_length=10)
    school = models.ForeignKey("schools.School", verbose_name="المدرسة", on_delete=models.CASCADE, related_name="+")
    school_code = models.CharField("رمز المدرسة", max_length=20, blank=True)
    student_id = models.CharField("رقم الطالب", max_length=20, blank=True)
    serial_no = models.CharField("الرقم التسلسلي", max_length=30, blank=True)
    student_name = models.CharField("اسم الطالب", max_length=255)
    section = models.CharField("الشعبة", max_length=20, blank=True)
    subject = models.CharField("المادة", max_length=150)
    family = models.CharField("مادة الاستمارة", max_length=40, blank=True)
    bilingual = models.BooleanField("ثنائي اللغة", default=False)
    edu_system = models.CharField("النظام", max_length=60, blank=True)
    mark = models.DecimalField("الدرجة", max_digits=7, decimal_places=2, null=True, blank=True)
    absent = models.BooleanField("غائب", default=False)
    action = models.CharField("الإجراء", max_length=150, blank=True)
    exam_type = models.CharField("نوع التقويم (T = معتمد)", max_length=10, blank=True)
    approved = models.CharField("حالة الاعتماد في الملف", max_length=10, blank=True)
    imported_at = models.DateTimeField("تاريخ الاستيراد", auto_now_add=True)

    class Meta:
        verbose_name = "درجة طالب (سجل التقويم)"
        verbose_name_plural = "سجل درجات التقويم المستمر"
        indexes = [models.Index(fields=["school", "family", "academic_year", "semester"], name="mark_school_family")]

    def __str__(self):
        return f"{self.student_name} – {self.subject}: {self.mark}"
