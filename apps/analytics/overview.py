"""The front page: did I make money, what needs doing, and what is worth knowing.

Laura's feedback was that the information lived in too many places and was
hard to read. This gathers the few figures she checks into one page and
turns each one into a plain sentence or a to-do with a link to the fix.
Every number here is computed elsewhere in ``apps.analytics``; this module
only selects and phrases them.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from django.db.models import Count, Q, Sum

from apps.analytics.cache import remember
from apps.analytics.cashflow import CashMetrics, Mode, compute_cash_metrics, monthly_series
from apps.analytics.profitability import Performance, compute_order_profits, summarise
from apps.core.money import ZERO, pct_change, quantise
from apps.core.periods import DateRange
from apps.finance.models import BankTransaction
from apps.sales.models import PayoutStatus, ShopifyPayout


@dataclass
class Todo:
    status: str  # good | warning | critical
    title: str
    detail: str
    url: str
    action: str


@dataclass
class Finding:
    title: str
    body: str
    url: str = ""
    link_text: str = ""


@dataclass
class Overview:
    date_range: DateRange
    bank: CashMetrics
    bank_last_year: CashMetrics
    shop: Performance
    paid_orders: int
    free_orders: int
    free_orders_cost: Decimal
    shop_sales: Decimal
    months: list[dict]
    visitors: dict | None
    todos: list[Todo] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    last_bank_date: date | None = None

    @property
    def profit(self) -> Decimal:
        return self.bank.net_profit_excluding_distributions

    @property
    def profit_after_drawings(self) -> Decimal:
        return self.bank.net_profit

    @property
    def money_in(self) -> Decimal:
        return self.bank.revenue

    @property
    def money_out(self) -> Decimal:
        return self.bank.total_expenses_excluding_distributions

    @property
    def profit_change_pct(self) -> Decimal | None:
        if self.bank_last_year.transaction_count == 0:
            return None
        return pct_change(self.profit, self.bank_last_year.net_profit_excluding_distributions)

    @property
    def money_in_change_pct(self) -> Decimal | None:
        if self.bank_last_year.transaction_count == 0:
            return None
        return pct_change(self.money_in, self.bank_last_year.revenue)

    @property
    def average_order(self) -> Decimal | None:
        return quantise(self.shop_sales / self.paid_orders) if self.paid_orders else None

    @property
    def bank_is_behind(self) -> bool:
        return self.last_bank_date is not None and self.last_bank_date < self.date_range.end


def twelve_months(today: date | None = None) -> DateRange:
    today = today or date.today()
    start = (today.replace(day=1) - relativedelta(months=11))
    return DateRange(start, today, "Last 12 months")


def monthly_bank(date_range: DateRange) -> list[dict]:
    """Money in, money out and profit per month (before salary and tithe), cached."""

    last_bank = BankTransaction.objects.order_by("-occurred_on").values_list("occurred_on", flat=True).first()

    def build():
        rows = []
        for row in monthly_series(date_range, mode=Mode.STANDARD):
            # A month the bank has not reached yet is unknown, not zero.
            known = last_bank is not None and row["start"] <= last_bank
            rows.append(
                {
                    "label": row["label"],
                    "money_in": row["revenue"] if known else None,
                    "money_out": row["expenses_excluding_distributions"] if known else None,
                    "profit": row["profit_excluding_distributions"] if known else None,
                }
            )
        return rows

    return remember(("monthly_bank", date_range.start, date_range.end), build)


def uncategorised_split(date_range: DateRange | None = None) -> dict:
    rows = BankTransaction.objects.filter(category__isnull=True)
    if date_range is not None:
        rows = rows.filter(occurred_on__gte=date_range.start, occurred_on__lte=date_range.end)
    totals = rows.aggregate(
        in_count=Count("pk", filter=Q(amount__gt=0)),
        in_total=Sum("amount", filter=Q(amount__gt=0)),
        out_count=Count("pk", filter=Q(amount__lt=0)),
        out_total=Sum("amount", filter=Q(amount__lt=0)),
    )
    return {
        "in_count": totals["in_count"] or 0,
        "in_total": quantise(totals["in_total"] or ZERO),
        "out_count": totals["out_count"] or 0,
        "out_total": quantise(-(totals["out_total"] or ZERO)),
    }


def _todos(overview: Overview, today: date) -> list[Todo]:
    from apps.analytics.margins import margin_report
    from apps.integrations.refresh import last_refresh

    todos: list[Todo] = []
    if overview.last_bank_date is None:
        todos.append(Todo("critical", "No bank data yet", "Upload a Monzo CSV export.", "/integrations/", "Upload"))
    elif (today - overview.last_bank_date).days > 10:
        days = (today - overview.last_bank_date).days
        todos.append(
            Todo(
                "warning",
                "Bank figures are out of date",
                f"The latest Monzo row is from {overview.last_bank_date:%-d %b} ({days} days ago). "
                "Profit only counts money the bank has seen.",
                "/integrations/",
                "Upload Monzo CSV",
            )
        )

    split = uncategorised_split()
    if split["in_count"] or split["out_count"]:
        parts = []
        if split["in_count"]:
            parts.append(f"{split['in_count']} money in (£{split['in_total']:,})")
        if split["out_count"]:
            parts.append(f"{split['out_count']} money out (£{split['out_total']:,})")
        todos.append(
            Todo(
                "warning",
                "Bank rows without a category",
                " and ".join(parts) + ". They are left out of profit until you choose one.",
                "/money/uncategorised/",
                "Choose categories",
            )
        )

    unmatched = ShopifyPayout.objects.filter(
        status=PayoutStatus.PAID, net__gt=0, bank_transaction__isnull=True
    )
    if overview.last_bank_date:
        unmatched = unmatched.filter(issued_on__lte=overview.last_bank_date - timedelta(days=5))
    unmatched_count = unmatched.count()
    if unmatched_count:
        todos.append(
            Todo(
                "warning",
                f"{unmatched_count} Shopify payout{'s' if unmatched_count != 1 else ''} not found in the bank",
                "Usually a payout that has not arrived, or one the bank shows a different way.",
                "/payouts/",
                "Check payouts",
            )
        )

    pricing = remember(("margin_report", today), lambda: margin_report(today=today))
    sold_attention = [
        row for row in pricing.needs_attention if row.units_12m and row.status in ("warning", "critical", "missing")
    ]
    drifted = [row for row in pricing.rows if row.cost_drifted]
    if sold_attention:
        todos.append(
            Todo(
                "warning",
                f"{len(sold_attention)} selling product{'s' if len(sold_attention) != 1 else ''} below your "
                f"{pricing.target.normalize():f}% markup or without a cost",
                "See the suggested price for each.",
                "/pricing/?show=attention",
                "Review prices",
            )
        )
    if drifted:
        todos.append(
            Todo(
                "warning",
                f"{len(drifted)} product cost{'s' if len(drifted) != 1 else ''} in Shopify look out of date",
                "Inkthreadable charged more than the Cost per item entered in Shopify.",
                "/pricing/?show=attention",
                "See which",
            )
        )

    refresh = last_refresh()
    if refresh is not None:
        failed = [name for name, step in (refresh.stats or {}).get("steps", {}).items() if not step.get("ok")]
        if failed:
            todos.append(
                Todo(
                    "warning",
                    "Part of the last update failed",
                    ", ".join(failed) + ". The rest of the figures are up to date.",
                    "/integrations/",
                    "See details",
                )
            )
    return todos


def _findings(overview: Overview, profits, today: date) -> list[Finding]:
    from apps.analytics.margins import margin_report
    from apps.analytics.shop import shop_snapshot

    findings: list[Finding] = []

    units: Counter = Counter()
    kept: dict[int, Decimal] = {}
    titles: dict[int, str] = {}
    for profit in profits:
        for line in profit.lines:
            pid = line.line.product_id
            if not pid or line.net_revenue <= 0:
                continue
            units[pid] += line.quantity
            titles[pid] = line.line.product.title if line.line.product else line.title
            if line.contribution_profit is not None:
                kept[pid] = kept.get(pid, ZERO) + line.contribution_profit
    if units:
        pid, count = units.most_common(1)[0]
        body = f"{count} sold in this period."
        if pid in kept and count:
            body += f" You kept about £{quantise(kept[pid] / count)} on each after printing, postage and fees."
        findings.append(Finding(f"Best seller: {titles[pid]}", body, f"/products/{pid}/", "Open product"))

    if overview.free_orders:
        findings.append(
            Finding(
                f"{overview.free_orders} free order{'s' if overview.free_orders != 1 else ''} "
                f"cost £{overview.free_orders_cost:,}",
                "Orders where the customer paid nothing (giveaways, 100% codes, replacements) "
                "still had to be printed and posted.",
                "/orders/?free=only",
                "See them",
            )
        )

    payouts = ShopifyPayout.objects.filter(
        status=PayoutStatus.PAID,
        issued_on__gte=overview.date_range.start,
        issued_on__lte=overview.date_range.end,
    ).aggregate(fees=Sum("fees"), gross=Sum("gross_sales"))
    if payouts["fees"]:
        rate = quantise(payouts["fees"] / payouts["gross"] * 100) if payouts["gross"] else None
        findings.append(
            Finding(
                f"Shopify kept £{quantise(payouts['fees']):,} in card fees",
                (f"That is {rate}% of card sales. " if rate is not None else "")
                + "It comes off before the money reaches Monzo, so the bank never shows it as a cost.",
                "/payouts/",
                "See payouts",
            )
        )

    snapshot = shop_snapshot()
    if snapshot.summary:
        findings.append(Finding(snapshot.headline, snapshot.explanation, "/shop/", "See visitors"))

    pricing = remember(("margin_report", today), lambda: margin_report(today=today))
    if pricing.missed_12m > 0:
        below = [row for row in pricing.rows if row.missed_12m]
        findings.append(
            Finding(
                f"Pricing to your {pricing.target.normalize():f}% markup would have earned £{pricing.missed_12m:,} more",
                f"Across {len(below)} product{'s' if len(below) != 1 else ''} that sold below it in the last 12 months.",
                "/pricing/?show=attention",
                "See prices",
            )
        )
    return findings[:5]


def build_overview(date_range: DateRange, *, today: date | None = None) -> Overview:
    today = today or date.today()
    bank = compute_cash_metrics(date_range, mode=Mode.STANDARD)
    bank_ly = compute_cash_metrics(date_range.same_period_last_year(), mode=Mode.STANDARD)
    profits = compute_order_profits(date_range)
    paid = [p for p in profits if p.net_sales > 0]
    free = [p for p in profits if p.net_sales <= 0 and p.product_revenue > 0]

    from apps.analytics.shop import shop_snapshot

    snapshot = shop_snapshot()
    overview = Overview(
        date_range=date_range,
        bank=bank,
        bank_last_year=bank_ly,
        shop=summarise(profits, label=date_range.label, date_range=date_range),
        paid_orders=len(paid),
        free_orders=len(free),
        free_orders_cost=quantise(sum((p.total_costs for p in free), ZERO)),
        shop_sales=quantise(sum((p.net_sales for p in paid), ZERO)),
        months=monthly_bank(twelve_months(today)),
        visitors=snapshot.summary,
        last_bank_date=BankTransaction.objects.order_by("-occurred_on").values_list("occurred_on", flat=True).first(),
    )
    overview.todos = _todos(overview, today)
    overview.findings = _findings(overview, profits, today)
    return overview
