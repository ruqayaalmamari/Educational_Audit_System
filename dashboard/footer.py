"""
شريط سفلي صغير في جميع صفحات الموقع: للاستفسار والمساعدة مراسلة مدير النظام
عبر البريد الداخلي. يُضاف تلقائيًا قبل </body> في كل صفحة HTML.
"""

import time

from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from django.utils import timezone

FORUM_GLOW_SECONDS = 10


@receiver(user_logged_in, dispatch_uid="forum_glow_login_time")
def _remember_login_time(sender, request, user, **kwargs):
    """وقت دخول العضو: تتوقف إضاءة شارات «النقاش» بعد 10 ثوانٍ منه."""
    try:
        request.session["login_at"] = time.time()
    except Exception:
        pass


def _glow_script(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return ""
    session = request.session
    login_at = session.get("login_at")
    if not login_at:
        login_at = time.time()
        session["login_at"] = login_at
    remaining = int(max(0, FORUM_GLOW_SECONDS - (time.time() - float(login_at))) * 1000)
    return (
        "<style>html.no-forum-glow nav .nav-forum .forum-badge{animation:none !important;}</style>"
        "<script>(function(){var r=" + str(remaining) + ";function s(){document.documentElement.classList.add('no-forum-glow');}"
        "if(r<=0){s();}else{setTimeout(s,r);}})();</script>"
    )

SKIP_PREFIXES = ("/admin/", "/static/", "/media/")
SKIP_PARTS = ("/print/", "/export/", "/file/", "/download/", "/image/")

_admin_id_cache = {"id": None, "at": None}


def _admin_id():
    now = timezone.now()
    cached = _admin_id_cache
    if cached["at"] and (now - cached["at"]).seconds < 600:
        return cached["id"]
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.filter(is_superuser=True, is_active=True).order_by("id").first()
    cached["id"], cached["at"] = (user.id if user else None), now
    return cached["id"]


def _footer_html(request):
    year = timezone.localdate().year
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated and not user.is_superuser:
        admin_id = _admin_id()
        link = (
            f'<a href="/mail/?compose=1&amp;to={admin_id}" class="sf-btn">✉️ راسل مدير النظام</a>'
            if admin_id else ""
        )
        help_text = "للاستفسار أو المساعدة أو الإبلاغ عن مشكلة، تواصل مع مدير النظام عبر البريد في الموقع."
    elif user is not None and user.is_authenticated:
        link = '<a href="/mail/" class="sf-btn">✉️ البريد</a>'
        help_text = "تصلك استفسارات الأعضاء وطلبات المساعدة في البريد الداخلي."
    else:
        link = ""
        help_text = "للاستفسار أو المساعدة في الدخول، تواصل مع مدير النظام."

    return f'''
<footer class="site-footer" dir="rtl">
    <div class="sf-inner">
        <span class="sf-help">💬 {help_text}</span>
        {link}
        <span class="sf-copy">قسم الدراسات التطويرية للتقويم التربوي · وزارة التعليم © {year}</span>
    </div>
</footer>
<style>
    .site-footer {{ margin: 36px 0 0; padding: 0 16px 16px; font-family: Calibri, "Segoe UI", Arial, sans-serif; }}
    .site-footer .sf-inner {{ max-width: 1200px; margin: 0 auto; display: flex; flex-wrap: wrap; align-items: center; gap: 8px 14px;
        background: rgba(255,255,255,.88); border: 1px solid #e3edf3; border-radius: 14px; padding: 9px 16px;
        box-shadow: 0 4px 14px rgba(10,39,64,.06); font-size: 13px; color: #475569; }}
    .site-footer .sf-help {{ flex: 1; min-width: 220px; }}
    .site-footer .sf-btn {{ display: inline-flex; align-items: center; gap: 4px; padding: 6px 14px; border-radius: 999px;
        background: #14b8cc; color: #fff !important; font-weight: bold; text-decoration: none; white-space: nowrap; }}
    .site-footer .sf-btn:hover {{ background: #0a9fb3; }}
    .site-footer .sf-copy {{ font-size: 12px; color: #94a3b8; white-space: nowrap; }}
    @media print {{ .site-footer {{ display: none !important; }} }}
</style>
<script src="/static/js/mobile_preview.js?v=1"></script>
'''


class SiteFooterMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        try:
            path = request.path
            if path.startswith(SKIP_PREFIXES) or any(part in path for part in SKIP_PARTS):
                return response
            if getattr(response, "streaming", False) or response.status_code != 200:
                return response
            if "text/html" not in response.get("Content-Type", ""):
                return response
            if request.headers.get("X-Requested-With") == "fetch":
                return response
            content = response.content.decode(response.charset or "utf-8")
            index = content.lower().rfind("</body>")
            if index == -1 or 'class="site-footer"' in content:
                return response
            content = content[:index] + _footer_html(request) + _glow_script(request) + content[index:]
            response.content = content.encode(response.charset or "utf-8")
            if response.has_header("Content-Length"):
                response["Content-Length"] = str(len(response.content))
        except Exception:
            pass
        return response
