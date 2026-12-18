"""Link Shopify payouts to the Monzo deposits they became, and report the gaps.

A payout states its exact net amount, so a match needs the same amount
(to the penny) arriving between one day before and five days after Shopify
issued it. A unique fit is linked automatically. Anything ambiguous or
missing is listed for a person, who can pick the deposit by hand. A link
chosen by hand is never replaced automatically.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum

from apps.analytics.reconciliation import is_payout
from apps.core.constants import SHOPIFY_LAUNCH_DATE
from apps.core.money import ZERO, quantise
from apps.core.periods import DateRange
from apps.finance.models import BankTransaction
from apps.sales.models import PayoutStatus, ShopifyPayout

EARLY_DAYS = 1
LATE_DAYS = 5
NEARBY_DAYS = 10


def _deposits(start=None, end=None) -> list[BankTransaction]:
    rows = BankTransaction.objects.filter(amount__gt=0, occurred_on__gte=SHOPIFY_LAUNCH_DATE).select_related("category")
    if start is not None:
        rows = rows.filter(occurred_on__gte=start)
    if end is not None:
        rows = rows.filter(occurred_on__lte=end)
    return [row for row in rows.order_by("occurred_on", "pk") if is_payout(row)]


def candidates_for(payout: ShopifyPayout, deposits: list[BankTransaction], taken: set[int]) -> list[BankTransaction]:
    lo = payout.issued_on - timedelta(days=EARLY_DAYS)
    hi = payout.issued_on + timedelta(days=LATE_DAYS)
    return [
        row
        for row in deposits
        if row.pk not in taken and lo <= row.occurred_on <= hi and quantise(row.amount) == quantise(payout.net)
    ]


def match_payouts() -> dict[str, int]:
    """Link every payout that has exactly one deposit of the same amount nearby."""
    deposits = _deposits()
    taken = set(
        ShopifyPayout.objects.filter(bank_transaction__isnull=False).values_list("bank_transaction_id", flat=True)
    )
    linked = ambiguous = missing = 0
    pending = ShopifyPayout.objects.filter(bank_transaction__isnull=True, status=PayoutStatus.PAID, net__gt=0)
    for payout in pending.order_by("issued_on", "pk"):
        found = candidates_for(payout, deposits, taken)
        if len(found) > 1:
            # Same amount twice in the window: prefer the one nearest the issue date if it is unique.
            found.sort(key=lambda row: abs((row.occurred_on - payout.issued_on).days))
            if abs((found[0].occurred_on - payout.issued_on).days) == abs((found[1].occurred_on - payout.issued_on).days):
                ambiguous += 1
                continue
            found = found[:1]
        if not found:
            missing += 1
            continue
        payout.bank_transaction = found[0]
        payout.matched_by = "auto"
        payout.save(update_fields=["bank_transaction", "matched_by", "updated_at"])
        taken.add(found[0].pk)
        linked += 1
    return {"linked": linked, "ambiguous": ambiguous, "unmatched": missing}


def link_by_hand(payout: ShopifyPayout, deposit: BankTransaction | None) -> None:
    if deposit is not None:
        ShopifyPayout.objects.filter(bank_transaction=deposit).exclude(pk=payout.pk).update(
            bank_transaction=None, matched_by=""
        )
    payout.bank_transaction = deposit
    payout.matched_by = "manual" if deposit is not None else ""
    payout.save(update_fields=["bank_transaction", "matched_by", "updated_at"])


def nearby_deposits(payout: ShopifyPayout) -> list[BankTransaction]:
    """Deposits a person might mean, closest amount first, for the pick-by-hand list."""
    rows = _deposits(payout.issued_on - timedelta(days=NEARBY_DAYS), payout.issued_on + timedelta(days=NEARBY_DAYS))
    taken = set(
        ShopifyPayout.objects.exclude(pk=payout.pk)
        .filter(bank_transaction__isnull=False)
        .values_list("bank_transaction_id", flat=True)
    )
    rows = [row for row in rows if row.pk not in taken]
    return sorted(rows, key=lambda row: (abs(row.amount - payout.net), abs((row.occurred_on - payout.issued_on).days)))[:8]


@dataclass
class PayoutReport:
    date_range: DateRange
    payouts: list[ShopifyPayout] = field(default_factory=list)
    paid_out: Decimal = ZERO
    landed: Decimal = ZERO
    fees: Decimal = ZERO
    gross_sales: Decimal = ZERO
    refunds: Decimal = ZERO
    in_transit: Decimal = ZERO
    in_transit_count: int = 0
    matched_count: int = 0
    unmatched: list[ShopifyPayout] = field(default_factory=list)
    orphan_deposits: list[BankTransaction] = field(default_factory=list)
    months: list[dict] = field(default_factory=list)
    has_payouts: bool = False

    @property
    def needs_a_look(self) -> int:
        return len(self.unmatched) + len(self.orphan_deposits)

    @property
    def fee_rate_pct(self) -> Decimal | None:
        if not self.gross_sales:
            return None
        return quantise(self.fees / self.gross_sales * 100)


def payout_report(date_range: DateRange) -> PayoutReport:
    report = PayoutReport(date_range=date_range, has_payouts=ShopifyPayout.objects.exists())
    payouts = list(
        ShopifyPayout.objects.filter(issued_on__gte=date_range.start, issued_on__lte=date_range.end)
        .select_related("bank_transaction")
        .order_by("-issued_on", "-pk")
    )
    report.payouts = payouts
    for payout in payouts:
        if payout.status in (PayoutStatus.SCHEDULED, PayoutStatus.IN_TRANSIT):
            report.in_transit += payout.net
            report.in_transit_count += 1
            continue
        if payout.status != PayoutStatus.PAID:
            continue
        report.paid_out += payout.net
        report.fees += payout.fees
        report.gross_sales += payout.gross_sales
        report.refunds += payout.refunds
        if payout.bank_transaction_id:
            report.matched_count += 1
            report.landed += payout.bank_transaction.amount
        elif payout.net > 0:
            report.unmatched.append(payout)

    linked_ids = set(
        ShopifyPayout.objects.filter(bank_transaction__isnull=False).values_list("bank_transaction_id", flat=True)
    )
    first_payout = ShopifyPayout.objects.order_by("issued_on").values_list("issued_on", flat=True).first()
    if first_payout:
        start = max(date_range.start, first_payout)
        if start <= date_range.end:
            report.orphan_deposits = [
                row for row in _deposits(start, date_range.end) if row.pk not in linked_ids
            ]

    for month in date_range.months():
        in_month = [p for p in payouts if month.contains(p.issued_on) and p.status == PayoutStatus.PAID]
        report.months.append(
            {
                "label": month.label,
                "paid_out": quantise(sum((p.net for p in in_month), ZERO)),
                "fees": quantise(sum((p.fees for p in in_month), ZERO)),
            }
        )
    for name in ("paid_out", "landed", "fees", "gross_sales", "refunds", "in_transit"):
        setattr(report, name, quantise(getattr(report, name)))
    return report


def payout_fee_total(date_range: DateRange) -> Decimal:
    total = ShopifyPayout.objects.filter(
        issued_on__gte=date_range.start, issued_on__lte=date_range.end, status=PayoutStatus.PAID
    ).aggregate(total=Sum("fees"))["total"]
    return quantise(total) if total is not None else ZERO
