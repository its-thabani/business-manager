"""Shopify Payments payouts: exactly what Shopify sent to the bank, and which orders it covered.

Payouts replace the old guesswork of adding up a day's sales minus estimated
fees and hoping a Stripe deposit matched. Shopify reports each payout's net
amount, its fees and the orders inside it, so linking it to the Monzo deposit
is a matter of finding the same amount on (about) the same day.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from decimal import Decimal

from django.utils import timezone

from apps.core.money import ZERO, quantise
from apps.integrations.models import SyncResource, SyncRun, SyncService
from apps.integrations.parsing import money, parse_datetime
from apps.integrations.shopify.client import ShopifyClient
from apps.integrations.sync import sync_run
from apps.sales.models import PayoutStatus, ShopifyPayout

logger = logging.getLogger(__name__)

PAYOUTS_QUERY = """
query Payouts($first: Int!, $after: String) {
  shopifyPaymentsAccount {
    payouts(first: $first, after: $after, reverse: true) {
      pageInfo { hasNextPage endCursor }
      edges {
        node {
          id
          legacyResourceId
          issuedAt
          status
          net { amount currencyCode }
          summary {
            chargesGross { amount }
            chargesFee { amount }
            refundsFeeGross { amount }
            refundsFee { amount }
            adjustmentsGross { amount }
            adjustmentsFee { amount }
            reservedFundsGross { amount }
            retriedPayoutsGross { amount }
          }
        }
      }
    }
  }
}
"""

BALANCE_QUERY = """
query Balance($first: Int!, $after: String) {
  shopifyPaymentsAccount {
    balanceTransactions(first: $first, after: $after, reverse: true) {
      pageInfo { hasNextPage endCursor }
      edges {
        node {
          type
          test
          associatedPayout { id }
          associatedOrder { id name }
        }
      }
    }
  }
}
"""

_STATUS = {choice.value: choice.value for choice in PayoutStatus}


def _amount(summary: dict, key: str) -> Decimal:
    return money((summary or {}).get(key)) or ZERO


def upsert_payout(node: dict, *, order_names: list[str] | None = None) -> tuple[ShopifyPayout, bool]:
    summary = node.get("summary") or {}
    issued = parse_datetime(node.get("issuedAt"))
    fees = _amount(summary, "chargesFee") + _amount(summary, "refundsFee") + _amount(summary, "adjustmentsFee")
    adjustments = (
        _amount(summary, "adjustmentsGross")
        + _amount(summary, "reservedFundsGross")
        + _amount(summary, "retriedPayoutsGross")
    )
    defaults = {
        # Shopify issues payouts as UTC midnight of the payout date; the
        # calendar day is what matters, not the London-time conversion.
        "issued_on": issued.date() if issued else timezone.localdate(),
        "status": _STATUS.get(str(node.get("status") or "").lower(), PayoutStatus.UNKNOWN),
        "currency": ((node.get("net") or {}).get("currencyCode")) or "GBP",
        "net": money(node.get("net")) or ZERO,
        "gross_sales": _amount(summary, "chargesGross"),
        "refunds": abs(_amount(summary, "refundsFeeGross")),
        "adjustments": quantise(adjustments),
        "fees": quantise(abs(fees)),
        "raw": node,
        "last_synced_at": timezone.now(),
    }
    if order_names is not None:
        defaults["order_names"] = order_names
    return ShopifyPayout.objects.update_or_create(shopify_id=node["id"], defaults=defaults)


def payout_orders(client: ShopifyClient) -> dict[str, list[str]]:
    """Order names grouped by the payout that paid them out."""
    grouped: dict[str, list[str]] = defaultdict(list)
    for node in client.paginate(BALANCE_QUERY, connection="shopifyPaymentsAccount.balanceTransactions", page_size=100):
        if node.get("test"):
            continue
        payout = (node.get("associatedPayout") or {}).get("id")
        order = (node.get("associatedOrder") or {}).get("name")
        if payout and order and order not in grouped[payout]:
            grouped[payout].append(order)
    return grouped


def sync_payouts(client: ShopifyClient | None = None) -> SyncRun:
    """Pull every payout (there are a few hundred at most), then match them to the bank."""
    from apps.analytics.payouts import match_payouts

    client = client or ShopifyClient()
    with sync_run(SyncService.SHOPIFY, SyncResource.PAYOUTS) as (run, stats):
        try:
            orders = payout_orders(client)
        except Exception as exc:  # noqa: BLE001 - payouts still useful without order lists
            logger.warning("shopify: could not read payout transactions: %s", exc)
            orders = None
        for node in client.paginate(PAYOUTS_QUERY, connection="shopifyPaymentsAccount.payouts", page_size=50):
            stats.seen += 1
            try:
                names = orders.get(node["id"], []) if orders is not None else None
                _, created = upsert_payout(node, order_names=names)
                stats.mark(created)
            except Exception:
                stats.failed += 1
                logger.exception("shopify: failed to persist payout %s", node.get("id"))
        stats.extra["matched"] = match_payouts()
    return run

