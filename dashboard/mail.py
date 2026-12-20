"""البريد الداخلي: رسائل خاصة بين أعضاء الفرق."""

import mimetypes
import uuid
from pathlib import Path

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from members.models import MemberAccess, TeamMember

from .models import Message

TEAM_NAMES = dict(TeamMember.TEAM_CHOICES)
ALLOWED_EXT = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".png", ".jpg", ".jpeg", ".txt", ".zip"}
MAX_UPLOAD = 10 * 1024 * 1024

# اسم مدير النظام كما يظهر في نظام المراسلات فقط
ADMIN_DISPLAY_NAME = "مدير النظام (د. رقية المعمري)"


def _allowed(user):
    return user.is_superuser or MemberAccess.objects.filter(user=user).exists()


def _people():
    """كل من يمكن مراسلته: الأعضاء ذوو الحسابات النشطة، ومدير النظام."""
    people = {}
    for a in MemberAccess.objects.select_related("user", "member").filter(user__is_active=True):
        m = a.member
        people[a.user_id] = {
            "id": a.user_id,
            "name": m.name,
            "role": m.get_role_display(),
            "team": m.team or 0,
            "team_name": TEAM_NAMES.get(m.team, "جميع الفرق") if m.team else "جميع الفرق",
            "order": (m.team or 0, {"supervisor": 0, "leader": 1, "secretary": 2}.get(m.role, 3), m.name),
        }
    for u in get_user_model().objects.filter(is_superuser=True, is_active=True):
        if u.id not in people:
            people[u.id] = {"id": u.id, "name": ADMIN_DISPLAY_NAME, "role": "مدير النظام", "team": 0,
                            "team_name": "الإدارة", "order": (-1, 0, "")}
    return people


def unread_mail(user):
    if not user.is_authenticated:
        return 0
    return Message.objects.filter(recipient=user, read_at__isnull=True, recipient_deleted=False).count()


@login_required(login_url="/login/")
def mailbox(request):
    if not _allowed(request.user):
        raise PermissionDenied("البريد لأعضاء الفرق فقط")

    box = request.GET.get("box", "inbox")
    people = _people()
    q = request.GET.get("q", "").strip()

    if box == "sent":
        items = Message.objects.filter(sender=request.user, sender_deleted=False)
    else:
        box = "inbox"
        items = Message.objects.filter(recipient=request.user, recipient_deleted=False)
    if q:
        items = items.filter(Q(subject__icontains=q) | Q(body__icontains=q))
    items = list(items.order_by("-created_at")[:300])

    # الرسائل الجماعية تظهر في «المرسل» مرة واحدة مع عدد المستلمين
    if box == "sent":
        grouped, seen = [], {}
        for m in items:
            key = m.group or f"m{m.id}"
            if key in seen:
                seen[key].recipients.append(people.get(m.recipient_id, {}).get("name", "—"))
                if m.read_at:
                    seen[key].read_count += 1
                continue
            m.recipients = [people.get(m.recipient_id, {}).get("name", "—")]
            m.read_count = 1 if m.read_at else 0
            seen[key] = m
            grouped.append(m)
        items = grouped
    for m in items:
        m.sender_info = people.get(m.sender_id, {"name": "—", "role": ""})

    opened = None
    open_id = request.GET.get("open", "")
    if open_id.isdigit():
        opened = Message.objects.filter(pk=int(open_id)).filter(
            Q(recipient=request.user, recipient_deleted=False) | Q(sender=request.user, sender_deleted=False)
        ).first()
        if opened:
            if opened.recipient_id == request.user.id and not opened.read_at:
                opened.read_at = timezone.now()
                opened.save(update_fields=["read_at"])
            opened.sender_info = people.get(opened.sender_id, {"name": "—", "role": ""})
            if opened.group:
                rec = Message.objects.filter(group=opened.group).values_list("recipient_id", "read_at")
            else:
                rec = [(opened.recipient_id, opened.read_at)]
            opened.recipient_list = [
                {"name": people.get(rid, {}).get("name", "—"), "read": bool(ra)} for rid, ra in rec
            ]

    # المستلمون في نموذج الإرسال
    directory = sorted(
        (p for uid, p in people.items() if uid != request.user.id), key=lambda p: p["order"]
    )
    teams = []
    for tid, name in [(0, "الإدارة والإشراف")] + list(TeamMember.TEAM_CHOICES):
        members = [p for p in directory if (p["team"] or 0) == tid]
        if members:
            teams.append({"id": tid, "name": name, "members": members})

    reply = None
    reply_id = request.GET.get("reply", "")
    if reply_id.isdigit():
        reply = Message.objects.filter(pk=int(reply_id), recipient=request.user).first()
        if reply:
            reply.sender_info = people.get(reply.sender_id, {"name": "—", "role": ""})

    return render(request, "dashboard/mail.html", {
        "team": {"name": "البريد", "scope": "رسائل أعضاء الفرق"},
        "page_title": "البريد",
        "nav_active": "mail",
        "box": box,
        "items": items,
        "opened": opened,
        "q": q,
        "teams": teams,
        "reply": reply,
        "compose": request.GET.get("compose") == "1" or reply is not None,
        "to": request.GET.get("to", ""),
        "inbox_unread": unread_mail(request.user),
    })


@login_required(login_url="/login/")
@require_POST
def mail_action(request):
    if not _allowed(request.user):
        raise PermissionDenied()
    action = request.POST.get("action", "")

    if action == "send":
        people = _people()
        ids = {int(i) for i in request.POST.getlist("to") if i.isdigit() and int(i) in people}
        ids.discard(request.user.id)
        subject = request.POST.get("subject", "").strip()[:200]
        body = request.POST.get("body", "").strip()
        if not ids or not subject or not body:
            messages.error(request, "اختر مستلمًا واحدًا على الأقل، واكتب الموضوع ونص الرسالة.")
            return redirect("/mail/?compose=1")
        upload = request.FILES.get("attachment")
        if upload:
            ext = Path(upload.name).suffix.lower()
            if ext not in ALLOWED_EXT or upload.size > MAX_UPLOAD:
                messages.error(request, "المرفق غير مسموح أو أكبر من 10 ميجابايت.")
                return redirect("/mail/?compose=1")
        reply_to = request.POST.get("reply_to", "")
        reply_to = Message.objects.filter(pk=int(reply_to)).first() if reply_to.isdigit() else None
        group = uuid.uuid4().hex if len(ids) > 1 else ""
        first = None
        for uid in ids:
            msg = Message(
                sender=request.user, recipient_id=uid, group=group,
                subject=subject, body=body, reply_to=reply_to,
            )
            if upload:
                if first is None:
                    msg.attachment = upload
                    msg.attachment_name = Path(upload.name).name[:255]
                else:
                    msg.attachment = first.attachment.name
                    msg.attachment_name = first.attachment_name
            msg.save()
            first = first or msg
        messages.success(request, f"تم إرسال الرسالة إلى {len(ids)} {'عضو' if len(ids) > 2 else 'عضوًا' if len(ids) == 1 else 'عضوين'}.")
        return redirect("/mail/?box=sent")

    msg = get_object_or_404(Message, pk=request.POST.get("message_id"))
    if action == "delete":
        # مدير النظام: صلاحية كاملة، يحذف الرسائل الواردة إليه أيضًا
        if request.user.is_superuser and msg.recipient_id == request.user.id and msg.sender_id != request.user.id:
            Message.objects.filter(pk=msg.pk).update(recipient_deleted=True)
            messages.success(request, "تم حذف الرسالة الواردة.")
            return redirect(f"/mail/?box={request.POST.get('box', 'inbox')}")
        # بقية الأعضاء: الرسائل الواردة لا تُحذف أبدًا (تبقى سجلًا موثقًا)؛ الحذف للمرسَلة فقط
        if msg.sender_id != request.user.id:
            messages.error(request, "لا يمكن حذف الرسائل الواردة.")
            return redirect(f"/mail/?box=inbox&open={msg.pk}")
        if msg.sender_id == request.user.id:
            q = Message.objects.filter(group=msg.group) if msg.group else Message.objects.filter(pk=msg.pk)
            q.filter(sender=request.user).update(sender_deleted=True)
        messages.success(request, "تم حذف الرسالة.")
        return redirect(f"/mail/?box={request.POST.get('box', 'inbox')}")
    if action == "unread" and msg.recipient_id == request.user.id:
        Message.objects.filter(pk=msg.pk).update(read_at=None)
        return redirect("/mail/")
    raise PermissionDenied()


@login_required(login_url="/login/")
def mail_file(request, message_id):
    msg = get_object_or_404(Message, pk=message_id)
    if request.user.id not in (msg.sender_id, msg.recipient_id) or not msg.attachment:
        raise Http404()
    try:
        handle = msg.attachment.open("rb")
    except Exception:
        raise Http404()
    name = msg.attachment_name or Path(msg.attachment.name).name
    inline = Path(name).suffix.lower() in (".pdf", ".png", ".jpg", ".jpeg")
    return FileResponse(handle, as_attachment=not inline, filename=name,
                        content_type=mimetypes.guess_type(name)[0] or "application/octet-stream")
