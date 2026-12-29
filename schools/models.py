from django.db import models


class School(models.Model):
    TEAM_CHOICES = [
        (1, "الفريق الأول"),
        (2, "الفريق الثاني"),
        (3, "الفريق الثالث"),
        (4, "الفريق الرابع"),
    ]

    name = models.CharField(
        "اسم المدرسة",
        max_length=255
    )

    code = models.CharField(
        "رمز المدرسة",
        max_length=30,
        unique=True
    )

    team = models.IntegerField(
        "الفريق",
        choices=TEAM_CHOICES
    )

    directorate = models.CharField(
        "المديرية التعليمية",
        max_length=150,
        blank=True
    )

    wilayat = models.CharField("الولاية", max_length=60, blank=True)
    school_type = models.CharField("نوع المدرسة", max_length=20, blank=True)
    email = models.EmailField("البريد الإلكتروني للمدرسة", blank=True)

    class Meta:
        verbose_name = "مدرسة"
        verbose_name_plural = "المدارس"
        ordering = ["name"]

    def __str__(self):
        return self.name


class SchoolVisit(models.Model):
    """خطة الزيارات: موعد فحص المدرسة ومكانه."""

    school = models.OneToOneField(
        School, verbose_name="المدرسة", on_delete=models.CASCADE, related_name="visit_plan"
    )
    team = models.IntegerField("الفريق", choices=School.TEAM_CHOICES)
    visit_date = models.DateField("تاريخ الزيارة")
    location = models.CharField("مكان الفحص", max_length=200, blank=True)
    order = models.PositiveIntegerField("الترتيب", default=0)
    booked_at = models.DateTimeField("وقت الحجز من المدرسة", null=True, blank=True)
    booked_by = models.CharField("من حجز (من المدرسة)", max_length=200, blank=True)
    booked_phone = models.CharField("هاتف من حجز", max_length=30, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "زيارة مخططة"
        verbose_name_plural = "خطة الزيارات"
        ordering = ["team", "visit_date", "order"]

    def __str__(self):
        return f"{self.school} – {self.visit_date}"


class TeacherRoster(models.Model):
    """قائمة المعلمين الخاضعين للفحص في كل مدرسة (من قاعدة البيانات أو كشف المدرسة)."""

    SOURCE_CHOICES = [
        ("db", "قاعدة البيانات"),
        ("school", "كشف المدرسة"),
        ("manual", "إضافة يدوية"),
        ("form", "مضاف من استمارة"),
    ]

    school = models.ForeignKey(
        School, verbose_name="المدرسة", on_delete=models.CASCADE, related_name="roster"
    )
    team = models.IntegerField("الفريق", choices=School.TEAM_CHOICES, db_index=True)
    file_number = models.CharField("الرقم الوظيفي", max_length=30, db_index=True)
    name = models.CharField("اسم المعلم", max_length=200)
    subject = models.CharField("المادة (كما في الكشف)", max_length=100)
    family = models.CharField("مادة الاستمارة", max_length=40, blank=True, db_index=True)
    sections = models.PositiveSmallIntegerField("عدد الشعب", default=0)
    section_names = models.CharField("أسماء الشعب", max_length=200, blank=True)
    appointment_year = models.CharField("عام التعيين", max_length=10, blank=True)
    specialization = models.CharField("التخصص", max_length=100, blank=True)
    id_kind = models.CharField("نوع الرقم", max_length=10, blank=True,
                               choices=[("file", "الرقم الوظيفي"), ("civil", "الرقم المدني")])
    school_note = models.CharField("ملاحظة المدرسة", max_length=300, blank=True)
    source = models.CharField("المصدر", max_length=10, choices=SOURCE_CHOICES, default="db")
    excluded = models.BooleanField("غير خاضع للفحص", default=False)
    exclude_reason = models.CharField("سبب الاستبعاد", max_length=200, blank=True)
    # موافقة رئيس الفريق/المقرر على المعلم (الافتراضي: موافق عليه). غير الموافق عليه لا تُعتمد استماراته
    not_approved = models.BooleanField("المعلم غير موافق عليه", default=False)
    # المعلم المضاف من استمارة فحص ينتظر تحقق المقرر أو رئيس الفريق
    pending_review = models.BooleanField("بانتظار التحقق", default=False, db_index=True)
    added_by = models.ForeignKey(
        "auth.User", verbose_name="أضافه", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    added_from = models.ForeignKey(
        "forms_library.PhysicsAudit", verbose_name="الاستمارة", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    created_at = models.DateTimeField("تاريخ الإضافة", auto_now_add=True, null=True)
    # نتيجة مقارنة كشف المدرسة بقاعدة البيانات
    DIFF_CHOICES = [
        ("", "—"),
        ("new", "في كشف المدرسة فقط"),
        ("missing", "في القاعدة فقط"),
        ("changed", "بيانات مختلفة"),
    ]
    diff_kind = models.CharField("نتيجة المقارنة", max_length=10, choices=DIFF_CHOICES, blank=True, db_index=True)
    school_values = models.TextField("بيانات كشف المدرسة (JSON)", blank=True)
    # المدارس الحكومية: معلم في قاعدة البيانات وليس في كشف المدرسة (بالرقم الوظيفي)
    # لا يظهر في بطاقة الكشوف ولا يُحسب، لكنه متاح في قائمة اختيار المعلم في الاستمارة
    reserve = models.BooleanField("في القاعدة فقط (احتياطي للاستمارات)", default=False, db_index=True)
    # أُضيف من كشف القاعدة إلى كشف المدرسة لأن فاحصًا اختاره في استمارة (معتمد، ويمكن رفضه)
    from_db_form = models.BooleanField("أُضيف من كشف القاعدة عبر استمارة", default=False)
    # بيانات قاعدة البيانات التي تختلف عن كشف المدرسة (يُعرض كشف المدرسة، وهذه للاطلاع)
    db_values = models.TextField("بيانات القاعدة المختلفة (JSON)", blank=True)
    # ورد في كشف المدرسة (يُحدَّث عند استيراد كشوف المدارس)
    in_school_list = models.BooleanField("في كشف المدرسة", default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "معلم خاضع للفحص"
        verbose_name_plural = "قوائم المعلمين"
        ordering = ["school", "subject", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "file_number", "subject"], name="uniq_roster_school_teacher_subject"
            )
        ]

    def __str__(self):
        return f"{self.name} – {self.subject} – {self.school}"


class SchoolYearInfo(models.Model):
    """بيانات المدرسة لكل عام دراسي يدخلها المقرر (مثل عدد الطلبة) لملخص نتائج الفحص."""

    school = models.ForeignKey(School, verbose_name="المدرسة", on_delete=models.CASCADE, related_name="year_info")
    academic_year = models.CharField("العام الدراسي", max_length=20)
    students_count = models.PositiveIntegerField("عدد الطلبة", null=True, blank=True)
    # تعديل المقرر لعدد «كشوف الدرجات» لكل مادة: {"first": {"physics": 3}, "second": {...}}
    sheets_override = models.JSONField("كشوف الدرجات (معدّلة)", default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "بيانات مدرسة لعام دراسي"
        verbose_name_plural = "بيانات المدارس السنوية"
        constraints = [
            models.UniqueConstraint(fields=["school", "academic_year"], name="uniq_school_year_info")
        ]

    def __str__(self):
        return f"{self.school} – {self.academic_year}"


class MaterialsReceipt(models.Model):
    """كشف استلام المواد: علامات المقرر (✔/✖) لكل مادة في المدرسة، وملاحظته."""

    school = models.ForeignKey(School, verbose_name="المدرسة", on_delete=models.CASCADE, related_name="materials_receipts")
    academic_year = models.CharField("العام الدراسي", max_length=20)
    semester = models.CharField("الفصل الدراسي", max_length=10, default="first")
    # {"r1": {"physics": "y", "biology": "n"}, "r2": {...}}
    marks = models.JSONField("العلامات", default=dict, blank=True)
    note = models.TextField("الملاحظة", blank=True)
    # ممثل المدرسة: اسمه (من قائمة الممثلين أو يدويًا) وتوقيعه (إلكتروني أو ورقي)
    rep_name = models.CharField("اسم ممثل المدرسة", max_length=200, blank=True)
    rep_sig_mode = models.CharField("نوع التوقيع", max_length=12, blank=True)  # electronic / paper
    rep_signature = models.BinaryField("توقيع الممثل", null=True, blank=True)
    rep_signed_at = models.DateTimeField("تاريخ توقيع الممثل", null=True, blank=True)
    updated_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "كشف استلام مواد"
        verbose_name_plural = "كشوف استلام المواد"
        constraints = [
            models.UniqueConstraint(fields=["school", "academic_year", "semester"], name="uniq_materials_receipt")
        ]

    def __str__(self):
        return f"{self.school} – {self.academic_year} – {self.semester}"


class SchoolRepresentative(models.Model):
    """ممثلو المدرسة (الأول والثاني) لكشف استلام المواد."""

    school = models.ForeignKey(School, verbose_name="المدرسة", on_delete=models.CASCADE, related_name="representatives")
    order = models.PositiveSmallIntegerField("الترتيب", default=1)
    name = models.CharField("الاسم", max_length=200)
    job_title = models.CharField("المسمى الوظيفي", max_length=150, blank=True)
    phone = models.CharField("الهاتف", max_length=30, blank=True)
    email = models.EmailField("البريد الإلكتروني", blank=True)

    class Meta:
        verbose_name = "ممثل مدرسة"
        verbose_name_plural = "ممثلو المدارس"
        ordering = ["school", "order", "id"]

    def __str__(self):
        return f"{self.name} – {self.school}"


class Student(models.Model):
    """طلبة الصف الثاني عشر (من كشف الطلبة) للتعبئة التلقائية في الاستمارات."""

    school = models.ForeignKey(
        School, verbose_name="المدرسة", on_delete=models.SET_NULL, null=True, blank=True, related_name="students"
    )
    school_code = models.CharField("رمز المدرسة", max_length=30, db_index=True)
    school_name = models.CharField("اسم المدرسة في الكشف", max_length=255, blank=True)
    student_id = models.CharField("رقم الطالب", max_length=20, unique=True)
    serial_no = models.CharField("الرقم التسلسلي", max_length=30, blank=True, db_index=True)
    name = models.CharField("اسم الطالب", max_length=255, db_index=True)
    gender = models.CharField("النوع", max_length=10, blank=True)
    grade = models.CharField("الصف", max_length=50, blank=True)
    section = models.CharField("الشعبة", max_length=50, blank=True)
    track = models.CharField("النظام/المسار", max_length=100, blank=True)
    is_private = models.BooleanField("مدرسة خاصة", default=False)
    academic_year = models.CharField("العام", max_length=10, blank=True)
    sheet = models.CharField("ورقة الكشف", max_length=40, blank=True)
    data = models.JSONField("بيانات الكشف كاملة", default=dict, blank=True)
    SOURCE_CHOICES = [("file", "كشف الطلبة"), ("form", "أُضيف من استمارة الفحص")]
    source = models.CharField("المصدر", max_length=10, choices=SOURCE_CHOICES, default="file", db_index=True)
    added_by = models.CharField("أضافه", max_length=200, blank=True)
    added_at = models.DateTimeField("تاريخ الإضافة", null=True, blank=True)
    audit = models.ForeignKey(
        "forms_library.PhysicsAudit", verbose_name="الاستمارة", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="added_students",
    )
    entered_number = models.CharField("الرقم المدخل في الاستمارة", max_length=30, blank=True)

    class Meta:
        verbose_name = "طالب"
        verbose_name_plural = "الطلبة"
        ordering = ["school_name", "name"]

    def __str__(self):
        return f"{self.name} ({self.student_id})"


class SchoolStamp(models.Model):
    """ختم المدرسة لزيارة واحدة: يُصوَّر من الورقة ويظهر في استمارات المدرسة لذلك اليوم."""

    school = models.ForeignKey(School, verbose_name="المدرسة", on_delete=models.CASCADE, related_name="stamps")
    visit_date = models.DateField("تاريخ الزيارة")
    image = models.BinaryField("صورة الختم (PNG شفاف)")
    width = models.PositiveIntegerField("العرض", default=0)
    height = models.PositiveIntegerField("الارتفاع", default=0)
    source = models.CharField("طريقة الالتقاط", max_length=20, blank=True)  # phone / camera / upload
    captured_by = models.ForeignKey(
        "auth.User", verbose_name="صوّره", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    captured_at = models.DateTimeField("وقت التصوير", auto_now=True)

    class Meta:
        verbose_name = "ختم مدرسة"
        verbose_name_plural = "أختام المدارس"
        constraints = [
            models.UniqueConstraint(fields=["school", "visit_date"], name="uniq_school_stamp_day")
        ]

    def __str__(self):
        return f"ختم {self.school} – {self.visit_date}"


class BookingWindow(models.Model):
    """فترة حجز مواعيد الفحص من بوابة المدارس (سجل واحد يحدده مدير النظام)."""

    is_open = models.BooleanField("الحجز مفتوح", default=False)
    start_date = models.DateField("بداية فترة الفحص", null=True, blank=True)
    end_date = models.DateField("نهاية فترة الفحص", null=True, blank=True)
    weekdays = models.JSONField("أيام العمل", default=list, blank=True)  # أرقام Python: الأحد=6 … الخميس=3
    closed_dates = models.TextField("أيام مستثناة (تاريخ في كل سطر)", blank=True)
    max_schools = models.PositiveSmallIntegerField("أقصى عدد مدارس في اليوم لكل فريق", default=2)
    max_teachers = models.PositiveSmallIntegerField("أقصى عدد معلمين في اليوم لكل فريق", default=40)
    note = models.CharField("ملاحظة تظهر للمدارس", max_length=300, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "فترة حجز مواعيد الفحص"
        verbose_name_plural = "فترة حجز مواعيد الفحص"

    @classmethod
    def current(cls):
        obj = cls.objects.order_by("id").first()
        if obj is None:
            obj = cls.objects.create(weekdays=[6, 0, 1, 2, 3])
        return obj

    def closed_set(self):
        import datetime as _dt
        out = set()
        for line in (self.closed_dates or "").replace(",", "\n").splitlines():
            line = line.strip()
            try:
                out.add(_dt.date.fromisoformat(line))
            except ValueError:
                pass
        return out


class SchoolDataSubmission(models.Model):
    """سجل ما أرسلته المدرسة من بوابة المدارس (ممثلون ومعلمو الثاني عشر)."""

    school = models.ForeignKey(School, verbose_name="المدرسة", on_delete=models.CASCADE, related_name="portal_submissions")
    submitted_at = models.DateTimeField("وقت الإرسال", auto_now_add=True)
    by_name = models.CharField("اسم المُدخِل", max_length=200)
    by_phone = models.CharField("هاتف المُدخِل", max_length=30, blank=True)
    teachers = models.PositiveIntegerField("عدد المعلمين", default=0)
    reps = models.PositiveSmallIntegerField("عدد الممثلين", default=0)
    summary = models.CharField("ملخص المقارنة", max_length=300, blank=True)
    note = models.TextField("ملاحظات المدرسة", blank=True)

    class Meta:
        verbose_name = "إرسال من بوابة المدارس"
        verbose_name_plural = "إرسالات بوابة المدارس"
        ordering = ["-submitted_at"]

    def __str__(self):
        return f"{self.school} – {self.submitted_at:%Y-%m-%d %H:%M}"


class BookingChange(models.Model):
    """سجل كل حجز أو تغيير لموعد الفحص من بوابة المدارس، مع حالة تنبيه المدرسة."""

    school = models.ForeignKey(School, verbose_name="المدرسة", on_delete=models.CASCADE, related_name="booking_changes")
    at = models.DateTimeField("الوقت", auto_now_add=True)
    old_date = models.DateField("الموعد السابق", null=True, blank=True)
    new_date = models.DateField("الموعد الجديد")
    by_name = models.CharField("اسم من حجز", max_length=200, blank=True)
    by_phone = models.CharField("هاتف من حجز", max_length=30, blank=True)
    ip = models.CharField("عنوان الجهاز", max_length=64, blank=True)
    emailed_to = models.TextField("أُرسل التنبيه إلى", blank=True)
    email_status = models.CharField("حالة البريد", max_length=20, default="pending")  # pending/sent/failed/off

    class Meta:
        verbose_name = "تغيير موعد فحص"
        verbose_name_plural = "تغييرات مواعيد الفحص"
        ordering = ["-at"]

    def __str__(self):
        return f"{self.school} – {self.new_date}"


class CertificatePublication(models.Model):
    """نشر شهادات الشكر والتقدير لفريق في عام وفصل: بعد النشر تظهر المدارس المتميزة في بوابة المدارس وتطبع شهادتها."""

    team = models.PositiveSmallIntegerField("الفريق")
    year = models.CharField("العام الدراسي", max_length=20)  # 2026/2027
    semester = models.CharField("الفصل الدراسي", max_length=10)  # first / second
    published_at = models.DateTimeField("تاريخ النشر", auto_now_add=True)
    published_by = models.CharField("نشرها", max_length=150, blank=True)

    class Meta:
        verbose_name = "نشر شهادات الشكر والتقدير"
        verbose_name_plural = "نشر شهادات الشكر والتقدير"
        constraints = [models.UniqueConstraint(fields=["team", "year", "semester"], name="uniq_cert_publication")]

    def __str__(self):
        return f"الفريق {self.team} – {self.year} – {self.semester}"
