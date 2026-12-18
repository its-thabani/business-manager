"""Printer bills: Inkthreadable charges in the bank matched to their invoices."""

from __future__ import annotations

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from apps.analytics.reconciliation import (
    apply_suggestions,
    clear_link,
    confirm_link,
    confirm_suggestion,
    find_live_suggestion,
    reconcile,
)
from apps.analytics.cache import remember
from apps.core.periods import PRESETS
from apps.finance.models import CashLink, CashLinkKind
from apps.web.views import _requested_range


def reconciliation(request):
    date_range, preset = _requested_range(request)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "suggest":
            result = apply_suggestions()
            messages.success(
                request,
                (
                    f"Suggestions written: {result['created']} new, "
                    f"{result['updated']} updated, {result['skipped']} confirmed left alone."
                ),
            )
        elif action == "confirm" and request.POST.get("link_id"):
            confirm_link(get_object_or_404(CashLink, pk=request.POST["link_id"]))
            messages.success(request, "Match confirmed.")
        elif action == "confirm" and request.POST.get("transaction_id"):
            suggestion = find_live_suggestion(
                int(request.POST["transaction_id"]),
                request.POST.get("kind") or CashLinkKind.SHOPIFY_DAY,
            )
            if suggestion is None:
                messages.error(request, "That match is no longer available.")
            else:
                confirm_suggestion(suggestion)
                messages.success(request, "Match confirmed.")
        elif action == "confirm_all":
            result = apply_suggestions()
            CashLink.objects.filter(confidence="suggested", kind=CashLinkKind.SUPPLIER_ORDER).update(
                confidence="confirmed"
            )
            messages.success(
                request,
                f"Confirmed every current suggestion ({result['created'] + result['updated']} rows).",
            )
        elif action == "clear" and request.POST.get("link_id"):
            clear_link(get_object_or_404(CashLink, pk=request.POST["link_id"]))
            messages.success(request, "Match cleared.")
        query = request.GET.urlencode()
        return redirect(f"{request.path}?{query}" if query else request.path)

    report = remember(("reconcile", date_range.start, date_range.end), lambda: reconcile(date_range))
    return render(
        request,
        "web/reconciliation.html",
        {
            "nav": "reconciliation",
            "date_range": date_range,
            "presets": PRESETS,
            "selected_preset": preset,
            "report": report,
            "suggested": [row for row in report.supplier_matches if not row.is_confirmed],
            "confirmed": [row for row in report.supplier_matches if row.is_confirmed],
        },
    )
