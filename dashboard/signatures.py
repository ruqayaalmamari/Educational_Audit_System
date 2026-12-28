"""
التوقيع الإلكتروني للأعضاء واعتماد رئيس الفريق للاستمارات.

- كل عضو يحفظ توقيعه مرة واحدة من صفحة «توقيعي» (رسمًا أو رفع صورة).
- توقيع الفاحص يظهر تلقائيًا في خانة «توقيعه» بجانب اسم الفاحص عند التصدير.
- توقيع رئيس الفريق يظهر فقط في الاستمارات التي اعتمدها.
- أي تعديل لاحق على الاستمارة يلغي الاعتماد حتى يعتمدها رئيس الفريق من جديد.
"""

import base64
import io
import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import MemberSignature

PNG_HEADER = b"\x89PNG\r\n\x1a\n"
MAX_BYTES = 400 * 1024


# ------------------------------------------------------------------
# صلاحيات
# ------------------------------------------------------------------
def _member(user):
    from members.models import MemberAccess

    access = MemberAccess.objects.select_related("member").filter(user=user).first()
    return access.member if access else None


def is_team_leader(user, team_id):
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    member = _member(user)
    return bool(member and member.role == "leader" and member.team == team_id)


def team_leader_user(team_id):
    """حساب رئيس الفريق (لجلب توقيعه)."""
    from members.models import MemberAccess

    access = (
        MemberAccess.objects.filter(member__team=team_id, member__role="leader")
        .order_by("member__list_order", "member_id")
        .first()
    )
    return access.user if access else None


def signature_bytes(user):
    if user is None:
        return None
    sig = MemberSignature.objects.filter(user=user).only("image").first()
    if sig and sig.image:
        return bytes(sig.image)
    return None


# ------------------------------------------------------------------
# صفحة «توقيعي»
# ------------------------------------------------------------------
@login_required(login_url="/login/")
def my_signature(request):
    sig = MemberSignature.objects.filter(user=request.user).first()

    if request.method == "POST":
        if request.POST.get("action") == "delete":
            if sig:
                sig.delete()
            messages.success(request, "تم حذف التوقيع.")
            return redirect("my_signature")

        data = request.POST.get("signature", "")
        match = re.match(r"^data:image/png;base64,([A-Za-z0-9+/=\s]+)$", data)
        if not match:
            messages.error(request, "لم يُرسل توقيع صالح. ارسم توقيعك أو اختر صورة ثم اضغط حفظ.")
            return redirect("my_signature")

        try:
            raw = base64.b64decode(match.group(1), validate=False)
        except Exception:
            raw = b""

        if not raw.startswith(PNG_HEADER) or len(raw) > MAX_BYTES:
            messages.error(request, "صيغة التوقيع غير صالحة أو حجمه كبير جدًا.")
            return redirect("my_signature")

        if sig is None:
            sig = MemberSignature(user=request.user)
        sig.image = raw
        sig.save()
        messages.success(request, "تم حفظ توقيعك، وسيظهر في الاستمارات عند التصدير.")
        return redirect("my_signature")

    return render(request, "members/my_signature.html", {
        "team": {"name": "توقيعي", "scope": "التوقيع الإلكتروني للاستمارات"},
        "signature": sig,
    })


@login_required(login_url="/login/")
def my_signature_image(request):
    data = signature_bytes(request.user)
    if not data:
        raise Http404()
    response = HttpResponse(data, content_type="image/png")
    response["Cache-Control"] = "private, no-store"
    return response


@login_required(login_url="/login/")
def signature_image_admin(request, user_id):
    """عرض توقيع أي عضو لمدير النظام فقط."""
    if not request.user.is_superuser:
        raise PermissionDenied("متاح لمدير النظام فقط")
    from django.contrib.auth import get_user_model

    data = signature_bytes(get_user_model().objects.filter(pk=user_id).first())
    if not data:
        raise Http404()
    response = HttpResponse(data, content_type="image/png")
    response["Cache-Control"] = "private, no-store"
    return response


# ------------------------------------------------------------------
# اعتماد رئيس الفريق
# ------------------------------------------------------------------
@login_required(login_url="/login/")
@require_POST
def toggle_approval(request, team_id, audit_id):
    from forms_library.models import PhysicsAudit

    if not is_team_leader(request.user, team_id):
        raise PermissionDenied("الاعتماد متاح لرئيس الفريق فقط")

    audit = get_object_or_404(PhysicsAudit, pk=audit_id, team=team_id)

    if request.POST.get("action") == "unapprove":
        audit.approved_at = None
        audit.approved_by = None
        messages.success(request, "تم إلغاء اعتماد الاستمارة.")
    else:
        audit.approved_at = timezone.now()
        audit.approved_by = request.user
        if signature_bytes(team_leader_user(team_id)) is None:
            messages.warning(
                request,
                "تم الاعتماد، لكن لا يوجد توقيع محفوظ لرئيس الفريق. أضفه من صفحة «توقيعي» ليظهر في الاستمارة.",
            )
        else:
            messages.success(request, "تم اعتماد الاستمارة وسيظهر توقيع رئيس الفريق فيها.")

    # حفظ حقول الاعتماد فقط دون تغيير «آخر تعديل»
    extra = {"returned_at": None} if audit.approved_at else {}
    PhysicsAudit.objects.filter(pk=audit.pk).update(
        approved_at=audit.approved_at, approved_by=audit.approved_by, **extra
    )
    try:
        from .reviews import add_review

        add_review(audit, "approved" if audit.approved_at else "unapproved", request.user)
    except Exception:
        pass

    try:
        from .audit import log_action

        log_action(
            "update",
            target_type="اعتماد استمارة",
            target_id=audit.pk,
            description=("اعتماد: " if audit.approved_at else "إلغاء اعتماد: ") + str(audit),
            team=team_id,
        )
    except Exception:
        pass

    next_url = request.POST.get("next", "")
    if not next_url.startswith("/") or next_url.startswith("//"):
        next_url = f"/forms/examiners/physics/{team_id}/saved/?subject={audit.subject}"
    return redirect(next_url)


# ------------------------------------------------------------------
# «المعلم غير موافق عليه»: تنتهي الاستمارة دون اعتماد وتُصدَّر بعبارة حمراء
# ------------------------------------------------------------------
REFUSED_TEXT = "المعلم غير موافق عليه"
REFUSED_TEXT_EN = "Teacher not approved"


def can_mark_refused(user, audit):
    """رئيس الفريق والمقرر والمشرف العام ومدير النظام، وفاحص الاستمارة."""
    from .visit_plan import can_edit_plan

    if not user.is_authenticated:
        return False
    return audit.examiner_id == user.id or can_edit_plan(user, audit.team) or is_team_leader(user, audit.team)


@login_required(login_url="/login/")
@require_POST
def toggle_teacher_refused(request, team_id, audit_id):
    from forms_library.models import PhysicsAudit

    audit = get_object_or_404(PhysicsAudit, pk=audit_id, team=team_id)
    if not can_mark_refused(request.user, audit):
        raise PermissionDenied("لرئيس الفريق والمقرر وفاحص الاستمارة")

    if request.POST.get("action") == "clear":
        PhysicsAudit.objects.filter(pk=audit.pk).update(teacher_refused_at=None, teacher_refused_by=None)
        messages.success(request, "أُلغيت عبارة «المعلم غير موافق عليه»، وعادت الاستمارة لانتظار اعتماد رئيس الفريق.")
        desc = "إلغاء «المعلم غير موافق عليه»: "
    else:
        # لا تحتاج الاستمارة اعتمادًا: يُلغى أي اعتماد أو إرجاع سابق
        PhysicsAudit.objects.filter(pk=audit.pk).update(
            teacher_refused_at=timezone.now(), teacher_refused_by=request.user,
            approved_at=None, approved_by=None, returned_at=None,
        )
        messages.success(request, "سُجّل «المعلم غير موافق عليه»: انتهت الاستمارة دون اعتماد، وتظهر العبارة باللون الأحمر أسفلها وعند تصديرها.")
        desc = "المعلم غير موافق عليه: "
    try:
        from .audit import log_action

        log_action("update", target_type="اعتماد استمارة", target_id=audit.pk, description=desc + str(audit), team=team_id)
    except Exception:
        pass

    next_url = request.POST.get("next", "")
    if not next_url.startswith("/") or next_url.startswith("//"):
        next_url = f"/forms/examiners/physics/{team_id}/saved/?subject={audit.subject}"
    return redirect(next_url)


def _leader_sign_cell(document):
    """خانة «توقيعه» المقابلة لاسم رئيس الفريق في جدول التوقيعات (أو None)."""
    for row in document.element.body.iter(W + "tr"):
        cells = [c for c in row if c.tag == W + "tc"]
        if len(cells) < 3 or len(cells) > 6:
            continue
        lowered = [_text(c).lower() for c in cells]
        sign_idx = next((i for i, t in enumerate(lowered)
                         if any(lbl in t for lbl in SIGN_LABELS) and "المعلم" not in t and "teacher" not in t), None)
        name_idx = next((i for i, t in enumerate(lowered) if any(lbl in t for lbl in LEADER_LABELS)), None)
        if sign_idx is None or name_idx is None:
            continue
        target = sign_idx + 1 if name_idx < sign_idx else sign_idx - 1
        if 0 <= target < len(cells) and not lowered[target]:
            return cells[target]
    return None


def put_refused_text(document, audit):
    """عبارة «المعلم غير موافق عليه» باللون الأحمر أسفل الاستمارة: في خانة توقيع رئيس الفريق
    (فالاستمارة لا تُعتمد)، وإن لم توجد الخانة ففي آخر المستند."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor
    from docx.text.paragraph import Paragraph

    from forms_library.bilingual import is_bilingual_subject

    arabic = not is_bilingual_subject(audit.subject)
    text = REFUSED_TEXT if arabic else REFUSED_TEXT_EN
    cell = _leader_sign_cell(document)
    if cell is not None:
        ps = cell.findall(W + "p")
        if ps:
            p = Paragraph(ps[0], document._body)
        else:
            el = OxmlElement("w:p")
            cell.append(el)
            p = Paragraph(el, document._body)
        size = 10
    else:
        p = document.add_paragraph()
        size = 14
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    if arabic and p._p.get_or_add_pPr().find(qn("w:bidi")) is None:
        p._p.get_or_add_pPr().insert(0, OxmlElement("w:bidi"))
    run = p.add_run(text)
    run.font.bold = True
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor(0xDC, 0x26, 0x26)
    rpr = run._r.get_or_add_rPr()
    rpr.get_or_add_bCs()
    sz = rpr.find(qn("w:sz"))
    if sz is not None:
        szcs = OxmlElement("w:szCs")
        szcs.set(qn("w:val"), str(size * 2))
        sz.addnext(szcs)
    if arabic:
        rpr.get_or_add_rtl()
    return document


# ------------------------------------------------------------------
# وضع التواقيع في ملف Word
# ------------------------------------------------------------------
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

EXAMINER_LABELS = ("الفاحص", "moderator")
LEADER_LABELS = ("رئيس الفريق", "team head")
SIGN_LABELS = ("توقيع", "signature")


def _text(node):
    return "".join(t.text or "" for t in node.iter(W + "t")).strip()


def _put_picture(document, cell, data):
    from docx.shared import Cm
    from docx.text.paragraph import Paragraph
    from docx.oxml.ns import qn

    paragraphs = cell.findall(W + "p")
    if paragraphs:
        p = paragraphs[0]
    else:
        from docx.oxml import OxmlElement

        p = OxmlElement("w:p")
        cell.append(p)

    # توسيط التوقيع في الخانة
    ppr = p.find(W + "pPr")
    if ppr is None:
        from docx.oxml import OxmlElement

        ppr = OxmlElement("w:pPr")
        p.insert(0, ppr)
    jc = ppr.find(W + "jc")
    if jc is None:
        from docx.oxml import OxmlElement

        jc = OxmlElement("w:jc")
        ppr.append(jc)
    jc.set(qn("w:val"), "center")

    # بلا مسافات قبل الفقرة وبعدها، وتباعد أسطر مفرد، حتى لا يزيد ارتفاع الصف
    from docx.oxml import OxmlElement

    sp = ppr.find(W + "spacing")
    if sp is None:
        sp = OxmlElement("w:spacing")
        ppr.insert(0 if ppr.find(W + "pStyle") is None else 1, sp)
    for k, v in (("w:before", "0"), ("w:after", "0"), ("w:line", "240"), ("w:lineRule", "auto")):
        sp.set(qn(k), v)
    for k in ("w:beforeAutospacing", "w:afterAutospacing"):
        if sp.get(qn(k)) is not None:
            del sp.attrib[qn(k)]

    paragraph = Paragraph(p, document._body)
    run = paragraph.add_run()
    run.add_picture(io.BytesIO(data), height=_signature_height(cell))


SIGNATURE_MAX_PT = 27.0  # ≈ 0.95 سم
SIGNATURE_MIN_PT = 12.0


def _signature_height(cell):
    """ارتفاع التوقيع على قدر ارتفاع الصف، فلا يتمدد جدول التوقيعات ولا يتداخل مع ما تحته."""
    from docx.shared import Pt

    height = SIGNATURE_MAX_PT
    tr = cell.getparent()
    trpr = tr.find(W + "trPr") if tr is not None else None
    trh = trpr.find(W + "trHeight") if trpr is not None else None
    if trh is not None:
        try:
            row_pt = int(trh.get(W + "val")) / 20
            height = min(SIGNATURE_MAX_PT, max(SIGNATURE_MIN_PT, row_pt - 3))
        except (TypeError, ValueError):
            pass
    return Pt(height)


TEACHER_SIGN_LABELS = ("توقيع المعلم", "teacher's signature", "teacher signature")


def _put_teacher_signature(document, data):
    """توقيع المعلم الإلكتروني في الخانة الفارغة المجاورة لعبارة «توقيع المعلم» (مرة واحدة)."""
    body = document.element.body
    for row in body.iter(W + "tr"):
        cells = [c for c in row if c.tag == W + "tc"]
        texts = [_text(c) for c in cells]
        # إزالة التطويل والتشكيل («توقيع الـمُعلم» في القوالب العربية)
        plain = [re.sub(r"[\u0640\u064b-\u0652]", "", t).lower() for t in texts]
        label_idx = next(
            (i for i, t in enumerate(plain) if any(lbl in t for lbl in TEACHER_SIGN_LABELS)),
            None,
        )
        if label_idx is None:
            continue
        for target in (label_idx + 1, label_idx - 1):
            if 0 <= target < len(cells) and not texts[target]:
                _put_picture(document, cells[target], data)
                return True
    return False


def apply_signatures(document, audit):
    """
    وضع توقيع الفاحص (دائمًا إن وُجد) وتوقيع رئيس الفريق (بعد الاعتماد فقط)
    في خانتي «توقيعه» بجدول التوقيعات.
    """
    # ختم المدرسة (إن صُوِّر لهذه الزيارة)
    try:
        from .stamps import apply_stamp

        apply_stamp(document, audit)
    except Exception:
        pass

    if getattr(audit, "teacher_refused_at", None):
        try:
            put_refused_text(document, audit)
        except Exception:
            pass

    teacher_sig = getattr(audit, "teacher_signature", None)
    if teacher_sig:
        try:
            _put_teacher_signature(document, bytes(teacher_sig))
        except Exception:
            pass

    examiner_sig = signature_bytes(audit.examiner)
    leader_sig = None
    if getattr(audit, "approved_at", None):
        leader_sig = signature_bytes(team_leader_user(audit.team))

    if not examiner_sig and not leader_sig:
        return document

    body = document.element.body
    for row in body.iter(W + "tr"):
        cells = [c for c in row if c.tag == W + "tc"]
        if len(cells) < 3 or len(cells) > 6:
            continue
        texts = [_text(c) for c in cells]
        lowered = [t.lower() for t in texts]

        sign_idx = next(
            (i for i, t in enumerate(lowered)
             if any(lbl in t for lbl in SIGN_LABELS) and "المعلم" not in t and "teacher" not in t),
            None,
        )
        if sign_idx is None:
            continue

        name_idx = None
        data = None
        for i, t in enumerate(lowered):
            if i == sign_idx:
                continue
            if any(lbl in t for lbl in EXAMINER_LABELS):
                name_idx, data = i, examiner_sig
                break
            if any(lbl in t for lbl in LEADER_LABELS):
                name_idx, data = i, leader_sig
                break
        if name_idx is None or not data:
            continue

        target = sign_idx + 1 if name_idx < sign_idx else sign_idx - 1
        if not (0 <= target < len(cells)) or texts[target]:
            continue

        try:
            _put_picture(document, cells[target], data)
        except Exception:
            continue

    return document
