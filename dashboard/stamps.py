"""
ختم المدرسة في الاستمارة:
- يُصوَّر الختم من ورقة بيضاء (كاميرا الهاتف مباشرة، أو كاميرا الحاسوب، أو صورة/ملف ممسوح)،
  ويحذف المتصفح البياض فيبقى حبر الختم على خلفية شفافة.
- الهاتف لا يحتاج تسجيل دخول: رمز QR مؤقت (20 دقيقة) خاص بالمدرسة وتاريخ الزيارة.
- الختم واحد لكل زيارة مدرسة (المدرسة + تاريخ الزيارة)، ويظهر في استمارات المدرسة لذلك اليوم.
"""

import base64
import json
import struct
from copy import deepcopy

from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

TOKEN_SALT = "school-stamp"
TOKEN_AGE = 20 * 60  # ثانية
MAX_BYTES = 2 * 1024 * 1024


# ------------------------------------------------------------------
# أدوات
# ------------------------------------------------------------------
def stamp_date(audit):
    if audit.visit_date:
        return audit.visit_date
    if getattr(audit, "created_at", None):
        return timezone.localtime(audit.created_at).date()
    return timezone.localdate()


def stamp_for(audit):
    from schools.models import SchoolStamp

    if not audit.school_id:
        return None
    try:
        return SchoolStamp.objects.filter(school_id=audit.school_id, visit_date=stamp_date(audit)).first()
    except Exception:  # noqa: BLE001 — قبل تحديث قاعدة البيانات (stamp_update.bat)
        return None


def can_stamp(user, audit):
    if not user.is_authenticated:
        return False
    if user.is_superuser or audit.examiner_id == user.id:
        return True
    from members.access import can_follow_team

    from .signatures import is_team_leader

    return is_team_leader(user, audit.team) or can_follow_team(user, audit.team)


def stamps_for(forms):
    """علامة «مختومة» لكل استمارة في القائمة."""
    from schools.models import SchoolStamp

    keys = {(f.school_id, stamp_date(f)) for f in forms if f.school_id}
    if not keys:
        for f in forms:
            f.has_stamp = False
        return
    try:
        found = set(
            SchoolStamp.objects.filter(
                school_id__in={k[0] for k in keys}, visit_date__in={k[1] for k in keys}
            ).values_list("school_id", "visit_date")
        )
    except Exception:  # noqa: BLE001 — قبل تحديث قاعدة البيانات (stamp_update.bat)
        found = set()
    for f in forms:
        f.has_stamp = (f.school_id, stamp_date(f)) in found


def _png_size(data):
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    w, h = struct.unpack(">II", data[16:24])
    return w, h


def _decode_png(payload):
    text = payload or ""
    if "," in text and text.startswith("data:"):
        head, text = text.split(",", 1)
        if "image/png" not in head:
            return None
    try:
        data = base64.b64decode(text, validate=False)
    except (ValueError, TypeError):
        return None
    if not data or len(data) > MAX_BYTES:
        return None
    size = _png_size(data)
    if not size or not (20 <= size[0] <= 2000 and 20 <= size[1] <= 2000):
        return None
    return data, size


def _save(school_id, day, data, size, user, source):
    from schools.models import SchoolStamp

    obj, _ = SchoolStamp.objects.update_or_create(
        school_id=school_id,
        visit_date=day,
        defaults={
            "image": data,
            "width": size[0],
            "height": size[1],
            "source": source,
            "captured_by": user if (user is not None and user.is_authenticated) else None,
        },
    )
    try:
        from .audit import log_action

        log_action(
            "update",
            target_type="ختم مدرسة",
            target_id=obj.pk,
            description=f"تصوير ختم {obj.school} لزيارة {day:%Y/%m/%d} ({source})",
        )
    except Exception:
        pass
    return obj


def _info(stamp):
    if not stamp:
        return {"has": False}
    who = ""
    if stamp.captured_by_id:
        from members.models import MemberAccess

        who = (
            MemberAccess.objects.filter(user_id=stamp.captured_by_id)
            .values_list("member__name", flat=True).first()
            or stamp.captured_by.get_username()
        )
    return {
        "has": True,
        "version": int(stamp.captured_at.timestamp()),
        "at": timezone.localtime(stamp.captured_at).strftime("%Y/%m/%d %H:%M"),
        "by": who,
        "source": {"phone": "الهاتف", "camera": "كاميرا الحاسوب أو الهاتف", "upload": "صورة مرفوعة"}.get(stamp.source, ""),
    }


def _audit(request, audit_id):
    from forms_library.models import PhysicsAudit

    audit = get_object_or_404(PhysicsAudit.objects.select_related("school"), pk=audit_id)
    if not can_stamp(request.user, audit):
        raise PermissionDenied("ختم المدرسة متاح لفاحص الاستمارة ورئيس الفريق والمقرر")
    return audit


# ------------------------------------------------------------------
# صفحات الحاسوب (بتسجيل دخول)
# ------------------------------------------------------------------
@login_required(login_url="/login/")
def stamp_info(request, audit_id):
    audit = _audit(request, audit_id)
    day = stamp_date(audit)
    token = signing.dumps(
        {"s": audit.school_id, "d": day.isoformat(), "u": request.user.id, "a": audit.id}, salt=TOKEN_SALT
    )
    stamp = stamp_for(audit)
    data = _info(stamp)
    data.update({
        "school": audit.school.name if audit.school_id else "",
        "date": day.strftime("%Y/%m/%d"),
        "phone_path": reverse("stamp_phone", args=[token]),
        "image_url": reverse("stamp_image", args=[audit.id]) + (f"?v={data['version']}" if stamp else ""),
        "expires_min": TOKEN_AGE // 60,
    })
    return JsonResponse(data)


@login_required(login_url="/login/")
def stamp_image(request, audit_id):
    audit = _audit(request, audit_id)
    stamp = stamp_for(audit)
    if not stamp:
        raise Http404("لا يوجد ختم")
    response = HttpResponse(bytes(stamp.image), content_type="image/png")
    response["Cache-Control"] = "private, max-age=60"
    return response


@login_required(login_url="/login/")
@require_POST
def stamp_upload(request, audit_id):
    audit = _audit(request, audit_id)
    try:
        body = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        body = {}
    decoded = _decode_png(body.get("image"))
    if not decoded:
        return JsonResponse({"ok": False, "error": "صورة الختم غير صالحة"}, status=400)
    source = body.get("source") if body.get("source") in ("camera", "upload") else "upload"
    stamp = _save(audit.school_id, stamp_date(audit), decoded[0], decoded[1], request.user, source)
    return JsonResponse({"ok": True, **_info(stamp)})


@login_required(login_url="/login/")
@require_POST
def stamp_delete(request, audit_id):
    audit = _audit(request, audit_id)
    stamp = stamp_for(audit)
    if stamp:
        stamp.delete()
    return JsonResponse({"ok": True})


# ------------------------------------------------------------------
# صفحة الهاتف (رابط مؤقت من رمز QR، بلا تسجيل دخول)
# ------------------------------------------------------------------
def _token(token):
    try:
        data = signing.loads(token, salt=TOKEN_SALT, max_age=TOKEN_AGE)
    except signing.SignatureExpired:
        return None, "انتهت صلاحية الرمز (20 دقيقة). افتح نافذة الختم في الحاسوب وامسح الرمز الجديد."
    except signing.BadSignature:
        return None, "الرابط غير صالح."
    return data, None


def stamp_phone(request, token):
    from schools.models import School

    data, error = _token(token)
    school = None
    if data:
        school = School.objects.filter(pk=data.get("s")).first()
        if school is None:
            error = "المدرسة غير موجودة."
    return render(request, "dashboard/stamp_phone.html", {
        "error": error,
        "school": school,
        "day": data.get("d", "").replace("-", "/") if data else "",
        "upload_path": reverse("stamp_phone_upload", args=[token]) if not error else "",
    })


@csrf_exempt  # محمي بالرمز الموقّع المؤقت
@require_POST
def stamp_phone_upload(request, token):
    from datetime import date

    from django.contrib.auth import get_user_model

    data, error = _token(token)
    if error:
        return JsonResponse({"ok": False, "error": error}, status=403)
    try:
        body = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        body = {}
    decoded = _decode_png(body.get("image"))
    if not decoded:
        return JsonResponse({"ok": False, "error": "صورة الختم غير صالحة"}, status=400)
    user = get_user_model().objects.filter(pk=data.get("u")).first()
    _save(int(data["s"]), date.fromisoformat(data["d"]), decoded[0], decoded[1], user, "phone")
    return JsonResponse({"ok": True})


# ------------------------------------------------------------------
# وضع الختم في ملف Word
# ------------------------------------------------------------------
_WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
EMU_TWIP = 635
STAMP_MAX = 2200 * EMU_TWIP  # ≈ 3.9 سم


def _anchor_text(anchor):
    return "".join(t.text or "" for t in anchor.iter(_W + "t"))


def apply_stamp(document, audit):
    """وضع ختم المدرسة فوق خانة «الختم / STAMP» دون تغيير أي جدول."""
    import io

    from docx.text.paragraph import Paragraph

    stamp = stamp_for(audit)
    if not stamp:
        return document
    body = document.element.body
    box = None
    for a in body.iter(_WP + "anchor"):
        t = _anchor_text(a)
        if len(t) < 80 and ("الختم" in t or "STAMP" in t.upper()):
            box = a
            break
    if box is None:
        return document
    paragraph = next((p for p in box.iterancestors(_W + "p")), None)
    # الفقرة الخارجية (وليس فقرة داخل مربع نص)
    for p in box.iterancestors(_W + "p"):
        paragraph = p
    if paragraph is None:
        return document

    ext = box.find(_WP + "extent")
    bw, bh = int(ext.get("cx")), int(ext.get("cy"))
    w, h = stamp.width or 1, stamp.height or 1
    scale = STAMP_MAX / max(w, h)
    sw, sh = int(w * scale), int(h * scale)

    run = Paragraph(paragraph, document._body).add_run()
    run.add_picture(io.BytesIO(bytes(stamp.image)), width=sw, height=sh)
    drawing = run._r.find(_W + "drawing")
    inline = drawing.find(_WP + "inline")

    english = "STAMP" in _anchor_text(box).upper()
    ph, pv = deepcopy(box.find(_WP + "positionH")), deepcopy(box.find(_WP + "positionV"))
    oh, ov = ph.find(_WP + "posOffset"), pv.find(_WP + "posOffset")
    if oh is None or ov is None:
        drawing.getparent().remove(drawing)
        return document
    # العربية: فوق خانة «مدير المدرسة / الختم» في وسطها، ونازلًا قليلًا
    # الإنجليزية: تحت كلمة STAMP
    # الختم في منتصف خانة «مدير المدرسة / الختم» (أو تحت كلمة STAMP)، خلف النص كالختم الحقيقي
    if english:
        oh.text = str(int(oh.text) + (bw - sw) // 2)
    else:
        # في الفراغ يسار خانة «مدير المدرسة / الختم» بعيدًا عن كتابتها (يتداخل معها بنحو 0.3 سم فقط)
        oh.text = str(int(oh.text) - sw + 108000)  # 108000 EMU = 0.3 سم
    if english:
        ov.text = str(int(ov.text) + bh // 3)
    else:
        ov.text = str(int(ov.text) + (bh - sh) // 2 + 108000)  # أدنى قليلًا (0.3 سم) بعيدًا عن الجدول أعلاه

    rel = 251658240  # أدنى طبقة: خلف النصوص والجداول
    ids = [int(d.get("id") or 0) for d in body.iter(_WP + "docPr")]
    anchor = inline.makeelement(_WP + "anchor", {
        "distT": "0", "distB": "0", "distL": "0", "distR": "0", "simplePos": "0",
        "relativeHeight": str(rel), "behindDoc": "1", "locked": "0",
        "layoutInCell": "1", "allowOverlap": "1",
    })
    sp = anchor.makeelement(_WP + "simplePos", {"x": "0", "y": "0"})
    anchor.append(sp)
    anchor.append(ph)
    anchor.append(pv)
    for tag in ("extent", "effectExtent"):
        el = inline.find(_WP + tag)
        if el is not None:
            anchor.append(el)
    if anchor.find(_WP + "effectExtent") is None:
        anchor.append(anchor.makeelement(_WP + "effectExtent", {"l": "0", "t": "0", "r": "0", "b": "0"}))
    anchor.append(anchor.makeelement(_WP + "wrapNone", {}))
    for tag in ("docPr", "cNvGraphicFramePr"):
        el = inline.find(_WP + tag)
        if el is not None:
            if tag == "docPr":
                el.set("id", str(max(ids + [0]) + 1))
                el.set("name", "ختم المدرسة")
            anchor.append(el)
    graphic = inline.find("{http://schemas.openxmlformats.org/drawingml/2006/main}graphic")
    anchor.append(graphic)
    drawing.replace(inline, anchor)
    return document
