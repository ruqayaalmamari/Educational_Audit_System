
from django.shortcuts import redirect
from django.urls import reverse
from django.core.exceptions import PermissionDenied
from members.models import MemberAccess


class ForcePasswordChangeMiddleware:

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):

        if (
            request.user.is_authenticated
            and not request.user.is_superuser
        ):
            access = MemberAccess.objects.filter(
                user=request.user
            ).first()

            if access is None:
                raise PermissionDenied(
                    "لا توجد صلاحية عضو مرتبطة بهذا الحساب"
                )

            confirm_path = reverse("confirm_credentials")
            change_path = reverse("change_password")
            logout_path = reverse("logout")

            allowed_paths = (
                confirm_path,
                change_path,
                logout_path,
            )

            if not access.credentials_delivered:
                if request.path not in (
                    confirm_path,
                    logout_path,
                ):
                    return redirect(confirm_path)

            elif access.must_change_password:
                if request.path not in (
                    change_path,
                    logout_path,
                ):
                    return redirect(change_path)

        return self.get_response(request)
