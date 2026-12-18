"""The pages added for Laura's feedback: Overview, Pricing, Payouts, Visitors,
and the list of bank rows that still need a category.

Figures come from ``apps.analytics``; these views pick what to show and shape
chart data. Nothing here does arithmetic on money beyond formatting.
"""

from __future__ import annotations

from datetime import date

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from apps.analytics.cache import remember
from apps.analytics.margins import margin_report, review_queue
from apps.analytics.overview import build_overview
from apps.analytics.payouts import link_by_hand, match_payouts, nearby_deposits, payout_report
from apps.analytics.shop import shop_snapshot
from apps.core.periods import PRESETS, requested_range
from apps.finance.models import BankTransaction, Category
from apps.integrations.jobs import is_sync_running
from apps.integrations.refresh import start_refresh
from apps.sales.models import ShopifyPayout
from apps.web.charts import chart_spec
from apps.web.exports import csv_response, money_cell, wants_csv



def shopify_admin_url() -> str:
    """Shopify admin for the configured store, e.g. admin.shopify.com/store/<handle>."""
    from django.conf import settings

    store = (getattr(settings, "SHOPIFY", {}) or {}).get("STORE", "") or ""
    handle = store.replace("https://", "").split(".myshopify.com")[0].strip("/")
    return f"https://admin.shopify.com/store/{handle}" if handle else "https://admin.shopify.com"


def product_admin_url(admin: str, product) -> str:
    """The product's page in Shopify admin, where its price and Cost per item are edited."""
    number = (product.shopify_id or "").rsplit("/", 1)[-1]
    return f"{admin}/products/{number}" if number.isdigit() else f"{admin}/products"


def _bank_range(request):
    earliest = BankTransaction.objects.order_by("occurred_on").values_list("occurred_on", flat=True).first()
    return requested_range(request.GET, earliest=earliest)


def overview(request):
    date_range, preset = _bank_range(request)
    data = build_overview(date_range)
    today = date.today()
    pricing_report = remember(("margin_report", today), lambda: margin_report(today=today))
    months = data.months
    chart = chart_spec(
        "columns",
        labels=[m["label"] for m in months],
        series=[
            {"label": "Money in", "values": [m["money_in"] for m in months], "kind": "bar"},
            {"label": "Money out", "values": [m["money_out"] for m in months], "kind": "bar"},
            {"label": "Profit", "values": [m["profit"] for m in months], "kind": "line"},
        ],
        xLabel="Month",
    )
    order_months = data.health.orders_by_month
    orders_chart = chart_spec(
        "line",
        labels=[m["label"] for m in order_months],
        series=[
            {"label": "Orders", "values": [m["orders"] for m in order_months], "kind": "line"},
            {"label": "Same month a year before", "values": [m["year_before"] for m in order_months], "kind": "line"},
        ],
        fmt="int",
        xLabel="Month",
    )
    return render(
        request,
        "web/overview.html",
        {
            "nav": "overview",
            "date_range": date_range,
            "presets": PRESETS,
            "selected_preset": preset,
            "o": data,
            "chart": chart,
            "orders_chart": orders_chart,
            "pricing": pricing_report,
        },
    )


def insights_redirect(request):
    query = request.GET.urlencode()
    return redirect(f"/?{query}" if query else "/")


def pricing(request):
    show = request.GET.get("show", "sold")
    if show not in {"sold", "attention", "all"}:
        show = "sold"
    today = date.today()
    report = remember(("margin_report", today), lambda: margin_report(today=today))
    if show == "attention":
        rows = report.needs_attention
    elif show == "sold":
        rows = report.sold or report.rows
    else:
        rows = report.rows

    if wants_csv(request):
        return csv_response(
            "pricing.csv",
            ["Product", "Price", "Cost", "Cost from", "Card fee", "Kept", "Markup %", "Target price", "Sold (12m)", "Status", "Advice"],
            [
                [
                    row.product.title,
                    money_cell(row.price),
                    money_cell(row.cost) if row.cost is not None else "",
                    row.cost_note,
                    money_cell(row.fee),
                    money_cell(row.kept) if row.kept is not None else "",
                    row.markup_pct if row.markup_pct is not None else "",
                    money_cell(row.target_price) if row.target_price is not None else "",
                    row.units_12m,
                    row.status_label,
                    row.advice,
                ]
                for row in rows
            ],
        )

    chart_rows = [r for r in report.sold if r.markup_pct is not None][:15]
    chart = chart_spec(
        "hbar",
        rows=[
            {
                "label": r.product.title,
                "value": r.markup_pct,
                "href": f"/products/{r.product.pk}/",
                "extra": [["Price", f"£{r.price}"], ["Cost", f"£{r.cost}"], ["Sold (12 months)", str(r.units_12m)]],
            }
            for r in chart_rows
        ],
        fmt="pct",
        reference={"label": "Your target", "value": report.target},
        valueLabel="Markup on cost",
        rowLabel="Product",
    )
    queue = review_queue(report)
    admin = shopify_admin_url()
    for item in queue:
        item.admin_url = product_admin_url(admin, item.row.product)
    return render(
        request,
        "web/pricing.html",
        {
            "nav": "pricing",
            "report": report,
            "queue": queue,
            "queue_first": queue[:3],
            "queue_rest": queue[3:],
            "queue_extra": sum((item.extra_12m or 0 for item in queue), 0),
            "rows": rows,
            "show": show,
            "chart": chart,
            "attention_count": len(report.needs_attention),
            "sold_count": len(report.sold),
        },
    )


def payouts(request):
    if request.method == "POST":
        payout = get_object_or_404(ShopifyPayout, pk=request.POST.get("payout_id"))
        raw = request.POST.get("bank_transaction") or ""
        if raw == "none":
            link_by_hand(payout, None)
            messages.success(request, f"Payout of £{payout.net} on {payout.issued_on:%-d %b} is no longer linked.")
        elif raw:
            deposit = get_object_or_404(BankTransaction, pk=raw, amount__gt=0)
            link_by_hand(payout, deposit)
            messages.success(
                request, f"Payout of £{payout.net} linked to £{deposit.amount} on {deposit.occurred_on:%-d %b}."
            )
        elif request.POST.get("action") == "rematch":
            result = match_payouts()
            messages.success(request, f"Matched {result['linked']} more payout(s) by amount and date.")
        query = request.GET.urlencode()
        return redirect(f"{request.path}?{query}" if query else request.path)

    earliest = min(
        (
            d
            for d in (
                BankTransaction.objects.order_by("occurred_on").values_list("occurred_on", flat=True).first(),
                ShopifyPayout.objects.order_by("issued_on").values_list("issued_on", flat=True).first(),
            )
            if d
        ),
        default=None,
    )
    date_range, preset = requested_range(request.GET, earliest=earliest)
    report = payout_report(date_range)
    last_bank = BankTransaction.objects.order_by("-occurred_on").values_list("occurred_on", flat=True).first()
    waiting = [p for p in report.unmatched if last_bank is None or p.issued_on > last_bank]
    missing = [p for p in report.unmatched if p not in waiting]
    waiting_total = sum((p.net for p in waiting), report.in_transit)
    for payout in missing:
        payout.candidates = nearby_deposits(payout)

    if wants_csv(request):
        return csv_response(
            "payouts.csv",
            ["Issued", "Status", "Sales", "Refunds", "Fees", "Paid out", "Bank date", "Bank amount", "Orders"],
            [
                [
                    p.issued_on.isoformat(),
                    p.status,
                    money_cell(p.gross_sales),
                    money_cell(p.refunds),
                    money_cell(p.fees),
                    money_cell(p.net),
                    p.bank_transaction.occurred_on.isoformat() if p.bank_transaction else "",
                    money_cell(p.bank_transaction.amount) if p.bank_transaction else "",
                    " ".join(p.order_names or []),
                ]
                for p in report.payouts
            ],
        )

    months = list(report.months)
    while months and not months[0]["paid_out"] and not months[0]["fees"]:
        months.pop(0)
    report.months = months
    chart = chart_spec(
        "columns",
        labels=[m["label"] for m in report.months],
        series=[
            {"label": "Paid to Monzo", "values": [m["paid_out"] for m in report.months], "kind": "bar"},
            {"label": "Card fees", "values": [m["fees"] for m in report.months], "kind": "bar"},
        ],
        xLabel="Month",
    )
    return render(
        request,
        "web/payouts.html",
        {
            "nav": "payouts",
            "date_range": date_range,
            "presets": PRESETS,
            "selected_preset": preset,
            "report": report,
            "waiting": waiting,
            "waiting_total": waiting_total,
            "missing": missing,
            "last_bank": last_bank,
            "chart": chart if len(report.months) > 1 else None,
            "shopify_admin": shopify_admin_url(),
        },
    )


def shop(request):
    snap = shop_snapshot()
    months_chart = None
    if snap.months:
        months_chart = chart_spec(
            "line",
            labels=[m["label"] for m in snap.months],
            series=[{"label": "Visits", "values": [m["sessions"] for m in snap.months], "kind": "line"}],
            fmt="int",
            xLabel="Month",
        )
    conversion_chart = None
    if snap.months:
        conversion_chart = chart_spec(
            "line",
            labels=[m["label"] for m in snap.months],
            series=[{"label": "Visits that bought", "values": [m["conversion"] for m in snap.months], "kind": "line"}],
            fmt="pct",
            xLabel="Month",
        )
    pages_chart = chart_spec(
        "hbar",
        rows=[
            {
                "label": p["label"],
                "value": p["sessions"],
                "href": f"/products/{p['product'].pk}/" if p["product"] else "",
                "extra": [["Bought", f"{p['conversion']}%" if p["conversion"] is not None else "—"], ["Page", p["path"]]],
            }
            for p in snap.pages[:10]
        ],
        fmt="int",
        valueLabel="Visits (30 days)",
        rowLabel="Page",
    )
    sources_chart = chart_spec(
        "hbar",
        rows=[
            {
                "label": r["label"],
                "value": r["sessions"],
                "extra": [["Bought", f"{r['conversion']}%" if r["conversion"] is not None else "—"]],
            }
            for r in snap.referrers
            if r["sessions"]
        ],
        fmt="int",
        valueLabel="Visits (30 days)",
        rowLabel="Came from",
    )
    devices_chart = chart_spec(
        "hbar",
        rows=[
            {
                "label": d["label"],
                "value": d["sessions"],
                "extra": [["Bought", f"{d['conversion']}%" if d["conversion"] is not None else "—"]],
            }
            for d in snap.devices
            if d["sessions"]
        ],
        fmt="int",
        valueLabel="Visits (30 days)",
        rowLabel="Device",
    )
    return render(
        request,
        "web/shop.html",
        {
            "nav": "shop",
            "snap": snap,
            "months_chart": months_chart,
            "conversion_chart": conversion_chart,
            "pages_chart": pages_chart,
            "sources_chart": sources_chart,
            "devices_chart": devices_chart,
            "shopify_admin": shopify_admin_url(),
        },
    )


def uncategorised(request):
    """Old address for "Needs a category": now a filter on Transactions."""
    if request.method == "POST":
        txn = get_object_or_404(BankTransaction, pk=request.POST.get("txn_id"))
        raw = (request.POST.get("category") or "").strip()
        if raw:
            category = get_object_or_404(Category, pk=raw, is_active=True)
            txn.set_manual_category(category)
            messages.success(request, f"{txn.display_name} is now {category.name}. Rules will not change it.")
    return redirect("/money/transactions/?cat=none&range=all")


def refresh_now(request):
    """The one "Update everything" button."""
    if request.method == "POST":
        if start_refresh():
            messages.success(
                request,
                "Updating Shopify, payouts, visitors and Inkthreadable in the background. "
                "Keep using the app; reload in a few minutes for fresh figures.",
            )
        elif is_sync_running():
            messages.error(request, "An update is already running.")
    return redirect(request.POST.get("next") or "/integrations/")
