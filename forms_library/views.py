
from datetime import date
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import render, get_object_or_404
from django.views.decorators.http import require_GET
from .models import GradeAdjustmentTool
from schools.models import School
from members.models import MemberAccess, TeamMember
from members.access import can_access_team, can_follow_team
from dashboard.signatures import is_team_leader


def _team_forms_filter(request, team_id):
    """
    الفاحص يرى استماراته فقط، والمقرر ورئيس الفريق
    (والمشرف العام) يطّلعون على استمارات جميع فاحصي الفريق.
    """
    if can_follow_team(request.user, team_id):
        return {}
    return {"examiner": request.user}
from .models import BlankForm, PhysicsAudit, PhysicsGradeAdjustment
from .models import GradeAdjustmentReason
from .models import TechnicalObservation
from .bilingual import (
    ADJUSTMENT_REASONS_EN,
    SUBJECT_CHOICES_EN,
    SUBJECT_NAMES_EN,
    format_academic_year_en,
    is_bilingual_subject,
    translate_message,
    translate_notes,
    translate_observation,
)
from .subject_forms import (
    HUMANITIES_SUBJECTS,
    build_technical_tools,
    get_grade_tool_options,
    save_notes_from_post,
)


# الصفحة الرئيسية للاستمارات
@login_required(login_url="/login/")
def forms_library_home(request):

    general_forms = BlankForm.objects.filter(
        category="general"
    )

    applied_forms = BlankForm.objects.filter(
        category="applied"
    ).order_by("name")

    humanities_forms = BlankForm.objects.filter(
        category="humanities"
    ).order_by("name")

    context = {
        "general_forms": general_forms,
        "applied_forms": applied_forms,
        "humanities_forms": humanities_forms,
        "general_count": general_forms.count(),
        "applied_count": applied_forms.count(),
        "humanities_count": humanities_forms.count(),   

    }

    return render(
        request,
        "forms_library/home.html",
        context
    )


# تحميل الاستمارات الأصلية
@login_required(login_url="/login/")
@require_GET
def download_blank_form(request, form_id, file_type):

    if file_type not in ("word", "pdf"):
        raise Http404("نوع الملف غير متاح")

    blank_form = get_object_or_404(
        BlankForm,
        id=form_id
    )

    # إنشاء نسخة PDF من ملف Word عند أول طلب (بنفس شكل الاستمارة)
    if (
        file_type == "pdf"
        and not blank_form.pdf_file
        and blank_form.word_file
    ):
        _create_blank_form_pdf(blank_form)

    if file_type == "word":
        selected_file = blank_form.word_file
    else:
        selected_file = blank_form.pdf_file

    if not selected_file:
        raise Http404("الملف غير متوفر")

    extension = selected_file.name.rsplit(".", 1)[-1]

    # inline=1: عرض الملف داخل الصفحة (يُستخدم لزر الطباعة المباشرة)
    inline = request.GET.get("inline") == "1"

    try:
        return FileResponse(
            selected_file.open("rb"),
            as_attachment=not inline,
            filename=f"{blank_form.name}.{extension}"
        )
    except (FileNotFoundError, OSError):
        raise Http404("تعذر العثور على الملف")


def _create_blank_form_pdf(blank_form):
    """تحويل ملف Word الأصلي إلى PDF وحفظه مع الاستمارة."""
    import os
    import shutil
    import tempfile
    from django.core.files import File

    with tempfile.TemporaryDirectory() as temp_dir:
        word_path = os.path.join(temp_dir, "form.docx")
        pdf_path = os.path.join(temp_dir, "form.pdf")

        with blank_form.word_file.open("rb") as source, \
                open(word_path, "wb") as target:
            shutil.copyfileobj(source, target)

        convert_word_to_pdf(word_path, pdf_path)

        stem = os.path.splitext(
            os.path.basename(blank_form.word_file.name)
        )[0]

        with open(pdf_path, "rb") as handle:
            blank_form.pdf_file.save(
                f"{stem}.pdf", File(handle), save=True
            )


def _owner_filter(request):
    """مدير النظام يصل لكل الاستمارات، وغيره لاستماراته فقط."""
    if request.user.is_superuser:
        return {}
    return {"examiner": request.user}


# استمارة الفحص والتدقيق لمادة الفيزياء
@login_required(login_url="/login/")
def physics_form(request, team_id):

    if team_id not in [1, 2, 3, 4]:
        raise Http404("الفريق غير موجود")

    # التحقق من صلاحيات العضو
    if not request.user.is_superuser:

        access = MemberAccess.objects.filter(
            user=request.user
        ).select_related("member").first()

        if access is None:
            raise PermissionDenied(
                "لا توجد صلاحية مرتبطة بحسابك"
            )

        if access.must_change_password:
            raise PermissionDenied(
                "يجب تغيير كلمة المرور أولًا"
            )

        if not access.credentials_delivered:
            raise PermissionDenied(
                "يجب تأكيد استلام بيانات الدخول أولًا"
            )

        if not can_access_team(access, team_id):
            raise PermissionDenied(
                "لا يمكنك فتح استمارات فريق آخر"
            )

    # مدارس الفريق الحالي فقط
    schools = School.objects.filter(
        team=team_id
    ).order_by("name")

    # استدعاء اسم رئيس الفريق تلقائيًا
    team_leader = TeamMember.objects.filter(
        team=team_id,
        role="leader"
    ).order_by("list_order", "id").first()

    team_leader_name = (
        team_leader.name if team_leader else ""
    )

    # استدعاء اسم الفاحص من قائمة أعضاء الفريق
    examiner_access = MemberAccess.objects.filter(
        user=request.user
    ).select_related("member").first()

    examiner_name = (
        examiner_access.member.name
        if examiner_access
        else request.user.get_full_name()
        or request.user.username
    )


    # تحديد المادة الدراسية
    subject_choices = dict(PhysicsAudit.SUBJECT_CHOICES)

    # المادة التي اختارها الفاحص في حقل «المادة الدراسية» هي المعتمدة عند الحفظ
    # (لا مادة الرابط ولا تخصص الفاحص)
    if request.method == "POST":
        subject = (
            request.POST.get("subject_selector")
            if request.POST.get("subject_selector") in dict(PhysicsAudit.SUBJECT_CHOICES)
            else request.POST.get("subject")
        )
    else:
        subject = request.GET.get("subject", "physics")

    if subject not in subject_choices:
        raise Http404("المادة الدراسية غير موجودة")

    subject_name = subject_choices[subject]


    # تحديد لغة الاستمارة حسب المادة
    is_bilingual = is_bilingual_subject(subject)

    message = ""
    error = ""


    # حفظ بيانات الاستمارة وحالات تعديل الدرجات
    
    # حفظ الاستمارة وجميع حالات تعديل الدرجات دفعة واحدة
    if request.method == "POST":

        from decimal import Decimal, InvalidOperation
        from django.db import transaction
                # قراءة الفصل الدراسي والتحقق من الاختيار
        semester = request.POST.get(
            "semester", "first"
        ).strip()

        if semester not in ("first", "second"):
            semester = "first"

        school_id = request.POST.get("school", "").strip()
        school = (
            schools.filter(pk=int(school_id)).first()
            if school_id.isdigit()
            else None
        )

        if school is None:
            error = "يرجى اختيار مدرسة صحيحة تابعة للفريق."

        else:
            visit_date_text = request.POST.get(
                "visit_date", ""
            ).strip()

            parsed_visit_date = None

            if visit_date_text:
                try:
                    parsed_visit_date = date.fromisoformat(
                        visit_date_text
                    )
                except ValueError:
                    error = "تاريخ الزيارة غير صحيح."

            # قراءة جميع صفوف تعديل الدرجات
            field_names = [
                "seat_number",
                "student_name",
                "grade_before",
                "grade_after",
                "adjustment_reason",
                "custom_adjustment_reason",
                "assessment_tool",
            ]

            columns = {
                name: request.POST.getlist(name)
                for name in field_names
            }

            adjustments = []

            allowed_reasons = {
                str(number)
                for number in GradeAdjustmentReason.objects.filter(
                    is_active=True
                ).values_list("number", flat=True)
            }

            allowed_tools = set(
                GradeAdjustmentTool.objects.filter(
                    is_active=True
                ).values_list("name_ar", flat=True)
            )

            lengths = [len(values) for values in columns.values()]

            if not error and len(set(lengths)) > 1:
                error = "بيانات صفوف تعديل الدرجات غير مكتملة."

            if not error and lengths[0] > 7:
                error = (
                    "الحد الأقصى المسموح به هو "
                    "٧ حالات تعديل درجات لكل استمارة."
                )   
            if not error:
                row_count = lengths[0]

            if not error and lengths[0] > 7:
                error = (
                    "الحد الأقصى المسموح به هو "
                    "٧ حالات تعديل درجات لكل استمارة."
                )

            if not error:
                row_count = lengths[0]

                for index in range(row_count):
                    row = {
                        name: columns[name][index].strip()
                        for name in field_names
                    }
                    print("DEBUG GRADE ROW:", index + 1, repr(row))

                    # تجاهل الصف الفارغ تمامًا
                    if not any(row.values()):
                        continue

                    if not all([
                        row["seat_number"],
                        row["student_name"],
                        row["grade_before"],
                        row["grade_after"],
                        row["adjustment_reason"],
                        row["assessment_tool"],
                    ]):
                        error = (
                            f"يرجى استكمال بيانات حالة التعديل "
                            f"في الصف {index + 1}."
                        )
                        break

                    try:
                        before = Decimal(row["grade_before"])
                        after = Decimal(row["grade_after"])

                        for grade in (before, after):
                            if (
                                not grade.is_finite()
                                or grade < 0
                                or grade >= 10000
                                or grade.as_tuple().exponent < -2
                            ):
                                raise ValueError

                    except (InvalidOperation, ValueError):
                        error = (
                            f"الدرجات في الصف {index + 1} "
                            f"غير صحيحة."
                        )
                        break

                    reason = row["adjustment_reason"]
                    custom_reason = row["custom_adjustment_reason"]

                    if reason == "other":
                        if not custom_reason:
                            error = (
                                f"يرجى كتابة سبب التعديل "
                                f"في الصف {index + 1}."
                            )
                            break

                        if len(custom_reason) > 1000:
                            error = "سبب التعديل اليدوي طويل جدًا."
                            break
                    else:
                        custom_reason = ""

                    adjustments.append({
                        "seat_number": row["seat_number"],
                        "student_name": row["student_name"],
                        "grade_before": before,
                        "grade_after": after,
                        "adjustment_reason": reason,
                        "custom_adjustment_reason": custom_reason,
                        "assessment_tool": row["assessment_tool"],
                    })

            
            if not error:
                draft_id = request.POST.get(
                    "draft_id", ""
                ).strip()

                if draft_id:
                    if not draft_id.isdigit():
                        raise PermissionDenied(
                            "رقم الاستمارة غير صحيح"
                        )

                    audit = get_object_or_404(
                        PhysicsAudit,
                        pk=int(draft_id),
                        **_owner_filter(request),
                        team=team_id,
                        school=school,
                        is_completed=False,
                    )
                    # تُصنَّف الاستمارة بالمادة المختارة في حقل «المادة الدراسية»
                    if audit.subject != subject:
                        audit.subject = subject
                else:
                    audit = PhysicsAudit(
                        school=school,
                        examiner=request.user,
                        team=team_id,
                        subject=subject,
                        is_completed=False,
                    )

                audit.teacher_name = request.POST.get(
                    "teacher_name", ""
                ).strip()

                previous_file_number = (
                    "" if audit.pk is None else (audit.teacher_file_number or "")
                )
                audit.teacher_file_number = request.POST.get(
                    "teacher_file_number", ""
                ).strip()

                audit.appointment_year = request.POST.get(
                    "appointment_year", ""
                ).strip()

                audit.teacher_specialization = request.POST.get(
                    "teacher_specialization", ""
                ).strip()

                audit.governorate = request.POST.get(
                    "governorate", ""
                ).strip()

                audit.visit_date = parsed_visit_date
                audit.semester = semester

                # حفظ العام الدراسي
                audit.academic_year = (
                    __import__("dashboard.years", fromlist=["x"]).ar_year(
                        request.POST.get("academic_year", "").strip() or "2026\\2027م"
                    ) if not is_bilingual_subject(audit.subject) else (
                        request.POST.get("academic_year", "").strip() or "2026/2027"
                    )
                )


                # الملاحظات الفنية لجميع أدوات تقويم المادة
                save_notes_from_post(audit, request.POST)

                audit.professional_program_1 = request.POST.get(
                    "professional_program_1", ""
                ).strip()

                audit.professional_program_2 = request.POST.get(
                    "professional_program_2", ""
                ).strip()

                required_fields = {
    "teacher_name": "اسم المعلم",
    "teacher_file_number": "رقم الملف",
    "appointment_year": "عام التعيين",
    "teacher_specialization": "تخصص المعلم",
    "governorate": "المحافظة",
    "visit_date": "تاريخ الزيارة",
}

            
            
            if not error:
                for field_name, label in required_fields.items():
                    if not request.POST.get(field_name, "").strip():
                        error = (
                            "يرجى استكمال جميع البيانات الإلزامية "
                            "قبل حفظ الاستمارة."
                        )
                        break



            if not error and not school.code:
                error = "رمز المدرسة غير متوفر."

            
            if not error and not request.user.username:
                error = "اسم الفاحص غير متوفر."

            # حفظ الاستمارة وجميع بياناتها في عملية واحدة
            if not error:
                # أي تعديل على الاستمارة يلغي اعتماد رئيس الفريق
                audit.approved_at = None
                audit.approved_by = None

                # توقيع المعلم: إلكتروني (صورة) أو ورقي أو الإبقاء على الحالي
                _apply_examiner_signature(request, audit)
                _apply_teacher_signature(request, audit)

                with transaction.atomic():
                    audit.save()

                    # حذف حالات التعديل القديمة
                    # وإعادة حفظ الحالات الحالية
                    audit.grade_adjustments.all().delete()

                    PhysicsGradeAdjustment.objects.bulk_create([
                        PhysicsGradeAdjustment(
                            audit=audit,
                            **item
                        )
                        for item in adjustments
                    ])

                selected_draft = audit

                # إشعار الفاحصين الآخرين بالبريد الداخلي إذا تكرر رقم ملف المعلم لديهم
                if (
                    audit.teacher_file_number
                    and audit.teacher_file_number != previous_file_number
                ):
                    try:
                        _notify_duplicate_teacher(request, audit)
                    except Exception:
                        pass

                # معلم «غير موافق عليه» في كشف المدرسة: لا تُعتمد استمارته
                teacher_not_approved = False
                try:
                    from schools.models import TeacherRoster

                    teacher_not_approved = bool(audit.teacher_file_number) and TeacherRoster.objects.filter(
                        school=audit.school, file_number=audit.teacher_file_number, not_approved=True).exists()
                    if teacher_not_approved and not audit.teacher_refused_at:
                        PhysicsAudit.objects.filter(pk=audit.pk).update(
                            teacher_refused_at=timezone.now(), teacher_refused_by=request.user)
                        audit.teacher_refused_at = timezone.now()
                except Exception:
                    pass

                # معلم غير موجود في كشف المدرسة: يُضاف إلى الكشف تلقائيًا
                try:
                    _add_teacher_to_roster(request, audit)
                except Exception:
                    pass

                # طالب غير موجود في كشف الطلبة: يُضاف إلى قائمة الطلبة (بالأحمر) تلقائيًا
                try:
                    from schools.students import sync_form_students

                    sync_form_students(audit, examiner_name or request.user.get_username())
                except Exception:
                    pass

                message = (
                    "تم حفظ الاستمارة وجميع حالات تعديل "
                    "الدرجات والملاحظات الفنية بنجاح."
                )

                # إعادة إرسال الاستمارة المُرجعة لرئيس الفريق بعد تعديلها
                # (أي حفظ من صاحب الاستمارة يُعد إعادة إرسال، فتخرج من «الاستمارات المرجعة»)
                if audit.returned_at and (
                    request.POST.get("action") == "resubmit"
                    or audit.examiner_id == request.user.id
                ):
                    from dashboard.reviews import resubmit

                    resubmit(audit, request.user, request)
                    audit.returned_at = None
                    message = (
                        "تم حفظ التعديلات وإعادة إرسال الاستمارة "
                        "لرئيس الفريق للاعتماد."
                    )
                if teacher_not_approved:
                    message += " تنبيه: المعلم غير موافق عليه في كشف المدرسة، فلا تُعتمد الاستمارة، وسُجّلت عليها عبارة «المعلم غير موافق عليه»."



    # عرض مسودات الفاحص للمادة المحددة داخل فريقه
    saved_drafts = PhysicsAudit.objects.filter(
        **_owner_filter(request),
        team=team_id,
        school__team=team_id,
        subject=subject,
        is_completed=False
    ).select_related(
        "school"
    ).order_by("-updated_at")

    if request.method != "POST" or error:
        selected_draft = None


    # استرجاع المسودة عند فتح الصفحة فقط
    readonly_view = False
    if request.method == "GET":

        selected_draft = None
        draft_id = request.GET.get("draft")

        if draft_id and draft_id.isdigit():
            selected_draft = PhysicsAudit.objects.filter(
                id=int(draft_id),
                **_owner_filter(request),
                team=team_id,
                is_completed=False,
                school__team=team_id
            ).first()
            # رئيس الفريق والمقرر (والمشرف العام): عرض النسخة الإلكترونية لاستمارة فاحص آخر للاطلاع فقط
            if selected_draft is None and can_follow_team(request.user, team_id):
                selected_draft = PhysicsAudit.objects.filter(
                    id=int(draft_id), team=team_id, is_completed=False, school__team=team_id,
                ).select_related("examiner").first()
                readonly_view = selected_draft is not None
                if readonly_view:
                    owner = MemberAccess.objects.filter(user_id=selected_draft.examiner_id).select_related("member").first()
                    examiner_name = owner.member.name if owner else selected_draft.examiner.get_username()

    grade_adjustments = (
        selected_draft.grade_adjustments.all()
        if selected_draft is not None
        else []
    )   

    
    # خانات الملاحظات الفنية حسب أدوات تقويم المادة
    technical_tools = build_technical_tools(
        subject, selected_draft
    )

    latest_saved_draft = (
    PhysicsAudit.objects.filter(
        examiner=request.user,
        team=team_id,
        is_completed=False,
    )
    .order_by("-id")
    .first()
)
    # بعد الحفظ الناجح: إعادة توجيه إلى الاستمارة نفسها في وضع التعديل،
    # حتى لا يؤدي تحديث الصفحة إلى حفظها كاستمارة جديدة
    if request.method == "POST" and not error and selected_draft is not None:
        from urllib.parse import urlencode as _urlencode
        from django.shortcuts import redirect as _redirect

        if request.POST.get("action") == "preview_form":
            # المعاينة: البقاء على الاستمارة نفسها لعرضها
            request.session["physics_form_flash"] = message
            params = {"subject": subject, "draft": selected_draft.pk, "preview": "1"}
        else:
            # الحفظ: الانتقال مباشرة إلى استمارة جديدة فارغة
            request.session["physics_form_flash"] = message
            # بطاقة توضيح: ما الذي حُفظ، وأن هذه استمارة جديدة بُقيت فيها بيانات المدرسة والزيارة
            request.session["physics_form_saved"] = {
                "id": selected_draft.pk,
                "teacher": selected_draft.teacher_name or "",
                "school": selected_draft.school.name if selected_draft.school_id else "",
                "subject": selected_draft.get_subject_display(),
            }
            params = {"subject": subject}
        return _redirect(request.path + "?" + _urlencode(params))
    just_saved = None
    if request.method == "GET":
        message = request.session.pop("physics_form_flash", "") or message
        just_saved = request.session.pop("physics_form_saved", None)
        if just_saved and request.GET.get("draft"):
            just_saved = None

    context = {
        "just_saved": just_saved,
        "readonly_view": readonly_view,
        "open_preview": (selected_draft is not None and request.method == "GET" and request.GET.get("preview") == "1"),
        
        "schools": schools,
        "team_id": team_id,
        "subject": subject,
        "subject_name": subject_name,
        "message": message,
        "error": error,
        "saved_drafts": saved_drafts,
        "selected_draft": selected_draft,
        "can_mark_refused": bool(selected_draft and __import__("dashboard.signatures", fromlist=["x"]).can_mark_refused(request.user, selected_draft)),
        # توقيع الفاحص المحفوظ، وهل يُطلب منه التوقيع (صاحب الاستمارة فقط)
        "examiner_sig_uri": _examiner_sig_uri(request.user),
        "ask_examiner_sig": (
            not request.user.is_superuser
            and (selected_draft is None or selected_draft.examiner_id == request.user.id)
        ),
        "teacher_sig_uri": (
            "data:image/png;base64," + __import__("base64").b64encode(bytes(selected_draft.teacher_signature)).decode()
            if selected_draft is not None and selected_draft.teacher_signature else ""
        ),
        "grade_adjustments": grade_adjustments,
        "technical_tools": technical_tools,
        "team_leader_name": team_leader_name,
        "examiner_name": examiner_name,
        "latest_saved_draft": latest_saved_draft,
        
        "today": timezone.localdate(),
        # أسباب تعديل الدرجات الستة
        "adjustment_reasons": GradeAdjustmentReason.objects.filter(
            is_active=True
        ).order_by("number"),

        # أدوات التقويم في جدول تعديل الدرجات
        # (المواد الجديدة: أدواتها الخاصة، والسابقة: القائمة الموحدة)
        "grade_adjustment_tools": get_grade_tool_options(subject),
        "technical_observations": TechnicalObservation.objects.filter(
    is_active=True
   
).order_by("id"),
    }
    
    context["is_bilingual"] = is_bilingual

    # قائمة اختيار المادة: ثابتة في كل الاستمارات (المواد العربية بالعربية والثنائية بالإنجليزية)
    context["subject_options"] = list(PhysicsAudit.SUBJECT_CHOICES)

    # الاستمارة الإنجليزية لمواد التعليم ثنائي اللغة
    if is_bilingual:
        context.update(
            build_bilingual_form_context(context, selected_draft)
        )

    return render(
        request,
        "forms_library/examiners/physics.html",
        context
    )


def build_bilingual_form_context(context, selected_draft):
    """
    تجهيز نصوص الاستمارة الإنجليزية.
    القيم المحفوظة (رقم السبب، اسم الأداة بالعربية) لا تتغير،
    ويتغير النص الظاهر للمستخدم فقط.
    """

    technical_tools = build_technical_tools(
        context["subject"], selected_draft, english=True
    )
    for tool in technical_tools:
        # ترجمة الملاحظات العربية الجاهزة المحفوظة سابقًا
        tool["saved_notes"] = translate_notes(tool["saved_notes"])

    adjustment_reasons = [
        {
            "number": reason.number,
            "description": ADJUSTMENT_REASONS_EN.get(
                reason.number, reason.description
            ),
        }
        for reason in context["adjustment_reasons"]
    ]

    technical_observations = []
    seen = set()
    for note in context["technical_observations"]:
        text = translate_observation(note.text)
        if text not in seen:
            seen.add(text)
            technical_observations.append({"text": text})

    academic_year = format_academic_year_en(
        selected_draft.academic_year
        if selected_draft is not None
        else "2026/2027"
    ) or "2026/2027"

    return {
        "subject_name": SUBJECT_NAMES_EN.get(
            context["subject"], context["subject_name"]
        ),
        "subject_choices_en": SUBJECT_CHOICES_EN,
        "technical_tools": technical_tools,
        "adjustment_reasons": adjustment_reasons,
        "technical_observations": technical_observations,
        "academic_year_display": academic_year,
        "message": translate_message(context["message"]),
        "error": translate_message(context["error"]),
    }


@login_required
def export_physics_word(request, team_id, audit_id):
    from io import BytesIO
    from django.http import HttpResponse
    from django.core.exceptions import PermissionDenied
    from django.shortcuts import get_object_or_404

    from .word_export import build_physics_word_document

    if team_id not in [1, 2, 3, 4]:
        raise Http404("الفريق غير موجود")

    if not request.user.is_superuser:
        access = MemberAccess.objects.filter(
            user=request.user
        ).select_related("member").first()

        if (
            access is None
            or access.must_change_password
            or not access.credentials_delivered
            or not can_access_team(access, team_id)
        ):
            raise PermissionDenied(
                "لا تملك صلاحية تصدير هذه الاستمارة."
            )

    audit = get_object_or_404(
        PhysicsAudit,
        pk=audit_id,
        team=team_id,
        school__team=team_id,
        is_completed=False,
        **_team_forms_filter(request, team_id),
    )

    document = build_physics_word_document(audit)

    # توقيع الفاحص، وتوقيع رئيس الفريق بعد الاعتماد
    from dashboard.signatures import apply_signatures
    apply_signatures(document, audit)

    output = BytesIO()
    document.save(output)
    output.seek(0)

    response = HttpResponse(
        output.getvalue(),
        content_type=(
            "application/vnd.openxmlformats-officedocument."
            "wordprocessingml.document"
        ),
    )

    
    
    response["Content-Disposition"] = (
        f'attachment; filename="{audit.subject}_{audit.id}.docx"'
    )

    return response



    return response

def convert_word_to_pdf(word_path, pdf_path):
    """
    تحويل ملف Word إلى PDF باستخدام برنامج Microsoft Word.
    يستخدم مكتبة pywin32 إن كانت متوفرة، وإلا يستخدم
    PowerShell، فيعمل التحويل مهما كانت نسخة Python
    التي شُغّل بها الخادم.
    """
    import os
    import subprocess

    try:
        import pythoncom
        import win32com.client
    except ImportError:
        pythoncom = None

    if pythoncom is not None:
        pythoncom.CoInitialize()
        word_app = None
        word_document = None

        try:
            word_app = win32com.client.DispatchEx(
                "Word.Application"
            )
            word_app.Visible = False
            word_app.DisplayAlerts = 0

            word_document = word_app.Documents.Open(
                word_path,
                ReadOnly=True,
                AddToRecentFiles=False,
            )

            # تحويل Word إلى PDF
            word_document.ExportAsFixedFormat(
                OutputFileName=pdf_path,
                ExportFormat=17,
            )

        finally:
            if word_document is not None:
                word_document.Close(False)

            if word_app is not None:
                word_app.Quit()

            pythoncom.CoUninitialize()

        return

    # البديل: تشغيل Word عبر PowerShell
    # (المسارات تُمرر كمتغيرات بيئة لتجنب مشاكل المسافات والعربية)
    script = (
        "$ErrorActionPreference = 'Stop';"
        "$word = New-Object -ComObject Word.Application;"
        "try {"
        "  $word.Visible = $false;"
        "  $word.DisplayAlerts = 0;"
        "  $doc = $word.Documents.Open($env:AUDIT_WORD_PATH, $false, $true);"
        "  try { $doc.ExportAsFixedFormat($env:AUDIT_PDF_PATH, 17) }"
        "  finally { $doc.Close($false) }"
        "} finally { $word.Quit() }"
    )

    env = dict(os.environ)
    env["AUDIT_WORD_PATH"] = word_path
    env["AUDIT_PDF_PATH"] = pdf_path

    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy", "Bypass",
            "-Command", script,
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )

    if result.returncode != 0 or not os.path.isfile(pdf_path):
        raise RuntimeError(
            "تعذر تحويل ملف Word إلى PDF: "
            + (result.stderr or result.stdout or "").strip()
        )


def convert_many_to_pdf(pairs):
    """تحويل عدة ملفات Word إلى PDF في جلسة Word واحدة (أسرع من فتح Word لكل ملف).
    pairs: [(مسار Word، مسار PDF)]. عند عدم توفر pywin32 يُحوَّل كل ملف على حدة."""
    try:
        import pythoncom
        import win32com.client
    except ImportError:
        for word_path, pdf_path in pairs:
            convert_word_to_pdf(word_path, pdf_path)
        return

    pythoncom.CoInitialize()
    word_app = None
    try:
        word_app = win32com.client.DispatchEx("Word.Application")
        word_app.Visible = False
        word_app.DisplayAlerts = 0
        for word_path, pdf_path in pairs:
            doc = word_app.Documents.Open(word_path, ReadOnly=True, AddToRecentFiles=False)
            try:
                doc.ExportAsFixedFormat(OutputFileName=pdf_path, ExportFormat=17)
            finally:
                doc.Close(False)
    finally:
        if word_app is not None:
            word_app.Quit()
        pythoncom.CoUninitialize()


def build_audit_document(audit):
    """مستند Word للاستمارة كما يُصدَّر (بالتوقيعات)."""
    from .word_export import build_physics_word_document
    from dashboard.signatures import apply_signatures

    document = build_physics_word_document(audit)
    apply_signatures(document, audit)
    return document


def build_audit_pdf(audit):
    """ملف PDF للاستمارة كما يُصدَّر (بالتوقيعات)، يُستخدم في التنزيل والإرسال للمدرسة."""
    import os
    import tempfile

    from .word_export import build_physics_word_document
    from dashboard.signatures import apply_signatures

    document = build_physics_word_document(audit)
    # توقيع الفاحص، وتوقيع رئيس الفريق بعد الاعتماد
    apply_signatures(document, audit)
    with tempfile.TemporaryDirectory() as temp_dir:
        word_path = os.path.join(temp_dir, "physics_export.docx")
        pdf_path = os.path.join(temp_dir, "physics_export.pdf")
        document.save(word_path)
        convert_word_to_pdf(word_path, pdf_path)
        with open(pdf_path, "rb") as pdf_file:
            return pdf_file.read()


@xframe_options_sameorigin
@login_required
def export_physics_pdf(request, team_id, audit_id):
    import os
    import tempfile

    from django.http import FileResponse
    from django.core.exceptions import PermissionDenied
    from django.shortcuts import get_object_or_404

    from .word_export import build_physics_word_document

    if team_id not in [1, 2, 3, 4]:
        raise Http404("الفريق غير موجود")

    # التحقق من صلاحيات المستخدم
    if not request.user.is_superuser:
        access = MemberAccess.objects.filter(
            user=request.user
        ).select_related("member").first()

        if (
            access is None
            or access.must_change_password
            or not access.credentials_delivered
            or not can_access_team(access, team_id)
        ):
            raise PermissionDenied(
                "لا تملك صلاحية تصدير هذه الاستمارة."
            )

    # استدعاء الاستمارة المحفوظة
    audit = get_object_or_404(
        PhysicsAudit,
        pk=audit_id,
        team=team_id,
        school__team=team_id,
        is_completed=False,
        **_team_forms_filter(request, team_id),
    )

    pdf_content = build_audit_pdf(audit)

    from django.http import HttpResponse

    response = HttpResponse(
        pdf_content,
        content_type="application/pdf",
    )

    response["Content-Disposition"] = (
    ("inline" if request.GET.get("inline") or request.GET.get("print") else "attachment")
    + f'; filename="{audit.subject}_{audit.id}.pdf"'
)

    return response

@login_required
def print_physics_page(request, team_id, audit_id):
    from django.http import HttpResponse
    from django.urls import reverse
    from django.utils.html import escape
    from django.core.exceptions import PermissionDenied
    from django.shortcuts import get_object_or_404

    if team_id not in [1, 2, 3, 4]:
        raise Http404("الفريق غير موجود")

    if not request.user.is_superuser:
        access = MemberAccess.objects.filter(
            user=request.user
        ).select_related("member").first()

        if (
            access is None
            or access.must_change_password
            or not access.credentials_delivered
            or not can_access_team(access, team_id)
        ):
            raise PermissionDenied(
                "لا تملك صلاحية طباعة هذه الاستمارة."
            )

    audit = get_object_or_404(
        PhysicsAudit,
        pk=audit_id,
        team=team_id,
        school__team=team_id,
        is_completed=False,
        **_team_forms_filter(request, team_id),
    )

    pdf_url = reverse(
        "export_physics_pdf",
        args=[team_id, audit.id]
    ) + "?print=1"

    is_english = is_bilingual_subject(audit.subject)

    html = """
    <!DOCTYPE html>
    <html __HTML_LANG__>
    <head>
        <meta charset="UTF-8">
        <title>__PAGE_TITLE__</title>
        <style>
            body {
                margin: 0;
                font-family: Arial, sans-serif;
            }
            iframe {
                width: 100%;
                height: 100vh;
                border: 0;
            }
        </style>
    </head>
    <body>
        <iframe
            id="pdfFrame"
            src="__PDF_URL__#toolbar=0"
        ></iframe>

        <script>
            window.addEventListener("load", function () {
                const frame = document.getElementById("pdfFrame");

                frame.onload = function () {
                    try {
                        frame.contentWindow.focus();
                        frame.contentWindow.print();
                    } catch (error) {
                        console.warn(
                            "تعذر فتح نافذة الطباعة تلقائيًا",
                            error
                        );
                    }
                };
            });
        </script>
    </body>
    </html>
    """.replace("__PDF_URL__", escape(pdf_url)).replace(
        "__HTML_LANG__",
        'lang="en" dir="ltr"' if is_english else 'lang="ar" dir="rtl"',
    ).replace(
        "__PAGE_TITLE__",
        "Print Final Moderation Form"
        if is_english else "طباعة استمارة الفيزياء",
    )

    return HttpResponse(html)

@login_required
def saved_physics_forms(request, team_id):
    from django.core.exceptions import PermissionDenied
    from django.shortcuts import render
    from django.db.models import Q

    if team_id not in [1, 2, 3, 4]:
        raise Http404("الفريق غير موجود")

    if not request.user.is_superuser:
        access = MemberAccess.objects.filter(
            user=request.user
        ).select_related("member").first()

        if (
            access is None
            or access.must_change_password
            or not access.credentials_delivered
            or not can_access_team(access, team_id)
        ):
            raise PermissionDenied(
                "لا تملك صلاحية عرض هذه الاستمارات."
            )

    # تحديد المادة الدراسية المطلوبة
    subject_choices = dict(PhysicsAudit.SUBJECT_CHOICES)

    subject = request.GET.get("subject", "physics")

    if subject not in subject_choices:
            raise Http404("المادة الدراسية غير موجودة")

    subject_name = subject_choices[subject]
    saved_forms = PhysicsAudit.objects.filter(
        **_team_forms_filter(request, team_id),
        team=team_id,
        school__team=team_id,
        subject=subject,
        is_completed=False,
    ).select_related("school").order_by("-updated_at", "-id")
    # الفاحص لا يفتح مجلد مادة ليس له فيها استمارات (المجلد مجمد)
    if _team_forms_filter(request, team_id) and not saved_forms.exists():
        from django.shortcuts import redirect

        return redirect("saved_forms_home", team_id=team_id)

    search_query = request.GET.get("q", "").strip()

    if search_query:
        saved_forms = saved_forms.filter(
            Q(teacher_name__icontains=search_query)
            | Q(school__name__icontains=search_query)
        )
    # المحرك: الجميع / المعتمدة / غير المعتمدة
    status = request.GET.get("status", "all")
    status_counts = {
        "all": saved_forms.count(),
        "approved": saved_forms.filter(approved_at__isnull=False).count(),
        "pending": saved_forms.filter(approved_at__isnull=True, teacher_refused_at__isnull=True).count(),
    }
    if status == "approved":
        saved_forms = saved_forms.filter(approved_at__isnull=False)
    elif status == "pending":
        saved_forms = saved_forms.filter(approved_at__isnull=True, teacher_refused_at__isnull=True)
    else:
        status = "all"

    is_bilingual = is_bilingual_subject(subject)

    # اسم المجلد في مسار الصفحة حسب المادة
    folder_name = (
        "العلوم الإنسانية"
        if subject in HUMANITIES_SUBJECTS
        else "العلوم التطبيقية"
    )

    # اسم الفاحص لكل استمارة (يظهر للمقرر ورئيس الفريق)
    is_follower = can_follow_team(request.user, team_id)
    saved_forms = list(saved_forms.select_related("examiner", "school"))

    # بيانات إرسال نسخة معتمدة للمدرسة (بريد / واتساب)
    from dashboard.school_send import contacts_for, email_configured
    contacts_for(saved_forms)
    from dashboard.stamps import stamps_for
    stamps_for(saved_forms)
    from dashboard.evidence import evidence_counts
    evidence_counts(saved_forms)

    if is_follower:
        names = dict(
            MemberAccess.objects.filter(
                user_id__in={form.examiner_id for form in saved_forms}
            ).values_list("user_id", "member__name")
        )
        for form in saved_forms:
            form.examiner_display = names.get(
                form.examiner_id, form.examiner.get_username()
            )

    context = {
        "team_id": team_id,
        "folder_name": folder_name,
        "is_follower": is_follower,
        "subject": subject,
        "subject_name": subject_name,
        "saved_forms": saved_forms,
        "search_query": search_query,
        "status": status,
        "status_counts": status_counts,
        "can_approve": is_team_leader(request.user, team_id),
        "can_refuse_team": is_team_leader(request.user, team_id) or __import__("dashboard.visit_plan", fromlist=["x"]).can_edit_plan(request.user, team_id),
        "can_send_school": is_follower or request.user.is_superuser,
        "email_ready": email_configured(),
        "is_bilingual": is_bilingual,
    }

    return render(
        request,
        "forms_library/examiners/saved_physics_forms.html",
        context,
    )


@login_required
def saved_forms_home(request, team_id):
    from django.core.exceptions import PermissionDenied
    from django.db.models import Count
    from django.shortcuts import render

    if team_id not in [1, 2, 3, 4]:
        raise Http404("الفريق غير موجود")

    # التحقق من صلاحيات العضو
    if not request.user.is_superuser:
        access = MemberAccess.objects.filter(
            user=request.user
        ).select_related("member").first()

        if (
            access is None
            or access.must_change_password
            or not access.credentials_delivered
            or not can_access_team(access, team_id)
        ):
            raise PermissionDenied(
                "لا تملك صلاحية عرض الاستمارات المحفوظة."
            )

    # استمارات الفاحص المحفوظة داخل فريقه
    saved_forms = PhysicsAudit.objects.filter(
        **_team_forms_filter(request, team_id),
        team=team_id,
        school__team=team_id,
        is_completed=False,
    )

    # حساب عدد الاستمارات لكل مادة
    physics_count = saved_forms.filter(
        subject="physics"
    ).count()

    chemistry_count = saved_forms.filter(
        subject="chemistry"
    ).count()

    biology_count = saved_forms.filter(
        subject="biology"
    ).count()

    environmental_science_count = saved_forms.filter(
        subject="environmental_science"
    ).count()


    # عدد استمارات التعليم ثنائي اللغة

    physics_bilingual_count = saved_forms.filter(
        subject="physics_bilingual"
    ).count()

    chemistry_bilingual_count = saved_forms.filter(
        subject="chemistry_bilingual"
    ).count()

    biology_bilingual_count = saved_forms.filter(
        subject="biology_bilingual"
    ).count()


    # جميع مواد مجلد العلوم التطبيقية مع عدد الاستمارات
    subject_counts = {
        row["subject"]: row["total"]
        for row in saved_forms.order_by().values("subject").annotate(
            total=Count("id")
        )
    }

    # الفاحص يرى استماراته فقط: مجلدات المواد التي ليس له فيها استمارات تظهر مجمدة
    only_own = bool(_team_forms_filter(request, team_id))
    all_subjects = [
        {
            "key": key,
            "name": label,
            "count": subject_counts.get(key, 0),
            "locked": only_own and not subject_counts.get(key, 0),
        }
        for key, label in PhysicsAudit.SUBJECT_CHOICES
    ]

    applied_subjects = [
        item for item in all_subjects
        if item["key"] not in HUMANITIES_SUBJECTS
    ]

    humanities_subjects = [
        item for item in all_subjects
        if item["key"] in HUMANITIES_SUBJECTS
    ]

    return render(
        request,
        "forms_library/examiners/saved_forms_home.html",
        {
            "team_id": team_id,
            "applied_subjects": applied_subjects,
            "humanities_subjects": humanities_subjects,
            "only_own": only_own,
            "physics_count": physics_count,
            "chemistry_count": chemistry_count,
            "biology_count": biology_count,
            "environmental_science_count": environmental_science_count,

            "physics_bilingual_count": physics_bilingual_count,
            "chemistry_bilingual_count": chemistry_bilingual_count,
            "biology_bilingual_count": biology_bilingual_count,

        }
    )
 

@login_required
@require_POST
def delete_saved_physics_form(request, team_id, audit_id):
    from django.core.exceptions import PermissionDenied
    from django.shortcuts import get_object_or_404, redirect
    from django.urls import reverse
    from django.db import transaction

    if team_id not in [1, 2, 3, 4]:
        raise Http404("الفريق غير موجود")

    if not request.user.is_superuser:
        access = MemberAccess.objects.filter(
            user=request.user
        ).select_related("member").first()

        if (
            access is None
            or access.must_change_password
            or not access.credentials_delivered
            or not can_access_team(access, team_id)
        ):
            raise PermissionDenied("لا تملك صلاحية الحذف.")

    with transaction.atomic():
        audit = get_object_or_404(
            PhysicsAudit.objects.select_for_update(),
            pk=audit_id,
            **_owner_filter(request),
            team=team_id,
            school__team=team_id,
            **({} if request.user.is_superuser else {"is_completed": False}),
        )

        subject = audit.subject

        # حذف الاستمارة وحالات تعديل الدرجات المرتبطة بها
        audit.delete()

    # العودة للصفحة التي حُذفت منها (مثل صفحة الاعتماد لمدير النظام)
    from django.utils.http import url_has_allowed_host_and_scheme

    nxt = request.POST.get("next", "")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return redirect(nxt)
    url = reverse("saved_physics_forms", args=[team_id])
    return redirect(f"{url}?subject={subject}")


# ------------------------------------------------------------------
# كشف الطلبة: البحث بالاسم أو الرقم لتعبئة الاستمارات تلقائيًا
# ------------------------------------------------------------------
@login_required(login_url="/login/")
@require_GET
def student_lookup(request, team_id):
    from django.db.models import Q
    from django.http import JsonResponse

    from schools.models import Student

    if team_id not in [1, 2, 3, 4]:
        raise Http404("الفريق غير موجود")
    if not request.user.is_superuser:
        access = MemberAccess.objects.filter(user=request.user).select_related("member").first()
        if access is None or not can_access_team(access, team_id):
            raise PermissionDenied("لا تملك صلاحية")

    q = " ".join(request.GET.get("q", "").split())
    school = request.GET.get("school", "").strip()
    qs = Student.objects.all()
    if school.isdigit():
        qs = qs.filter(school_id=int(school))
    elif school:
        sch = School.objects.filter(name=school).first()
        qs = qs.filter(school=sch) if sch else qs.filter(school_name=school)
    else:
        qs = qs.filter(school__team=team_id)
    if q.isdigit():
        qs = qs.filter(Q(student_id__startswith=q) | Q(serial_no__startswith=q) | Q(entered_number__startswith=q))
    elif q:
        for part in q.split():
            qs = qs.filter(name__icontains=part)
    elif not school:
        return JsonResponse({"items": []})
    items = [
        {
            "id": s.student_id, "serial": s.serial_no, "name": s.name, "school": s.school.name if s.school else s.school_name,
            "school_id": s.school_id, "grade": s.grade, "section": s.section, "track": s.track,
            "new": s.source == "form", "no": s.entered_number if s.source == "form" else s.student_id,
        }
        for s in qs.select_related("school").order_by("source", "name")[:25]
    ]
    return JsonResponse({"items": items})


# ------------------------------------------------------------------
# مساعدة الفاحص: بيانات المعلم من استمارات سابقة بنفس رقم الملف
# ------------------------------------------------------------------
@login_required(login_url="/login/")
@require_GET
def teacher_lookup(request, team_id):
    from django.http import JsonResponse
    from django.urls import reverse

    if team_id not in [1, 2, 3, 4]:
        raise Http404("الفريق غير موجود")

    if not request.user.is_superuser:
        access = MemberAccess.objects.filter(
            user=request.user
        ).select_related("member").first()
        if (
            access is None
            or access.must_change_password
            or not access.credentials_delivered
            or not can_access_team(access, team_id)
        ):
            raise PermissionDenied("لا تملك صلاحية")

    file_number = request.GET.get("file", "").strip()
    subject = request.GET.get("subject", "").strip()
    exclude = request.GET.get("exclude", "").strip()

    if len(file_number) < 3:
        return JsonResponse({"teacher": None, "previous": []})

    audits = (
        PhysicsAudit.objects.filter(
            # المطابقة برقم ملف المعلم فقط (أي فريق أو مدرسة أو مادة)
            teacher_file_number=file_number,
        )
        .select_related("school", "examiner")
        .order_by("-updated_at")
    )
    if exclude.isdigit():
        audits = audits.exclude(pk=int(exclude))

    audits = list(audits[:20])
    if not audits:
        return JsonResponse({"teacher": None, "previous": []})

    # أحدث بيانات معبأة للمعلم
    teacher = {"name": "", "appointment_year": "", "specialization": ""}
    for audit in audits:
        if not teacher["name"] and audit.teacher_name:
            teacher["name"] = audit.teacher_name
        if not teacher["appointment_year"] and audit.appointment_year:
            teacher["appointment_year"] = audit.appointment_year
        if not teacher["specialization"] and audit.teacher_specialization:
            teacher["specialization"] = audit.teacher_specialization

    user_ids = {a.examiner_id for a in audits}
    names = dict(
        MemberAccess.objects.filter(user_id__in=user_ids)
        .values_list("user_id", "member__name")
    )

    previous = []
    for audit in audits[:20]:
        previous.append({
            "subject": audit.subject,
            "subject_name": audit.get_subject_display(),
            "school_id": audit.school_id,
            "school": audit.school.name if audit.school_id else "",
            "date": audit.visit_date.strftime("%Y/%m/%d") if audit.visit_date else "",
            "examiner": names.get(audit.examiner_id)
            or getattr(audit.examiner, "username", ""),
            "same_subject": audit.subject == subject,
            "academic_year": audit.academic_year or "",
            "semester": audit.semester or "",
            "id": audit.pk,
            "mine": audit.examiner_id == request.user.id,
            "approved": bool(audit.approved_at),
            "edit_url": (
                reverse("physics_form", args=[audit.team])
                + f"?subject={audit.subject}&draft={audit.pk}"
            ),
            "delete_url": reverse("delete_saved_physics_form", args=[audit.team, audit.pk]),
        })

    return JsonResponse({"teacher": teacher, "previous": previous})


def _add_teacher_to_roster(request, audit):
    """يضيف المعلم إلى «قائمة المعلمين الخاضعين للفحص» إن لم يكن فيها (للمدارس التي لها كشف)،
    بحالة «بانتظار التحقق» حتى يعتمده المقرر أو رئيس الفريق أو يدمجه أو يرفضه."""
    from schools.models import TeacherRoster
    from schools.roster import FAMILY_LABELS, family_for_form

    file_number = (audit.teacher_file_number or "").strip()
    name = (audit.teacher_name or "").strip()
    if not file_number or not name or not audit.school_id:
        return
    if not TeacherRoster.objects.filter(school_id=audit.school_id).exists():
        return  # المدرسة لم يصل كشفها بعد
    family = family_for_form(audit.subject)
    user = getattr(request, "user", None) if getattr(request, "user", None) and request.user.is_authenticated else audit.examiner
    existing = TeacherRoster.objects.filter(school_id=audit.school_id, file_number=file_number, family=family).first()
    if existing is None:
        # المعلم موجود بمادة أخرى: لا يُكرر في الكشف، ويظهر عنده تنبيه «مادة مختلفة» في البطاقة
        def _nf(v):
            v = str(v or "").strip()
            return (v[:-2] if v.endswith(".0") else v).lstrip("0")

        same_file = [r for r in TeacherRoster.objects.filter(school_id=audit.school_id)
                     if _nf(r.file_number) == _nf(file_number)]
        if any(not r.reserve for r in same_file):
            return
        existing = next((r for r in same_file if r.reserve and not r.excluded), None)
    if existing is not None:
        if existing.reserve and not existing.excluded:
            # معلم من كشف القاعدة (ليس في كشف المدرسة) اختاره الفاحص: يُضاف للكشف ويُعتمد مباشرة،
            # ويستطيع المقرر أو رئيس الفريق رفضه من البطاقة
            existing.reserve = False
            existing.from_db_form = True
            existing.added_from = audit
            existing.added_by = user
            existing.save(update_fields=["reserve", "from_db_form", "added_from", "added_by", "updated_at"])
            try:
                from dashboard.audit import log_action

                log_action("update", target_type="قائمة المعلمين", target_id=existing.pk,
                           description=f"أُضيف من كشف القاعدة عبر استمارة: {existing.name} ({file_number}) – {existing.subject}",
                           team=audit.team)
            except Exception:
                pass
        return
    subject = FAMILY_LABELS.get(family, audit.get_subject_display())
    row, created = TeacherRoster.objects.get_or_create(
        school_id=audit.school_id, file_number=file_number, subject=subject,
        defaults={
            "team": audit.team, "name": name[:200], "family": family, "source": "form",
            "pending_review": False, "added_from": audit, "added_by": user,
        },
    )
    if created:
        try:
            from dashboard.audit import log_action

            log_action("create", target_type="قائمة المعلمين", target_id=row.pk,
                       description=f"أُضيف من استمارة: {name} ({file_number}) – {subject}", team=audit.team)
        except Exception:
            pass
        try:
            from django.urls import reverse as _rev

            from schools.roster import notify_reviewers

            url = _rev("team_teachers", args=[audit.team]) + "?status=review_form"
            notify_reviewers(
                audit.team,
                "📝 معلمون أُضيفوا من الاستمارات بانتظار التحقق",
                (f"أضاف أحد الفاحصين معلمًا غير موجود في كشف المدرسة:\n"
                 f"• {name} – {file_number} – {subject}\n• المدرسة: {audit.school.name}\n\n"
                 f"قد تكون هناك إضافات أخرى. راجعها واعتمدها أو ادمجها أو ارفضها من صفحة «معلمو مدارس الفريق»:\n{url}"),
                sender=audit.examiner,
            )
        except Exception:
            pass


def _notify_duplicate_teacher(request, audit):
    """
    عند حفظ استمارة برقم ملف معلم سبق أن أدخله فاحص آخر،
    تصل لكل فاحص آخر رسالة واحدة في البريد الداخلي تشرح الواقعة.
    """
    from dashboard.models import Message

    others = (
        PhysicsAudit.objects.filter(teacher_file_number=audit.teacher_file_number)
        .exclude(pk=audit.pk)
        .exclude(examiner_id=audit.examiner_id)
        .select_related("school")
        .order_by("-updated_at")
    )
    by_examiner = {}
    for other in others:
        by_examiner.setdefault(other.examiner_id, []).append(other)
    if not by_examiner:
        return 0

    names = dict(
        MemberAccess.objects.filter(
            user_id__in=list(by_examiner) + [request.user.id]
        ).values_list("user_id", "member__name")
    )
    me = names.get(request.user.id) or (
        "مدير النظام" if request.user.is_superuser else request.user.get_username()
    )
    visit = audit.visit_date.strftime("%Y/%m/%d") if audit.visit_date else "—"
    sent = 0
    for examiner_id, items in by_examiner.items():
        mine = "\n".join(
            f"• {o.get_subject_display()} – {o.school.name if o.school_id else ''}"
            f" – {o.visit_date.strftime('%Y/%m/%d') if o.visit_date else ''}"
            for o in items[:5]
        )
        body = (
            f"السلام عليكم،\n\n"
            f"للعلم: أدخل الفاحص ({me}) استمارة فحص وتدقيق لمعلم سبق أن أدخلتَ له استمارة "
            f"بنفس رقم الملف ({audit.teacher_file_number}).\n\n"
            f"استمارة الفاحص ({me}):\n"
            f"• المعلم: {audit.teacher_name or '—'}\n"
            f"• المادة: {audit.get_subject_display()}\n"
            f"• المدرسة: {audit.school.name if audit.school_id else '—'}\n"
            f"• تاريخ الزيارة: {visit}\n\n"
            f"استماراتك لنفس المعلم:\n{mine}\n\n"
            f"يُرجى التنسيق مع الفاحص لتجنب تكرار فحص المعلم نفسه. "
            f"يمكنك الرد على هذه الرسالة مباشرة.\n\n"
            f"(رسالة آلية من نظام الفحص والتدقيق)"
        )
        Message.objects.create(
            sender=request.user,
            recipient_id=examiner_id,
            subject=f"تنبيه: تكرار رقم ملف المعلم {audit.teacher_file_number}"[:200],
            body=body,
        )
        sent += 1
    return sent


def _examiner_sig_uri(user):
    import base64

    from dashboard.models import MemberSignature

    sig = MemberSignature.objects.filter(user=user).only("image").first() if user.is_authenticated else None
    if sig is None or not sig.image:
        return ""
    return "data:image/png;base64," + base64.b64encode(bytes(sig.image)).decode()


def _apply_examiner_signature(request, audit):
    """
    توقيع الفاحص عند الحفظ (لصاحب الاستمارة فقط):
      saved → اعتماد توقيعه المحفوظ في «توقيعي»
      drawn → توقيع جديد يُحفظ في «توقيعي» ويُعتمد
    """
    import base64

    from dashboard.models import MemberSignature

    if audit.examiner_id and audit.examiner_id != request.user.id:
        return
    mode = request.POST.get("examiner_signature_mode", "").strip()
    if mode == "saved":
        if MemberSignature.objects.filter(user=request.user).exists():
            audit.examiner_signed_at = timezone.now()
    elif mode == "drawn":
        data = request.POST.get("examiner_signature_data", "")
        prefix = "data:image/png;base64,"
        if not data.startswith(prefix):
            return
        try:
            raw = base64.b64decode(data[len(prefix):], validate=True)
        except Exception:
            return
        if raw.startswith(b"\x89PNG") and 200 < len(raw) <= 600 * 1024:
            sig = MemberSignature.objects.filter(user=request.user).first()
            if sig is None:
                MemberSignature.objects.create(user=request.user, image=raw)
            else:
                sig.image = raw
                sig.save()
            audit.examiner_signed_at = timezone.now()


def _apply_teacher_signature(request, audit):
    """
    teacher_signature_mode:
      electronic → حفظ صورة التوقيع المرسلة (data:image/png;base64,...)
      paper      → حذف أي توقيع إلكتروني (يوقّع المعلم على النسخة المطبوعة)
      keep/فارغ  → لا تغيير
    """
    import base64

    mode = request.POST.get("teacher_signature_mode", "").strip()
    if mode == "paper":
        audit.teacher_signature = None
        audit.teacher_signed_at = None
    elif mode == "electronic":
        data = request.POST.get("teacher_signature_data", "")
        prefix = "data:image/png;base64,"
        if data.startswith(prefix):
            try:
                raw = base64.b64decode(data[len(prefix):], validate=True)
            except Exception:
                raw = b""
            # صورة PNG صحيحة وحجمها معقول (حتى 600 كيلوبايت)
            if raw.startswith(b"\x89PNG") and 200 < len(raw) <= 600 * 1024:
                audit.teacher_signature = raw
                audit.teacher_signed_at = timezone.now()


@login_required(login_url="/login/")
def teacher_roster(request, team_id):
    """معلمو المدرسة من «قائمة المعلمين الخاضعين للفحص» لاختيار المعلم في الاستمارة."""
    from django.http import JsonResponse

    from schools.models import TeacherRoster
    from schools.roster import FAMILY_LABELS, audited_keys, family_for_form, is_audited

    if team_id not in [1, 2, 3, 4]:
        raise Http404("الفريق غير موجود")
    if not request.user.is_superuser:
        access = MemberAccess.objects.filter(user=request.user).select_related("member").first()
        if access is None or not can_access_team(access, team_id):
            raise PermissionDenied("لا تملك صلاحية")

    school_id = request.GET.get("school", "")
    if not school_id.isdigit():
        return JsonResponse({"has_roster": False, "match": [], "others": []})
    family = family_for_form(request.GET.get("subject", ""))
    rows = list(
        TeacherRoster.objects.filter(school_id=int(school_id), excluded=False).order_by("name")
    )
    keys, files = audited_keys(school_ids=[int(school_id)])

    def item(r):
        return {
            "name": r.name,
            "file": r.file_number,
            "subject": r.subject,
            "sections": r.sections,
            "year": r.appointment_year,
            "spec": r.specialization,
            "audited": is_audited(r, keys, files),
            "not_approved": r.not_approved,
        }

    card = [r for r in rows if not r.reserve]
    reserve = [r for r in rows if r.reserve]
    match = [item(r) for r in card if r.family == family]
    others = [item(r) for r in card if r.family != family]
    # معلمو كشف القاعدة غير الموجودين في كشف المدرسة: المادة نفسها أولًا
    reserve.sort(key=lambda r: (r.family != family, r.name))
    db = [dict(item(r), db=True, same=r.family == family) for r in reserve]
    return JsonResponse({
        "has_roster": bool(rows),
        "subject_label": FAMILY_LABELS.get(family, ""),
        "match": match,
        "others": others,
        "db": db,
    })
