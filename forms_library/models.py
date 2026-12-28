
from django.db import models
from django.core.validators import FileExtensionValidator


class BlankForm(models.Model):

    name = models.CharField(
        "اسم الاستمارة",
        max_length=200
    )

    CATEGORY_CHOICES = [
        ("general", "الاستمارات العامة"),
        ("applied", "العلوم التطبيقية"),
        ("humanities", "العلوم الإنسانية"),
        ("library", "المكتبة العامة (الضوابط والموجهات)"),
        ("additional", "الاستمارات الإضافية"),
        ("results", "استمارات النتائج"),
    ]

    category = models.CharField(
        "المجلد",
        max_length=20,
        choices=CATEGORY_CHOICES,
        default="general",
    )


    word_file = models.FileField(
        "ملف Word",
        upload_to="blank_forms/word/",
        validators=[
            FileExtensionValidator(
                allowed_extensions=["doc", "docx"]
            )
        ],
        blank=True
    )

    pdf_file = models.FileField(
        "ملف PDF",
        upload_to="blank_forms/pdf/",
        validators=[
            FileExtensionValidator(
                allowed_extensions=["pdf"]
            )
        ],
        blank=True
    )

    uploaded_at = models.DateTimeField(
        "تاريخ الرفع",
        auto_now_add=True
    )

    class Meta:
        verbose_name = "استمارة فارغة"
        verbose_name_plural = "الاستمارات الفارغة"
        ordering = ["name"]

    def __str__(self):
        return self.name

from django.conf import settings
from schools.models import School


class PhysicsAudit(models.Model):

    SUBJECT_CHOICES = [
        ("physics", "الفيزياء"),
        ("chemistry", "الكيمياء"),
        ("biology", "الأحياء"),
        ("environmental_science", "العلوم البيئية"),

        ("physics_bilingual", "Physics"),
        ("chemistry_bilingual", "Chemistry"),
        ("biology_bilingual", "Biology"),

        ("advanced_math", "الرياضيات المتقدمة"),
        ("basic_math", "الرياضيات الأساسية"),
        ("ict", "تقنية المعلومات وتكنولوجيا الاتصالات (ICT)"),

        ("advanced_math_bilingual", "Advanced Mathematics"),
        ("basic_math_bilingual", "Basic Mathematics"),
        ("ict_bilingual", "Information and Communication Technology"),

        # العلوم الإنسانية
        ("arabic_language", "اللغة العربية"),
        ("islamic_education", "التربية الإسلامية"),
        ("social_studies", "الدراسات الاجتماعية (هذا وطني)"),
        ("history", "العالم من حولي"),
        ("geography", "الجغرافيا والتقنيات الحديثة"),
        ("fine_arts", "الفنون التشكيلية"),
        ("music", "المهارات الموسيقية"),
        ("school_sports", "الرياضة المدرسية"),
        ("english_bilingual", "English Bilingual"),
        ("english_core", "English Core"),
        ("english_elective", "English Electives"),

    ]

    academic_year = models.CharField(
    "العام الدراسي",
    max_length=20,
    default="2026\\2027م",
)


    subject = models.CharField(
        "المادة الدراسية",
        max_length=30,
        choices=SUBJECT_CHOICES,
        default="physics",
        db_index=True,
    )

    teacher_name = models.CharField(
        "اسم المعلم",
        max_length=200,
        blank=True
    )

    teacher_file_number = models.CharField(
        "رقم ملف المعلم",
        max_length=50,
        blank=True
    )

    appointment_year = models.CharField(
        "عام التعيين",
        max_length=10,
        blank=True
    )

    teacher_specialization = models.CharField(
        "تخصص المعلم",
        max_length=150,
        blank=True
    )

    governorate = models.CharField(
        "المحافظة",
        max_length=100,
        blank=True
    )

    semester = models.CharField(
    "الفصل الدراسي",
    max_length=10,
    choices=[
        ("first", "الأول"),
        ("second", "الثاني"),
    ],
    default="first",
)

    visit_date = models.DateField(
        "تاريخ الزيارة",
        null=True,
        blank=True
    )

    school = models.ForeignKey(
        School,
        on_delete=models.PROTECT,
        verbose_name="المدرسة"
    )

    examiner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        verbose_name="الفاحص"
    )

    team = models.IntegerField(
        "الفريق"
    )

    created_at = models.DateTimeField(
        "تاريخ الإنشاء",
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        "آخر تعديل",
        auto_now=True
    )

    is_completed = models.BooleanField(
        "مكتملة",
        default=False
    )

    # اعتماد رئيس الفريق (يظهر توقيعه في الاستمارة بعد الاعتماد)
    approved_at = models.DateTimeField(
        "تاريخ اعتماد رئيس الفريق",
        null=True,
        blank=True
    )

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_audits",
        verbose_name="اعتمدها"
    )

    # «المعلم غير موافق عليه»: تنتهي الاستمارة دون اعتماد رئيس الفريق وتُصدَّر بعبارة حمراء
    teacher_refused_at = models.DateTimeField(
        "تاريخ تسجيل «المعلم غير موافق عليه»",
        null=True,
        blank=True
    )

    teacher_refused_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="سجّل «المعلم غير موافق عليه»"
    )

    # إرجاع الاستمارة للفاحص بملاحظة من رئيس الفريق
    returned_at = models.DateTimeField(
        "تاريخ الإرجاع للفاحص",
        null=True,
        blank=True
    )

    returned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="returned_audits",
        verbose_name="أرجعها"
    )

    return_note = models.TextField(
        "ملاحظة الإرجاع",
        blank=True
    )

    # إرسال نسخة من الاستمارة المعتمدة إلى المدرسة
    school_sent_at = models.DateTimeField("تاريخ الإرسال للمدرسة", null=True, blank=True)
    school_sent_via = models.CharField("طريقة الإرسال للمدرسة", max_length=20, blank=True)
    school_sent_to = models.CharField("أُرسلت إلى", max_length=200, blank=True)
    school_sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="school_sent_audits",
        verbose_name="أرسلها للمدرسة",
    )

    resubmitted_at = models.DateTimeField(
        "تاريخ إعادة الإرسال",
        null=True,
        blank=True
    )

    # توقيع المعلم الإلكتروني (صورة PNG) أو ورقي (فارغ)
    teacher_signature = models.BinaryField(
        "توقيع المعلم الإلكتروني",
        null=True,
        blank=True
    )

    teacher_signed_at = models.DateTimeField(
        "تاريخ توقيع المعلم",
        null=True,
        blank=True
    )

    # توقيع الفاحص الإلكتروني: يُطلب عند كل حفظ قبل توقيع المعلم
    examiner_signed_at = models.DateTimeField(
        "تاريخ توقيع الفاحص",
        null=True,
        blank=True
    )

    homework_notes = models.TextField(
        "الملاحظات الفنية على الواجبات المنزلية",
        blank=True
    )

    inquiry_practical_notes = models.TextField(
        "الملاحظات الفنية على اختبار الاستقصاء العلمي والمهارات العملية",
        blank=True
    )

    short_tests_notes = models.TextField(
        "الملاحظات الفنية على الاختبارات القصيرة",
        blank=True
    )

    # الأداة الرابعة (مثل استمارة تقنية المعلومات)
    tool_4_notes = models.TextField(
        "الملاحظات الفنية على أداة التقويم الرابعة",
        blank=True,
        default=""
    )

    # الأدوات من الخامسة فما بعد (استمارات اللغة الإنجليزية)
    extra_tool_notes = models.JSONField(
        "الملاحظات الفنية على بقية أدوات التقويم",
        blank=True,
        default=dict
    )
    
    professional_program_1 = models.TextField(
        "برنامج الإنماء المهني المقترح الأول",
        blank=True,
        default=""
    )

    professional_program_2 = models.TextField(
        "برنامج الإنماء المهني المقترح الثاني",
        blank=True,
        default=""
    )


    
    class Meta:
        verbose_name = "استمارة فحص العلوم التطبيقية"
        verbose_name_plural = "استمارات فحص العلوم التطبيقية"
        ordering = ["-created_at"]

    def __str__(self):
        return (
            f"{self.get_subject_display()} - "
            f"{self.school.name} - {self.teacher_name}"
        )


class PhysicsGradeAdjustment(models.Model):

    audit = models.ForeignKey(
        PhysicsAudit,
        on_delete=models.CASCADE,
        related_name="grade_adjustments",
        verbose_name="استمارة الفيزياء",
    )

    custom_adjustment_reason = models.TextField(
        blank=True,
        default="",
        verbose_name="سبب التعديل اليدوي",
    )


    seat_number = models.CharField(
        "رقم الجلوس", max_length=30
    )

    student_name = models.CharField(
        "اسم الطالب", max_length=200
    )

    grade_before = models.DecimalField(
        "الدرجة قبل التعديل",
        max_digits=6,
        decimal_places=2
    )

    grade_after = models.DecimalField(
        "الدرجة بعد التعديل",
        max_digits=6,
        decimal_places=2
    )

    adjustment_reason = models.CharField(
        "سبب التعديل", max_length=200
    )

    assessment_tool = models.CharField(
        "نوع أداة التقويم", max_length=150
    )

    class Meta:
        verbose_name = "حالة تعديل درجة - الفيزياء"
        verbose_name_plural = "حالات تعديل الدرجات - الفيزياء"

    def __str__(self):
        return f"{self.student_name} - {self.seat_number}"

class AuditSubject(models.Model):
    LANGUAGE_CHOICES = [
        ("ar", "العربية"),
        ("en", "الإنجليزية"),
    ]

    name = models.CharField(max_length=200, unique=True)
    language = models.CharField(
        max_length=2,
        choices=LANGUAGE_CHOICES,
        default="ar",
    )
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class AssessmentTool(models.Model):
    subject = models.ForeignKey(
        AuditSubject,
        on_delete=models.CASCADE,
        related_name="assessment_tools",
    )
    name = models.CharField(max_length=250)
    max_score = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
    )
    display_order = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["display_order", "id"]

    def __str__(self):
        return f"{self.subject.name} - {self.name}"


class TechnicalObservation(models.Model):
    text = models.TextField(unique=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.text

class GradeAdjustmentReason(models.Model):
    number = models.PositiveSmallIntegerField(
        unique=True,
        verbose_name="رقم السبب"
    )
    description = models.TextField(
        verbose_name="وصف السبب"
    )
    is_active = models.BooleanField(
        default=True
    )

    class Meta:
        ordering = ["number"]
        verbose_name = "سبب تعديل درجة"
        verbose_name_plural = "أسباب تعديل الدرجات"

    def __str__(self):
        return f"{self.number} - {self.description}"

class GradeAdjustmentTool(models.Model):
    name_ar = models.CharField(
        max_length=250,
        verbose_name="اسم أداة التقويم بالعربية"
    )

    name_en = models.CharField(
        max_length=250,
        verbose_name="اسم أداة التقويم بالإنجليزية"
    )

    display_order = models.PositiveIntegerField(
        default=1,
        verbose_name="ترتيب الظهور"
    )

    is_active = models.BooleanField(
        default=True,
        verbose_name="مفعّل"
    )

    class Meta:
        ordering = ["display_order", "id"]
        verbose_name = "أداة تقويم لتعديل الدرجات"
        verbose_name_plural = "أدوات التقويم لتعديل الدرجات"

    def __str__(self):
        return self.name_ar


class AuditReview(models.Model):
    """سجل مراجعة الاستمارة: إرجاع، إعادة إرسال، اعتماد، إلغاء اعتماد."""

    ACTION_CHOICES = [
        ("returned", "أُرجعت للفاحص"),
        ("resubmitted", "أُعيد إرسالها بعد التعديل"),
        ("approved", "اعتُمدت"),
        ("unapproved", "أُلغي اعتمادها"),
    ]

    audit = models.ForeignKey(
        PhysicsAudit,
        on_delete=models.CASCADE,
        related_name="reviews",
        verbose_name="الاستمارة"
    )
    action = models.CharField("الإجراء", max_length=20, choices=ACTION_CHOICES)
    note = models.TextField("الملاحظة", blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="المستخدم"
    )
    user_name = models.CharField("الاسم", max_length=255, blank=True)
    created_at = models.DateTimeField("التاريخ", auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name = "مراجعة استمارة"
        verbose_name_plural = "سجل مراجعة الاستمارات"

    def __str__(self):
        return f"{self.get_action_display()} – {self.audit_id}"


def _evidence_path(instance, filename):
    import os
    import uuid

    ext = os.path.splitext(filename)[1].lower()[:10]
    return f"evidence/{instance.audit.team}/{instance.audit_id}/{uuid.uuid4().hex}{ext}"


class AuditEvidence(models.Model):
    """دليل موثق للاستمارة (صورة أو ملف) يرفعه الفاحص اختياريًا."""

    KIND_CHOICES = [("image", "صورة"), ("pdf", "PDF"), ("doc", "مستند"), ("sheet", "جدول"), ("other", "ملف")]

    audit = models.ForeignKey(
        PhysicsAudit, verbose_name="الاستمارة", on_delete=models.CASCADE, related_name="evidence"
    )
    file = models.FileField("الملف", upload_to=_evidence_path, max_length=300)
    original_name = models.CharField("اسم الملف", max_length=255)
    content_type = models.CharField("نوع المحتوى", max_length=120, blank=True)
    kind = models.CharField("النوع", max_length=10, choices=KIND_CHOICES, default="other")
    size = models.PositiveIntegerField("الحجم", default=0)
    note = models.CharField("وصف", max_length=300, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="رفعه", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    uploaded_at = models.DateTimeField("وقت الرفع", auto_now_add=True)

    class Meta:
        verbose_name = "دليل استمارة"
        verbose_name_plural = "أدلة الاستمارات"
        ordering = ["uploaded_at", "id"]

    def __str__(self):
        return f"{self.original_name} – {self.audit_id}"
