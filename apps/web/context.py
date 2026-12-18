"""Template context shared by every page."""

from __future__ import annotations

from apps.core.periods import PRESETS, parse_iso_date
from apps.web import navigation


def range_query(request):
    """Preserve the current date window on in-page links."""
    start = parse_iso_date(request.GET.get("start"))
    end = parse_iso_date(request.GET.get("end"))
    if start and end:
        query = f"start={start.isoformat()}&end={end.isoformat()}"
    else:
        preset = request.GET.get("range", "ytd")
        if preset not in PRESETS:
            preset = "ytd"
        query = f"range={preset}"
    return {"range_query": query}


def app_shell(request):
    """Sidebar, tabs and the "updating…" banner. Two tiny queries per page."""
    if request.path.startswith(("/admin/", "/static/")):
        return {}
    context = {
        "nav_sections": navigation.SECTIONS,
        "nav_titles": navigation.TITLES,
        "nav_tabs_map": navigation.TABS,
        "nav_parent": navigation.PARENT,
        "ranged_tabs": navigation.RANGED_TABS,
    }
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        from django.conf import settings

        if getattr(settings, "REQUIRE_LOGIN", False):
            return context
    try:
        from apps.integrations.models import SyncResource, SyncRun, SyncService, SyncStatus

        context["refresh_running"] = SyncRun.objects.filter(
            service=SyncService.APP, resource=SyncResource.REFRESH, status=SyncStatus.RUNNING
        ).exists()
        latest = (
            SyncRun.objects.filter(status__in=[SyncStatus.SUCCESS, SyncStatus.PARTIAL])
            .exclude(finished_at__isnull=True)
            .order_by("-finished_at")
            .values_list("finished_at", flat=True)
            .first()
        )
        context["data_updated_at"] = latest
    except Exception:  # noqa: BLE001 - the shell must render even mid-migration
        pass
    return context
