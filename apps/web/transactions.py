"""Every bank row, in and out, with its category one click away.

The bank is the source of truth for profit, so this is where any figure can
be corrected: a transfer filed as salary, a payment that went out and came
back, a refund filed as a sale. A category chosen here is locked: a new
Monzo upload, "Apply rules" or "Update now" never changes it. "Let the rules
decide" hands the row back to the rules.
"""

from __future__ import annotations

from decimal import Decimal

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render

from apps.core.money import ZERO, quantise
from apps.core.periods import PRESETS, requested_range
from apps.finance.categorisation import categorise
from apps.finance.models import BankTransaction, Category, CategoryKind, CategorySource
from apps.web.exports import csv_response, money_cell, wants_csv

PAGE_SIZE = 100

# How each kind of category counts, in her words.
COUNTS_AS = {
    CategoryKind.REVENUE: "Sales",
    CategoryKind.COGS: "Cost of sales",
    CategoryKind.SHIPPING: "Cost of sales",
    CategoryKind.FEES: "Cost of sales",
    CategoryKind.OPERATING: "Running cost",
    CategoryKind.DISTRIBUTION: "Owner pay or giving · not in profit",
    CategoryKind.TRANSFER: "Not in profit",
    CategoryKind.EXCLUDED: "Not in profit",
}

GROUPS = [
    ("Money in from the shop", (CategoryKind.REVENUE,)),
    ("Cost of sales", (CategoryKind.COGS, CategoryKind.SHIPPING, CategoryKind.FEES)),
    ("Running costs", (CategoryKind.OPERATING,)),
    ("Owner pay and giving (not in profit)", (CategoryKind.DISTRIBUTION,)),
    ("Left out of profit", (CategoryKind.TRANSFER, CategoryKind.EXCLUDED)),
]

DIRECTIONS = {"all": "In and out", "in": "Money in", "out": "Money out"}


def counts_as(txn: BankTransaction) -> str:
    if txn.category is None:
        return "Not in profit until categorised"
    if txn.category.kind == CategoryKind.REVENUE and txn.amount < 0:
        return "Refund · reduces sales"
    return COUNTS_AS.get(txn.category.kind, "")


def _category_groups() -> list[tuple[str, list[Category]]]:
    categories = list(Category.objects.filter(is_active=True).order_by("sort_order", "name"))
    return [(label, [c for c in categories if c.kind in kinds]) for label, kinds in GROUPS]


def _apply(request) -> None:
    txn = get_object_or_404(BankTransaction, pk=request.POST.get("txn_id"))
    raw = (request.POST.get("category") or "").strip()
    if raw == "auto":
        txn.set_manual_category(None, lock=False)
        categorise(BankTransaction.objects.filter(pk=txn.pk), record_run=False)
        txn.refresh_from_db()
        now = txn.category.name if txn.category else "no category"
        messages.success(request, f"{txn.display_name}: the rules decide again ({now}).")
        return
    category = get_object_or_404(Category, pk=raw, is_active=True) if raw else None
    if category == txn.category and txn.is_category_locked:
        return
    txn.set_manual_category(category)
    if category is None:
        messages.success(request, f"{txn.display_name} has no category. It is left out of profit.")
    elif category.kind in CategoryKind.outside_pnl():
        messages.success(request, f"{txn.display_name} is now {category.name}, left out of profit. Locked.")
    else:
        messages.success(request, f"{txn.display_name} is now {category.name}. Locked: syncs and rules won't change it.")


def _filtered(request, date_range):
    rows = BankTransaction.objects.in_range(date_range).select_related("category", "matched_rule__category")
    direction = request.GET.get("dir", "all")
    if direction not in DIRECTIONS:
        direction = "all"
    if direction == "in":
        rows = rows.filter(amount__gt=0)
    elif direction == "out":
        rows = rows.filter(amount__lt=0)

    cat = request.GET.get("cat", "")
    if cat == "none":
        rows = rows.filter(category__isnull=True)
    elif cat == "outside":
        rows = rows.filter(
            Q(category__kind__in=CategoryKind.outside_pnl() + (CategoryKind.DISTRIBUTION,))
        )
    elif cat == "mine":
        rows = rows.filter(is_category_locked=True, category_source=CategorySource.MANUAL)
    elif cat.isdigit():
        rows = rows.filter(category_id=int(cat))
    else:
        cat = ""

    query = (request.GET.get("q") or "").strip()
    if query:
        text = Q(counterparty__icontains=query) | Q(description__icontains=query) | Q(notes__icontains=query)
        try:
            amount = Decimal(query.replace("£", "").replace(",", ""))
            text |= Q(amount=amount) | Q(amount=-amount)
        except ArithmeticError:
            pass
        rows = rows.filter(text)
    return rows, direction, cat, query


def transactions(request):
    if request.method == "POST":
        _apply(request)
        query = request.GET.urlencode()
        anchor = f"#t{request.POST.get('txn_id')}" if request.POST.get("txn_id", "").isdigit() else ""
        return redirect(f"{request.path}?{query}{anchor}" if query else f"{request.path}{anchor}")

    earliest = BankTransaction.objects.order_by("occurred_on").values_list("occurred_on", flat=True).first()
    date_range, preset = requested_range(request.GET, earliest=earliest)
    rows, direction, cat, query = _filtered(request, date_range)
    rows = rows.order_by("-occurred_on", "-occurred_at", "-pk")

    if wants_csv(request):
        return csv_response(
            "transactions.csv",
            ["Date", "Who", "Description", "Amount", "Category", "Counts as", "Set by"],
            [
                [
                    txn.occurred_on.isoformat(),
                    txn.counterparty,
                    txn.description,
                    money_cell(txn.amount),
                    txn.category.name if txn.category else "",
                    counts_as(txn),
                    txn.get_category_source_display(),
                ]
                for txn in rows
            ],
        )

    totals = rows.aggregate(
        n=Count("pk"),
        money_in=Sum("amount", filter=Q(amount__gt=0)),
        money_out=Sum("amount", filter=Q(amount__lt=0)),
        left_out=Count(
            "pk",
            filter=Q(category__isnull=True)
            | Q(category__kind__in=CategoryKind.outside_pnl() + (CategoryKind.DISTRIBUTION,)),
        ),
    )
    page = Paginator(rows, PAGE_SIZE).get_page(request.GET.get("page"))
    for txn in page.object_list:
        txn.counts_as = counts_as(txn)
        txn.outside = txn.category is None or txn.category.kind in (
            CategoryKind.outside_pnl() + (CategoryKind.DISTRIBUTION,)
        )

    keep = request.GET.copy()
    keep.pop("page", None)
    groups = _category_groups()
    return render(
        request,
        "web/transactions.html",
        {
            "nav": "transactions",
            "date_range": date_range,
            "presets": PRESETS,
            "selected_preset": preset,
            "page": page,
            "groups": groups,
            "directions": DIRECTIONS,
            "direction": direction,
            "cat": cat,
            "query": query,
            "keep_query": keep.urlencode(),
            "post_query": request.GET.urlencode(),
            "totals": {
                "n": totals["n"] or 0,
                "money_in": quantise(totals["money_in"] or ZERO),
                "money_out": quantise(-(totals["money_out"] or ZERO)),
                "left_out": totals["left_out"] or 0,
            },
            "uncategorised": BankTransaction.objects.filter(category__isnull=True).count(),
        },
    )
