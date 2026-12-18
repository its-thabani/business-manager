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
from decimal import ROUND_HALF_UP, Decimal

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


AVERAGE_MONTH_DAYS = Decimal("30.44")


def _one_dp(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def months_in(start: date, end: date) -> Decimal:
    """Length of a date span in average months (31 days ≈ 1.02)."""
    return Decimal((end - start).days + 1) / AVERAGE_MONTH_DAYS


@dataclass
class Health:
    """Is the business paying its way? A handful of figures, each with a plain answer.

    Orders and what each one leaves come from Shopify and Inkthreadable;
    running costs and the balance come from the bank, which has the final say.
    """

    orders_per_month: Decimal | None = None
    orders_per_month_last_year: Decimal | None = None
    kept_per_order: Decimal | None = None
    running_costs_per_month: Decimal | None = None
    balance: Decimal | None = None
    balance_on: date | None = None
    orders_by_month: list[dict] = field(default_factory=list)

    @property
    def orders_change_pct(self) -> Decimal | None:
        if not self.orders_per_month_last_year or self.orders_per_month is None:
            return None
        return pct_change(self.orders_per_month, self.orders_per_month_last_year)

    @property
    def orders_status(self) -> str:
        change = self.orders_change_pct
        if change is None:
            return "neutral"
        if change >= 5:
            return "good"
        if change > -15:
            return "neutral"
        return "critical" if change <= -40 else "warning"

    @property
    def break_even_orders(self) -> int | None:
        """Orders a month whose takings cover the running costs."""
        if not self.kept_per_order or self.kept_per_order <= 0 or self.running_costs_per_month is None:
            return None
        whole, part = divmod(self.running_costs_per_month, self.kept_per_order)
        return int(whole) + (1 if part else 0)

    @property
    def break_even_status(self) -> str:
        need, have = self.break_even_orders, self.orders_per_month
        if need is None or have is None:
            return "neutral"
        if have >= need * Decimal("1.25"):
            return "good"
        return "warning" if have >= need else "critical"

    @property
    def left_after_running_costs(self) -> Decimal | None:
        """A typical month: what orders leave, minus running costs."""
        if None in (self.orders_per_month, self.kept_per_order, self.running_costs_per_month):
            return None
        return quantise(self.orders_per_month * self.kept_per_order - self.running_costs_per_month)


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
    health: Health = field(default_factory=Health)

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
                f"Last upload runs to {overview.last_bank_date:%-d %b}, {days} days ago.",
                "/integrations/",
                "Upload Monzo CSV",
            )
        )

    split = uncategorised_split()
    if split["in_count"] or split["out_count"]:
        parts = []
        if split["in_count"]:
            parts.append(f"{split['in_count']} in (£{split['in_total']:,})")
        if split["out_count"]:
            parts.append(f"{split['out_count']} out (£{split['out_total']:,})")
        todos.append(
            Todo(
                "warning",
                "Bank rows without a category",
                " · ".join(parts) + ". Left out of profit until you choose.",
                "/money/transactions/?cat=none&range=all",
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
                "Not arrived yet, or the bank shows it differently.",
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
                "Each has a suggested price.",
                "/pricing/?show=attention",
                "Review prices",
            )
        )
    if drifted:
        todos.append(
            Todo(
                "warning",
                f"{len(drifted)} product cost{'s' if len(drifted) != 1 else ''} in Shopify look out of date",
                "Inkthreadable charged more than Shopify's Cost per item.",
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
                    ", ".join(failed) + ". Everything else is up to date.",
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


def _paid_by_month(profits) -> Counter:
    return Counter(p.order.placed_on.replace(day=1) for p in profits if p.net_sales > 0)


def build_health(
    date_range: DateRange,
    bank: CashMetrics,
    profits,
    *,
    today: date,
    last_bank_date: date | None,
) -> Health:
    health = Health()
    everything = compute_order_profits()
    first_sale = min((p.order.placed_on for p in everything if p.net_sales > 0), default=None)

    # Orders a month, counted only from the first sale so a shop that opened
    # in July is not averaged over an empty spring.
    if first_sale is not None:
        start, end = max(date_range.start, first_sale), min(date_range.end, today)
        if end >= start and months_in(start, end) >= Decimal("0.5"):
            paid = sum(1 for p in profits if p.net_sales > 0)
            health.orders_per_month = _one_dp(paid / months_in(start, end))
        last_year = date_range.same_period_last_year()
        ly_start, ly_end = max(last_year.start, first_sale), last_year.end
        # "Same dates last year" only means something for a span under a year.
        if date_range.days <= 366 and ly_end >= ly_start and months_in(ly_start, ly_end) >= 1:
            ly_paid = sum(1 for p in everything if p.net_sales > 0 and ly_start <= p.order.placed_on <= ly_end)
            health.orders_per_month_last_year = _one_dp(ly_paid / months_in(ly_start, ly_end))

    known = [p.contribution_profit for p in profits if p.net_sales > 0 and p.contribution_profit is not None]
    if known:
        health.kept_per_order = quantise(sum(known, ZERO) / len(known))

    # Running costs from the bank, over the months the bank actually covers.
    first_bank = BankTransaction.objects.order_by("occurred_on").values_list("occurred_on", flat=True).first()
    if first_bank and last_bank_date:
        start, end = max(date_range.start, first_bank), min(date_range.end, last_bank_date)
        if end >= start and months_in(start, end) >= Decimal("0.5"):
            health.running_costs_per_month = quantise(bank.operating_expenses / months_in(start, end))

    latest = (
        BankTransaction.objects.exclude(balance_after=None)
        .order_by("-occurred_on", "-occurred_at", "-pk")
        .values_list("balance_after", "occurred_on")
        .first()
    )
    if latest:
        health.balance, health.balance_on = latest

    # Twelve complete months against the same months a year before. The month
    # of the first sale only counts if the shop was open all of it.
    by_month = _paid_by_month(everything)
    this_month = today.replace(day=1)
    first_full = None
    if first_sale is not None:
        first_full = first_sale if first_sale.day == 1 else first_sale.replace(day=1) + relativedelta(months=1)
    for back in range(12, 0, -1):
        month = this_month - relativedelta(months=back)
        year_before = month - relativedelta(years=1)
        health.orders_by_month.append(
            {
                "label": f"{month:%b %Y}",
                "orders": by_month.get(month, 0) if first_full and month >= first_full else None,
                "year_before": by_month.get(year_before, 0) if first_full and year_before >= first_full else None,
            }
        )
    return health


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
    overview.health = build_health(
        date_range, bank, profits, today=today, last_bank_date=overview.last_bank_date
    )
    overview.todos = _todos(overview, today)
    overview.findings = _findings(overview, profits, today)
    return overview
