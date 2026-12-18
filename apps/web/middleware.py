"""Login gate for the hosted app. Local DEBUG stays open so tests keep working."""

from __future__ import annotations

from django.conf import settings
from django.shortcuts import redirect


class RequireLoginMiddleware:
    """Send anonymous users to login when ``REQUIRE_LOGIN`` is on.

    ``/healthz`` stays public so Render can probe the service.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not getattr(settings, "REQUIRE_LOGIN", False):
            return self.get_response(request)
        path = request.path
        if (
            path.startswith("/admin/")
            or path.startswith("/accounts/")
            or path.startswith("/static/")
            or path in {"/healthz", "/healthz/"}
        ):
            return self.get_response(request)
        if not request.user.is_authenticated:
            login = settings.LOGIN_URL
            return redirect(f"{login}?next={path}")
        return self.get_response(request)


class DataChangedMiddleware:
    """After any successful form post, tell the figure cache the data moved.

    Most writes update ``updated_at`` (which the cache already watches), but
    bulk updates and deletes of related rows do not, so this is the safety net.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method in ("GET", "HEAD"):
            from apps.analytics.cache import one_version_per_request

            with one_version_per_request():
                return self.get_response(request)
        response = self.get_response(request)
        if request.method == "POST" and response.status_code < 400:
            from apps.analytics.cache import bump

            try:
                bump()
            except Exception:  # noqa: BLE001 - never fail a request over the cache
                pass
        return response


class AutoRefreshMiddleware:
    """Start the twice-daily background refresh when someone opens a page."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (
            request.method == "GET"
            and response.status_code == 200
            and getattr(request, "user", None) is not None
            and request.user.is_authenticated
            and not request.path.startswith(("/static/", "/admin/", "/healthz"))
        ):
            from apps.integrations.refresh import maybe_auto_refresh

            maybe_auto_refresh()
        return response
