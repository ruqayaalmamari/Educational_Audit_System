"""
لوحة النقاش: منتدى مصغّر لأعضاء الفرق.

- قناة «عام» لجميع الأعضاء، وقناة «فريقي» لأعضاء كل فريق.
- أنواع المنشورات: تنبيه، تعميم (مثبت)، استفسار، ملاحظة.
- ردود متسلسلة، و«تم الاطلاع» على التنبيهات والتعاميم مع متابعة من اطّلع.
- مرفقات اختيارية، وإرسال التنبيهات والتعاميم بالبريد عند الطلب.
"""

import mimetypes
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, F, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from members.models import MemberAccess, TeamMember

from .models import ForumPost, ForumRead

TEAM_NAMES = dict(TeamMember.TEAM_CHOICES)
ALLOWED_EXT = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".png", ".jpg", ".jpeg", ".txt", ".zip"}
MAX_UPLOAD = 10 * 1024 * 1024
ACK_KINDS = ("alert", "circular")


# ------------------------------------------------------------------
# العضو وصلاحياته
# ------------------------------------------------------------------
class Viewer:
    def __init__(self, user):
        self.user = user
        self.member = None
        if user.is_authenticated and not user.is_superuser:
            access = MemberAccess.objects.select_related("member").filter(user=user).first()
            self.member = access.member if access else None

    @property
    def is_admin(self):
        return self.user.is_superuser

    @property
    def role(self):
        return self.member.role if self.member else ""

    @property
    def team(self):
        return self.member.team if self.member else None

    @property
    def sees_all_teams(self):
        return self.is_admin or self.role == "supervisor"

    @property
    def allowed(self):
        return self.is_admin or self.member is not None

    def display(self):
        if self.is_admin:
            return "مدير النظام", "مدير النظام"
        m = self.member
        role = m.get_role_display()
        if m.team and m.role != "supervisor":
            role += " · " + TEAM_NAMES.get(m.team, "")
        return m.name, role

    def can_view(self, post):
        if post.channel == "general":
            return True
        return self.sees_all_teams or post.team == self.team

    def can_post_to(self, channel, team):
        if channel == "general":
            return True
        return self.sees_all_teams or team == self.team

    @property
    def can_announce(self):
        """التنبيه والتعميم: رئيس الفريق والمقرر والمشرف العام ومدير النظام (لا الفاحصون)."""
        return self.is_admin or self.role in ("supervisor", "leader", "secretary")

    def can_moderate(self, channel, team):
        """التثبيت والتعميم والتنبيه."""
        if self.is_admin or self.role == "supervisor":
            return True
        if channel == "team" and team == self.team and self.role in ("leader", "secretary"):
            return True
        return False

    def visible_q(self):
        if self.sees_all_teams:
            return Q()
        return Q(channel="general") | Q(channel="team", team=self.team)


def _audience_users(post):
    """المستهدفون بالمنشور (لمتابعة «تم الاطلاع» والبريد)."""
    accesses = MemberAccess.objects.select_related("user", "member").filter(user__is_active=True)
    if post.channel == "team":
        accesses = accesses.filter(Q(member__team=post.team) | Q(member__role="supervisor"))
    return [a for a in accesses if a.user_id != post.author_id]


def unread_count(user):
    """عدد المنشورات الجديدة أو التي فيها ردود جديدة لم يقرأها المستخدم."""
    viewer = Viewer(user)
    if not viewer.allowed:
        return 0
    posts = ForumPost.objects.filter(parent__isnull=True).filter(viewer.visible_q()).exclude(author=user)
    reads = dict(ForumRead.objects.filter(user=user).values_list("post_id", "read_at"))
    count = 0
    for pid, activity in posts.values_list("id", "last_activity"):
        seen = reads.get(pid)
        if seen is None or (activity and activity > seen):
            count += 1
    return count


def notice_counts(user):
    """عدد التنبيهات والتعاميم التي لم يفتحها المستخدم بعد،
    وعدد بقية المنشورات الجديدة أو ذات الردود الجديدة غير المقروءة."""
    viewer = Viewer(user)
    result = {"alerts": 0, "circulars": 0, "others": 0}
    if not viewer.allowed:
        return result
    posts = ForumPost.objects.filter(parent__isnull=True).filter(viewer.visible_q()).exclude(author=user)
    reads = {
        pid: (read_at, ack)
        for pid, read_at, ack in ForumRead.objects.filter(user=user).values_list("post_id", "read_at", "acknowledged_at")
    }
    for pid, kind, activity in posts.values_list("id", "kind", "last_activity"):
        read_at, ack = reads.get(pid, (None, None))
        if kind == "alert" and read_at is None:
            result["alerts"] += 1
        elif kind == "circular" and read_at is None:
            result["circulars"] += 1
        elif kind not in ACK_KINDS and (read_at is None or (activity and activity > read_at)):
            result["others"] += 1
    return result


def latest_notices(user, limit=3):
    viewer = Viewer(user)
    if not viewer.allowed:
        return []
    return list(
        ForumPost.objects.filter(parent__isnull=True, kind__in=ACK_KINDS)
        .filter(viewer.visible_q())
        .order_by("-created_at")[:limit]
    )


# ------------------------------------------------------------------
# الصفحة
# ------------------------------------------------------------------
@login_required(login_url="/login/")
def forum(request):
    viewer = Viewer(request.user)
    if not viewer.allowed:
        raise PermissionDenied("لوحة النقاش لأعضاء الفرق فقط")

    ch = request.GET.get("ch", "general")
    team = None
    if ch == "team":
        team_param = request.GET.get("team", "")
        if viewer.sees_all_teams:
            team = int(team_param) if team_param.isdigit() and int(team_param) in TEAM_NAMES else 1
        else:
            team = viewer.team
            if not team:
                ch = "general"
    else:
        ch = "general"

    ForumPost.objects.filter(parent__isnull=True, pinned=True).exclude(kind__in=ACK_KINDS).update(pinned=False)
    posts = ForumPost.objects.filter(parent__isnull=True, channel=ch)
    if ch == "team":
        posts = posts.filter(team=team)

    kind = request.GET.get("kind", "")
    if kind in dict(ForumPost.KIND_CHOICES):
        posts = posts.filter(kind=kind)
    q = request.GET.get("q", "").strip()
    if q:
        posts = posts.filter(
            Q(title__icontains=q) | Q(body__icontains=q) | Q(author_name__icontains=q)
            | Q(replies__body__icontains=q)
        ).distinct()

    posts = list(
        posts.select_related("author")
        .prefetch_related("replies")
        .annotate(views=Count("reads", filter=~Q(reads__user_id=F("author_id")), distinct=True))
        .order_by("-pinned", "-last_activity", "-id")[:200]
    )

    reads = {r.post_id: r for r in ForumRead.objects.filter(user=request.user, post__in=posts)}
    now = timezone.now()
    for post in posts:
        read = reads.get(post.id)
        post.is_new = post.author_id != request.user.id and (
            read is None or (post.last_activity and post.last_activity > read.read_at)
        )
        post.my_ack = bool(read and read.acknowledged_at)
        # تنبيه لم يفتحه العضو بعد: يضيء ملصقه
        post.alert_unread = post.kind == "alert" and post.author_id != request.user.id and read is None
        post.can_edit = post.author_id == request.user.id or viewer.is_admin
        post.can_pin = post.kind in ACK_KINDS and viewer.can_moderate(post.channel, post.team)
        post.reply_list = sorted(post.replies.all(), key=lambda r: r.created_at)
        for reply in post.reply_list:
            reply.can_edit = reply.author_id == request.user.id or viewer.is_admin
        if post.kind in ACK_KINDS and (post.author_id == request.user.id or viewer.is_admin or post.can_pin):
            audience = _audience_users(post)
            # من فتح المنشور (اطّلع عليه)
            acked = dict(
                ForumRead.objects.filter(post=post).values_list("user_id", "read_at")
            )
            post.ack_audience = len(audience)
            post.ack_done = [a.member.name for a in audience if a.user_id in acked]
            post.ack_missing = [a.member.name for a in audience if a.user_id not in acked]

    channels = [{"key": "general", "team": None, "label": "💬 عام", "active": ch == "general"}]
    if viewer.sees_all_teams:
        for tid, name in TeamMember.TEAM_CHOICES:
            channels.append({"key": "team", "team": tid, "label": f"👥 {name}", "active": ch == "team" and team == tid})
    elif viewer.team:
        channels.append({"key": "team", "team": viewer.team, "label": "👥 فريقي", "active": ch == "team"})

    title = "عام" if ch == "general" else TEAM_NAMES.get(team, "")
    return render(request, "dashboard/forum.html", {
        "team": {"name": "لوحة النقاش", "scope": "تنبيهات وملاحظات أعضاء الفرق"},
        "page_title": "لوحة النقاش",
        "nav_active": "forum",
        "posts": posts,
        "channels": channels,
        "ch": ch,
        "ch_team": team,
        "ch_title": title,
        "kind": kind,
        "q": q,
        "kinds": ForumPost.KIND_CHOICES,
        "can_announce": viewer.can_announce,
        "can_moderate": viewer.can_moderate(ch, team),
        "query": request.GET.urlencode(),
    })


# ------------------------------------------------------------------
# الإجراءات
# ------------------------------------------------------------------
def _save_attachment(post, upload):
    if not upload:
        return None
    ext = Path(upload.name).suffix.lower()
    if ext not in ALLOWED_EXT:
        return "نوع المرفق غير مسموح. المسموح: PDF وWord وExcel وPowerPoint والصور."
    if upload.size > MAX_UPLOAD:
        return "حجم المرفق أكبر من 10 ميجابايت."
    post.attachment = upload
    post.attachment_name = Path(upload.name).name[:255]
    return None


def _send_email(request, post):
    from django.core.mail import send_mail
    from django.urls import reverse

    emails = sorted({a.user.email for a in _audience_users(post) if a.user.email})
    if not emails:
        return 0
    link = request.build_absolute_uri(reverse("forum")) + (
        f"?ch=team&team={post.team}" if post.channel == "team" else ""
    )
    subject = f"[{post.get_kind_display()}] {post.title or 'لوحة النقاش'}"
    body = f"{post.author_name} ({post.author_role}):\n\n{post.body}\n\nللاطلاع والرد: {link}"
    sent = 0
    for email in emails:
        try:
            sent += send_mail(subject, body, None, [email], fail_silently=True) or 0
        except Exception:
            pass
    return sent


@login_required(login_url="/login/")
@require_POST
def forum_action(request):
    viewer = Viewer(request.user)
    if not viewer.allowed:
        raise PermissionDenied()
    action = request.POST.get("action", "")
    back = request.POST.get("next", "")
    if not back.startswith("/") or back.startswith("//"):
        back = "/forum/"
    now = timezone.now()

    if action == "create":
        ch = request.POST.get("channel", "general")
        team = request.POST.get("team", "")
        team = int(team) if ch == "team" and team.isdigit() else None
        if ch == "team" and team is None:
            team = viewer.team
        if ch not in ("general", "team") or not viewer.can_post_to(ch, team):
            raise PermissionDenied()
        kind = request.POST.get("kind", "note")
        if kind not in dict(ForumPost.KIND_CHOICES):
            kind = "note"
        if kind in ACK_KINDS and not viewer.can_announce:
            messages.error(request, "التنبيه والتعميم متاحان لرئيس الفريق والمقرر والمشرف العام فقط.")
            return redirect(back)
        body = request.POST.get("body", "").strip()
        if not body:
            messages.error(request, "اكتب نص المنشور.")
            return redirect(back)
        name, role = viewer.display()
        post = ForumPost(
            channel=ch, team=team, kind=kind,
            title=request.POST.get("title", "").strip()[:200],
            body=body, author=request.user, author_name=name, author_role=role,
            pinned=(kind in ACK_KINDS), last_activity=now,
        )
        error = _save_attachment(post, request.FILES.get("attachment"))
        if error:
            messages.error(request, error)
            return redirect(back)
        post.save()
        if kind in ACK_KINDS and request.POST.get("email") and viewer.can_moderate(ch, team):
            sent = _send_email(request, post)
            ForumPost.objects.filter(pk=post.pk).update(emailed=bool(sent))
            messages.success(request, f"تم النشر وإرسال البريد إلى {sent} عضو." if sent else "تم النشر (لم يُرسل بريد: لا توجد عناوين بريد أو البريد غير مُعدّ).")
        else:
            messages.success(request, "تم النشر.")
        return redirect(back)

    post = get_object_or_404(ForumPost, pk=request.POST.get("post_id"))
    root = post.parent or post
    if not viewer.can_view(root):
        raise PermissionDenied()

    if action == "reply":
        body = request.POST.get("body", "").strip()
        if body:
            name, role = viewer.display()
            reply = ForumPost(
                channel=root.channel, team=root.team, kind="note", body=body,
                author=request.user, author_name=name, author_role=role,
                parent=root, last_activity=now,
            )
            error = _save_attachment(reply, request.FILES.get("attachment"))
            if error:
                messages.error(request, error)
                return redirect(back)
            reply.save()
            ForumPost.objects.filter(pk=root.pk).update(last_activity=now)
            ForumRead.objects.update_or_create(user=request.user, post=root, defaults={"read_at": now})
        return redirect(back + f"#post-{root.pk}")

    if action == "open":
        # فتح المنشور (الضغط على عنوانه) يعلّمه مقروءًا
        ForumRead.objects.update_or_create(user=request.user, post=root, defaults={"read_at": now})
        from django.http import JsonResponse

        return JsonResponse({"ok": True})

    if action == "ack":
        read, _ = ForumRead.objects.get_or_create(user=request.user, post=root, defaults={"read_at": now})
        read.acknowledged_at = now
        read.read_at = now
        read.save()
        return redirect(back + f"#post-{root.pk}")

    if action == "pin":
        if root.kind not in ACK_KINDS:
            messages.error(request, "التثبيت للتنبيهات والتعاميم فقط.")
            return redirect(back + f"#post-{root.pk}")
        if not viewer.can_moderate(root.channel, root.team):
            raise PermissionDenied()
        ForumPost.objects.filter(pk=root.pk).update(pinned=not root.pinned)
        return redirect(back)

    if action in ("edit", "delete"):
        if not (post.author_id == request.user.id or viewer.is_admin):
            raise PermissionDenied()
        if action == "delete":
            post.delete()
            messages.success(request, "تم حذف المنشور.")
            return redirect(back)
        body = request.POST.get("body", "").strip()
        if body:
            post.body = body
            if post.parent_id is None:
                post.title = request.POST.get("title", post.title).strip()[:200]
            post.edited = True
            post.save()
            messages.success(request, "تم حفظ التعديل.")
        return redirect(back + f"#post-{root.pk}")

    messages.error(request, "إجراء غير معروف.")
    return redirect(back)


@login_required(login_url="/login/")
def forum_file(request, post_id):
    viewer = Viewer(request.user)
    post = get_object_or_404(ForumPost, pk=post_id)
    root = post.parent or post
    if not viewer.allowed or not viewer.can_view(root) or not post.attachment:
        raise Http404()
    try:
        handle = post.attachment.open("rb")
    except Exception:
        raise Http404()
    name = post.attachment_name or Path(post.attachment.name).name
    inline = Path(name).suffix.lower() in (".pdf", ".png", ".jpg", ".jpeg")
    content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return FileResponse(handle, as_attachment=not inline, filename=name, content_type=content_type)
