"""One button (and an automatic twice-a-day run) that brings everything up to date.

Laura opens the app every week or two, not daily. Rather than asking her to
press five buttons in the right order on Data health, this runs every step in
order in the background: Shopify, payouts, shop visitors, Inkthreadable, then
the linking and suggestion steps. Each step is independent: one failing (for
example Inkthreadable being slow) does not stop the rest. Nothing here
overwrites a choice made by hand: confirmed mappings and links are skipped.

Monzo has no API on this plan, so bank rows still come from a CSV upload.
"""

from __future__ import annotations

import logging
import time
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.integrations.models import SyncResource, SyncRun, SyncService, SyncStatus

logger = logging.getLogger(__name__)

REFRESH_EVERY = timedelta(hours=12)
_CHECK_EVERY_SECONDS = 300
_last_check = 0.0


def _steps():
    from apps.analytics.payouts import match_payouts
    from apps.analytics.reconciliation import apply_suggestions as suggest_bank_matches
    from apps.integrations.inkthreadable.sync import relink_supplier_orders, sync_orders as sync_inkthreadable
    from apps.integrations.shopify.analytics import refresh_shop_analytics
    from apps.integrations.shopify.payouts import sync_payouts
    from apps.integrations.shopify.sync import sync_all as sync_shopify
    from apps.supplier.mapping import apply_suggestions as suggest_mappings

    return [
        ("Shopify products and orders", sync_shopify),
        ("Shopify payouts", sync_payouts),
        ("Shop visitors", refresh_shop_analytics),
        ("Inkthreadable orders", sync_inkthreadable),
        ("Link printer orders to Shopify", relink_supplier_orders),
        ("Suggest product mappings", suggest_mappings),
        ("Suggest bank matches", suggest_bank_matches),
        ("Match payouts to the bank", match_payouts),
    ]


def refresh_everything() -> SyncRun:
    from apps.analytics.cache import bump
    from apps.integrations.sync import sync_run

    with sync_run(SyncService.APP, SyncResource.REFRESH) as (run, stats):
        results = {}
        for name, step in _steps():
            stats.seen += 1
            started = time.monotonic()
            try:
                step()
                results[name] = {"ok": True, "seconds": round(time.monotonic() - started, 1)}
                stats.updated += 1
            except Exception as exc:  # noqa: BLE001 - record and carry on with the next step
                logger.exception("refresh step %s failed", name)
                results[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
                stats.failed += 1
            stats.extra["steps"] = results
        bump()
    warm_figures()
    return run


def warm_figures() -> None:
    """Work out the front page and pricing figures now, in the background.

    Otherwise the first person to open a page after an update waits for them.
    """
    from datetime import date

    from apps.analytics.cache import remember
    from apps.analytics.margins import margin_report
    from apps.analytics.overview import build_overview
    from apps.core.periods import requested_range
    from apps.finance.models import BankTransaction

    try:
        earliest = BankTransaction.objects.order_by("occurred_on").values_list("occurred_on", flat=True).first()
        date_range, _preset = requested_range({}, earliest=earliest)
        build_overview(date_range)
        today = date.today()
        remember(("margin_report", today), lambda: margin_report(today=today))
    except Exception:  # noqa: BLE001 - warming is a nicety, never an error
        logger.exception("warming figures after refresh failed")


def last_refresh() -> SyncRun | None:
    return (
        SyncRun.objects.filter(service=SyncService.APP, resource=SyncResource.REFRESH)
        .exclude(status=SyncStatus.RUNNING)
        .order_by("-started_at")
        .first()
    )


def refresh_is_due(now=None) -> bool:
    """True when the last finished update is over 12 hours old.

    An update that was cut short by a restart does not count, so the next
    page view starts it again instead of waiting 12 hours.
    """
    from apps.integrations.jobs import CUT_SHORT, mark_stale_runs

    mark_stale_runs()
    now = now or timezone.now()
    previous = (
        SyncRun.objects.filter(service=SyncService.APP, resource=SyncResource.REFRESH)
        .exclude(status=SyncStatus.RUNNING)
        .exclude(error=CUT_SHORT)
        .order_by("-started_at")
        .first()
    )
    return previous is None or (previous.finished_at or previous.started_at) < now - REFRESH_EVERY


def start_refresh() -> bool:
    from apps.integrations.jobs import start_job

    return start_job("refresh", refresh_everything)


def maybe_auto_refresh() -> bool:
    """Start a background refresh if the last one is over 12 hours old.

    Checked at most every five minutes per server process, so ordinary page
    views pay nothing. Off in DEBUG (local) unless ``AUTO_SYNC`` is set.
    """
    global _last_check
    if not getattr(settings, "AUTO_SYNC", False):
        return False
    if time.monotonic() - _last_check < _CHECK_EVERY_SECONDS:
        return False
    _last_check = time.monotonic()
    try:
        if refresh_is_due():
            return start_refresh()
    except Exception:  # noqa: BLE001 - never break a page over a background refresh
        logger.exception("auto refresh check failed")
    return False
