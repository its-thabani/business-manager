"""Shop visitor numbers from Shopify's own analytics (ShopifyQL).

These are the same figures as Shopify admin → Analytics, stored as small
snapshots so pages never wait on Shopify. Each query is saved on its own:
if Shopify rejects one (a renamed field, a missing permission) the others
still refresh and the page says which one is out of date.
"""

from __future__ import annotations

import logging

from django.utils import timezone

from apps.integrations.models import ShopAnalyticsSnapshot, SyncResource, SyncRun, SyncService
from apps.integrations.shopify.client import ShopifyClient
from apps.integrations.sync import sync_run

logger = logging.getLogger(__name__)

SHOPIFYQL = """
query ShopifyQL($q: String!) {
  shopifyqlQuery(query: $q) {
    tableData { columns { name dataType displayName } rows }
    parseErrors
  }
}
"""

QUERIES: dict[str, str] = {
    "summary_30d": (
        "FROM sessions SHOW sessions, conversion_rate, sessions_with_cart_additions, "
        "sessions_that_reached_checkout, sessions_that_completed_checkout "
        "SINCE -30d UNTIL today COMPARE TO previous_period"
    ),
    "sessions_monthly": "FROM sessions SHOW sessions, conversion_rate GROUP BY month SINCE -12m UNTIL today ORDER BY month",
    "landing_pages": (
        "FROM sessions SHOW sessions, conversion_rate GROUP BY landing_page_path "
        "SINCE -30d UNTIL today ORDER BY sessions DESC LIMIT 12"
    ),
    "referrers": (
        "FROM sessions SHOW sessions, conversion_rate GROUP BY referrer_source "
        "SINCE -30d UNTIL today ORDER BY sessions DESC"
    ),
    "devices": (
        "FROM sessions SHOW sessions, conversion_rate GROUP BY session_device_type "
        "SINCE -30d UNTIL today ORDER BY sessions DESC"
    ),
}


class ShopifyQLError(Exception):
    pass


def run_shopifyql(client: ShopifyClient, query: str) -> dict:
    result = client.graphql(SHOPIFYQL, {"q": query})["shopifyqlQuery"] or {}
    if errors := result.get("parseErrors"):
        raise ShopifyQLError("; ".join(str(e) for e in errors)[:400])
    table = result.get("tableData") or {}
    return {"columns": table.get("columns") or [], "rows": table.get("rows") or []}


def refresh_shop_analytics(client: ShopifyClient | None = None) -> SyncRun:
    client = client or ShopifyClient()
    with sync_run(SyncService.SHOPIFY, SyncResource.ANALYTICS) as (run, stats):
        for key, query in QUERIES.items():
            stats.seen += 1
            snapshot, created = ShopAnalyticsSnapshot.objects.get_or_create(key=key)
            try:
                snapshot.data = run_shopifyql(client, query)
                snapshot.fetched_at = timezone.now()
                snapshot.error = ""
                stats.mark(created)
            except Exception as exc:  # noqa: BLE001 - keep the last good copy, record why
                logger.warning("shopify analytics %s failed: %s", key, exc)
                snapshot.error = f"{type(exc).__name__}: {exc}"[:500]
                stats.failed += 1
            snapshot.save()
    return run
