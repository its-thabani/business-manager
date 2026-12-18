"""Is each product priced right? One row per product, in Laura's own terms.

Laura prices a garment as its landed cost (print + postage + VAT, the figure
she enters as Shopify "Cost per item") plus a markup, usually 40%. This page
checks every active product against that rule using:

* the price customers see now (the most common variant price),
* the landed cost: Shopify cost per item first; otherwise the printer's price
  list plus typical postage plus VAT (labelled as such),
* the card fee Shopify actually took, from payouts (falls back to the stated
  assumption if there are no payouts yet),
* what Inkthreadable actually charged per item on recent orders, to catch a
  Shopify cost that has gone out of date.

Postage the customer pays at checkout is not counted here: it is charged per
order, and roughly covers the postage already inside landed cost.
"""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.db.models import Sum

from apps.analytics.pricing import shelf_price
from apps.analytics.profitability import Basis, CostResolver, compute_order_profits
from apps.catalog.models import Product, ProductStatus
from apps.core.money import ZERO, quantise
from apps.core.periods import DateRange
from apps.sales.models import PayoutStatus, ShopifyPayout
from apps.supplier.models import SupplierOrder

HUNDRED = Decimal("100")
# Below this the gap to target is worth fixing; above it the product is fine.
TARGET_TOLERANCE = Decimal("1")
TOO_LOW_MARKUP = Decimal("25")
COST_DRIFT = Decimal("0.75")


def target_markup() -> Decimal:
    return Decimal(str(getattr(settings, "PRICING_TARGET_MARKUP", "40")))


@dataclass
class FeeRate:
    percent: Decimal
    fixed: Decimal
    source: str

    def fee(self, price: Decimal) -> Decimal:
        if price <= 0:
            return ZERO
        return quantise(price * self.percent / HUNDRED + self.fixed)


def card_fee_rate(today: date | None = None) -> FeeRate:
    """The share of sales Shopify Payments kept over the last year."""
    today = today or date.today()
    totals = ShopifyPayout.objects.filter(
        status=PayoutStatus.PAID, issued_on__gte=today - timedelta(days=365)
    ).aggregate(fees=Sum("fees"), gross=Sum("gross_sales"))
    fees, gross = totals["fees"], totals["gross"]
    if fees and gross and gross > 0:
        return FeeRate(
            percent=quantise(fees / gross * HUNDRED),
            fixed=ZERO,
            source="what Shopify actually took over the last 12 months",
        )
    assumptions = getattr(settings, "PROFIT_ASSUMPTIONS", {}) or {}
    return FeeRate(
        percent=Decimal(str(assumptions.get("payment_fee_percent", "1.5"))),
        fixed=Decimal(str(assumptions.get("payment_fee_fixed", "0.20"))),
        source="an assumed rate (no Shopify payouts synced yet)",
    )


def typical_postage(today: date | None = None) -> Decimal:
    """Median postage (before VAT) on recent Inkthreadable invoices."""
    today = today or date.today()
    values = list(
        SupplierOrder.objects.filter(
            placed_at__date__gte=today - timedelta(days=183), shipping_cost__gt=0
        ).values_list("shipping_cost", flat=True)
    )
    if not values:
        values = list(SupplierOrder.objects.filter(shipping_cost__gt=0).values_list("shipping_cost", flat=True))
    return quantise(Decimal(statistics.median(values))) if values else Decimal("3.15")


@dataclass
class ProductMargin:
    product: Product
    price: Decimal
    price_low: Decimal
    price_high: Decimal
    cost: Decimal | None = None
    cost_basis: str = ""
    cost_note: str = ""
    fee: Decimal = ZERO
    kept: Decimal | None = None
    margin_pct: Decimal | None = None
    markup_pct: Decimal | None = None
    target_price: Decimal | None = None
    units_12m: int = 0
    sales_12m: Decimal = ZERO
    recent_actual_cost: Decimal | None = None
    blank_name: str = ""
    blank_prices: list[Decimal] = field(default_factory=list)
    blank_usual: Decimal | None = None
    status: str = "missing"
    status_label: str = ""
    advice: str = ""

    @property
    def gap_per_sale(self) -> Decimal | None:
        if self.target_price is None or self.target_price <= self.price:
            return None
        return quantise(self.target_price - self.price)

    @property
    def missed_12m(self) -> Decimal | None:
        gap = self.gap_per_sale
        return quantise(gap * self.units_12m) if gap is not None and self.units_12m else None

    @property
    def inconsistent_blank(self) -> bool:
        """Cheaper than most other products printed on the same blank."""
        return self.blank_usual is not None and self.price <= self.blank_usual - Decimal("1")

    @property
    def cost_drifted(self) -> bool:
        return (
            self.recent_actual_cost is not None
            and self.cost is not None
            and self.recent_actual_cost - self.cost > COST_DRIFT
        )


@dataclass
class MarginReport:
    rows: list[ProductMargin]
    target: Decimal
    fee_rate: FeeRate
    postage: Decimal
    digital_count: int = 0
    blanks: list[dict] = field(default_factory=list)

    def _count(self, status: str) -> int:
        return sum(1 for row in self.rows if row.status == status)

    @property
    def on_target(self) -> int:
        return self._count("good")

    @property
    def below_target(self) -> int:
        return self._count("warning")

    @property
    def too_low(self) -> int:
        return self._count("critical")

    @property
    def missing_cost(self) -> int:
        return self._count("missing")

    @property
    def sold(self) -> list[ProductMargin]:
        return [row for row in self.rows if row.units_12m]

    @property
    def needs_attention(self) -> list[ProductMargin]:
        return [
            row
            for row in self.rows
            if row.status in ("warning", "critical", "missing") or row.cost_drifted or row.inconsistent_blank
        ]

    @property
    def missed_12m(self) -> Decimal:
        return quantise(sum((row.missed_12m or ZERO for row in self.rows), ZERO))

    @property
    def sold_markup_pct(self) -> Decimal | None:
        """Markup across what actually sold, weighted by units."""
        rows = [row for row in self.sold if row.cost]
        cost = sum((row.cost * row.units_12m for row in rows), ZERO)
        price = sum((row.price * row.units_12m for row in rows), ZERO)
        return quantise((price - cost) / cost * HUNDRED) if cost else None


def _mode(values: list[Decimal]) -> Decimal:
    counts = Counter(values)
    best = max(counts.values())
    return max(value for value, count in counts.items() if count == best)


def _recent_actual_costs(profits) -> dict[int, Decimal]:
    """Median landed cost per unit Inkthreadable actually charged, per product."""
    per_product: dict[int, list[Decimal]] = defaultdict(list)
    for profit in profits:
        # Only one item and one printer invoice: there the invoice is that
        # item's cost, with no guessing how postage splits or reprints count.
        if len(profit.lines) != 1 or len(profit.order.supplier_orders.all()) != 1:
            continue
        for line in profit.lines:
            if line.cost_basis != Basis.ACTUAL or not line.quantity or line.product_cost is None:
                continue
            product_id = line.line.product_id
            if product_id is None:
                continue
            landed = line.product_cost + line.allocated_shipping_cost + line.allocated_tax
            per_product[product_id].append(landed / line.quantity)
    return {pid: quantise(Decimal(statistics.median(values))) for pid, values in per_product.items()}


def _status(row: ProductMargin, target: Decimal) -> None:
    if row.cost is None:
        row.status, row.status_label = "missing", "No cost"
        row.advice = "Add the full cost (print + postage + VAT) as Cost per item in Shopify."
        return
    if row.kept is not None and row.kept <= 0:
        row.status, row.status_label = "critical", "Losing money"
    elif row.markup_pct >= target - TARGET_TOLERANCE:
        row.status, row.status_label = "good", "On target"
    elif row.markup_pct >= TOO_LOW_MARKUP:
        row.status, row.status_label = "warning", "Below target"
    else:
        row.status, row.status_label = "critical", "Too low"

    advice = []
    if row.gap_per_sale is not None:
        text = f"Raise to £{row.target_price} for a {target.normalize():f}% markup (+£{row.gap_per_sale} a sale)."
        if row.missed_12m:
            text += f" At last year's sales that is about £{row.missed_12m} more."
        advice.append(text)
    if row.cost_drifted:
        advice.append(
            f"Inkthreadable charged about £{row.recent_actual_cost} each recently, "
            f"more than the £{row.cost} cost in Shopify. Update Cost per item."
        )
    if row.inconsistent_blank:
        advice.append(f"Most products on the same blank ({row.blank_name}) sell for £{row.blank_usual}.")
    row.advice = " ".join(advice)


def margin_report(*, today: date | None = None, include_inactive: bool = False) -> MarginReport:
    today = today or date.today()
    target = target_markup()
    fee_rate = card_fee_rate(today)
    postage = typical_postage(today)
    vat = Decimal(str((getattr(settings, "PROFIT_ASSUMPTIONS", {}) or {}).get("supplier_vat_rate", "20")))

    products = Product.objects.prefetch_related("variants").select_related(
        "supplier_product_mapping", "supplier_product_mapping__supplier_product"
    )
    if not include_inactive:
        products = products.filter(status=ProductStatus.ACTIVE)
    products = list(products)

    year = DateRange(today - timedelta(days=364), today)
    profits = compute_order_profits(year)
    units: Counter = Counter()
    sales: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for profit in profits:
        for line in profit.lines:
            if line.line.product_id:
                units[line.line.product_id] += line.quantity
                sales[line.line.product_id] += line.net_revenue
    recent = _recent_actual_costs([p for p in profits if p.order.placed_on >= today - timedelta(days=183)])

    resolver = CostResolver([v.pk for product in products for v in product.variants.all()])
    rows: list[ProductMargin] = []
    digital = 0
    for product in products:
        variants = [v for v in product.variants.all() if v.price is not None and v.price > 0]
        if not variants:
            continue
        mapping = getattr(product, "supplier_product_mapping", None)
        if (mapping is not None and mapping.no_supplier) or _not_printed(product):
            digital += 1
            continue
        prices = [quantise(v.price) for v in variants]
        price = _mode(prices)
        row = ProductMargin(product=product, price=price, price_low=min(prices), price_high=max(prices))

        at_price = [v for v in variants if quantise(v.price) == price]
        shopify_costs = [quantise(v.shopify_unit_cost) for v in at_price if v.shopify_unit_cost]
        if shopify_costs:
            row.cost = _mode(shopify_costs)
            row.cost_basis = "shopify"
            row.cost_note = "Shopify cost per item"
        else:
            for variant in at_price:
                unit, basis = resolver.unit_cost(variant.pk, today)
                if unit is not None and basis in (Basis.PRICE_LIST, Basis.ACTUAL):
                    row.cost = quantise((unit + postage) * (HUNDRED + vat) / HUNDRED)
                    row.cost_basis = "price_list"
                    row.cost_note = f"printer price £{quantise(unit)} + postage £{postage} + VAT"
                    break

        if row.cost is not None:
            row.fee = fee_rate.fee(price)
            row.kept = quantise(price - row.cost - row.fee)
            row.margin_pct = quantise(row.kept / price * HUNDRED)
            row.markup_pct = quantise((price - row.cost) / row.cost * HUNDRED)
            row.target_price = shelf_price(row.cost * (HUNDRED + target) / HUNDRED)

        row.units_12m = units.get(product.pk, 0)
        row.sales_12m = quantise(sales.get(product.pk, ZERO))
        row.recent_actual_cost = recent.get(product.pk)
        if mapping is not None and mapping.supplier_product_id:
            row.blank_name = mapping.supplier_product.name if mapping.supplier_product else ""
        rows.append(row)

    # Same blank, different prices: compare like with like.
    by_blank: dict[int, list[ProductMargin]] = defaultdict(list)
    for row in rows:
        mapping = getattr(row.product, "supplier_product_mapping", None)
        if mapping is not None and mapping.supplier_product_id:
            by_blank[mapping.supplier_product_id].append(row)
    blanks = []
    for siblings in by_blank.values():
        if len(siblings) < 3:
            continue
        usual = _mode([row.price for row in siblings])
        prices = sorted({row.price for row in siblings})
        for row in siblings:
            row.blank_prices = prices
            row.blank_usual = usual
        if len(prices) > 1:
            counts = Counter(row.price for row in siblings)
            blanks.append(
                {
                    "name": siblings[0].blank_name,
                    "products": len(siblings),
                    "usual": usual,
                    "prices": [{"price": price, "count": counts[price]} for price in prices],
                    "cheaper": [row for row in siblings if row.inconsistent_blank],
                }
            )
    blanks.sort(key=lambda b: (-len(b["cheaper"]), -b["products"]))

    for row in rows:
        _status(row, target)

    order = {"critical": 0, "warning": 1, "missing": 2, "good": 3}
    rows.sort(key=lambda r: (-r.units_12m, order.get(r.status, 9), r.product.title.casefold()))
    return MarginReport(
        rows=rows, target=target, fee_rate=fee_rate, postage=postage, digital_count=digital, blanks=blanks
    )


NOT_PRINTED_TYPES = {"gift card", "digital download", "phone wallpaper"}


def _not_printed(product: Product) -> bool:
    kind = (product.product_type or "").strip().lower()
    title = product.title.lower()
    return kind in NOT_PRINTED_TYPES or "gift card" in title or "wallpaper" in title


@dataclass
class ReviewItem:
    """One pricing job for the "Prices to review" list, most valuable first."""

    row: ProductMargin
    kind: str  # raise | cost | missing
    headline: str
    detail: str
    new_price: Decimal | None = None
    extra_per_sale: Decimal | None = None
    extra_12m: Decimal | None = None

    @property
    def key(self) -> str:
        """Stable while the suggestion is unchanged, so a ticked item re-appears if it changes."""
        return f"{self.row.product.pk}-{self.kind}-{self.new_price or ''}-{self.row.price}-{self.row.cost or ''}"


def _kept_at(report: MarginReport, row: ProductMargin, price: Decimal) -> Decimal:
    """What one sale leaves at ``price``, after cost and the card fee."""
    return quantise(price - row.cost - report.fee_rate.fee(price))


def review_queue(report: MarginReport) -> list[ReviewItem]:
    """Products sold in the last year whose price or cost needs her, as plain jobs."""
    target = report.target
    raises: list[ReviewItem] = []
    costs: list[ReviewItem] = []
    missing: list[ReviewItem] = []
    for row in report.sold:
        if row.cost is None:
            missing.append(
                ReviewItem(
                    row,
                    "missing",
                    "Add a cost in Shopify",
                    "No Cost per item, so the markup can't be checked. Enter print + postage + VAT.",
                )
            )
        elif row.cost_drifted:
            actual = row.recent_actual_cost
            fair = shelf_price(actual * (1 + target / HUNDRED))
            item = ReviewItem(
                row,
                "cost",
                f"Cost out of date: printer charged £{actual}",
                f"Shopify's Cost per item is £{row.cost}. Update it to about £{actual}.",
            )
            if fair > row.price:
                item.new_price = fair
                item.extra_per_sale = quantise(fair - row.price)
                item.extra_12m = quantise(item.extra_per_sale * row.units_12m) if row.units_12m else None
                item.detail += f" At that cost, a {target.normalize():f}% markup needs £{fair}."
            costs.append(item)
        elif row.status in ("warning", "critical") and row.gap_per_sale is not None:
            raises.append(
                ReviewItem(
                    row,
                    "raise",
                    f"Raise to £{row.target_price}",
                    f"You keep £{row.kept} a sale now, £{_kept_at(report, row, row.target_price)} at the new price.",
                    new_price=row.target_price,
                    extra_per_sale=row.gap_per_sale,
                    extra_12m=row.missed_12m,
                )
            )
    raises.sort(key=lambda item: (item.row.status != "critical", -(item.extra_12m or ZERO)))
    costs.sort(key=lambda item: -(item.extra_12m or ZERO))
    return raises + costs + missing
