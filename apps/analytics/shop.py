"""Shop visitors, in plain words, from the stored ShopifyQL snapshots.

Reads only what ``apps.integrations.shopify.analytics`` saved, so the Shop
page never waits on Shopify. Numbers arrive as strings; they are parsed here
once.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from apps.catalog.models import Product
from apps.core.money import pct_change, quantise
from apps.integrations.models import ShopAnalyticsSnapshot

REFERRER_LABELS = {
    "direct": "Typed in or bookmarked (direct)",
    "search": "Google and other search",
    "social": "Social media",
    "email": "Email",
    "unknown": "Unknown",
    None: "Not recorded",
}
DEVICE_LABELS = {"desktop": "Computer", "mobile": "Phone", "tablet": "Tablet", None: "Not recorded"}


def _int(value) -> int:
    try:
        return int(Decimal(str(value)))
    except (InvalidOperation, TypeError, ValueError):
        return 0


def _pct(value) -> Decimal | None:
    try:
        return quantise(Decimal(str(value)) * 100)
    except (InvalidOperation, TypeError, ValueError):
        return None


@dataclass
class ShopSnapshot:
    fetched_at: datetime | None = None
    errors: dict[str, str] = field(default_factory=dict)
    summary: dict | None = None
    months: list[dict] = field(default_factory=list)
    pages: list[dict] = field(default_factory=list)
    referrers: list[dict] = field(default_factory=list)
    devices: list[dict] = field(default_factory=list)

    @property
    def has_data(self) -> bool:
        return self.summary is not None

    @property
    def likely_bots(self) -> bool:
        """A jump in visits with no matching jump in buyers, mostly desktop direct traffic."""
        if not self.summary or not self.devices:
            return False
        desktop = next((d for d in self.devices if d["key"] == "desktop"), None)
        mobile = next((d for d in self.devices if d["key"] == "mobile"), None)
        if not desktop or not mobile or not desktop["sessions"]:
            return False
        share = desktop["sessions"] / max(self.summary["sessions"], 1)
        return (
            share > 0.6
            and (desktop["conversion"] or 0) * 3 < (mobile["conversion"] or 0)
            and (self.summary["change_pct"] or 0) > 50
        )

    @property
    def headline(self) -> str:
        if not self.summary:
            return "No visitor numbers yet"
        s = self.summary
        text = f"{s['sessions']:,} visits in the last 30 days"
        if s["change_pct"] is not None:
            direction = "up" if s["change_pct"] >= 0 else "down"
            text += f", {direction} {abs(s['change_pct']):.0f}%"
        return text

    @property
    def explanation(self) -> str:
        if not self.summary:
            return ""
        s = self.summary
        text = f"{s['orders']} of them bought something ({s['conversion']}%)."
        if self.likely_bots:
            mobile = next(d for d in self.devices if d["key"] == "mobile")
            text += (
                " Most of the extra visits are from computers typing the address directly and almost never buy. "
                "That pattern is usually bots, not people. "
                f"Phone visitors buy at {mobile['conversion']}%, a better guide to real interest."
            )
        return text


def _rows(snapshot: ShopAnalyticsSnapshot | None) -> list[dict]:
    if snapshot is None:
        return []
    return list((snapshot.data or {}).get("rows") or [])


def _product_links(paths: list[str]) -> dict[str, Product]:
    handles = {path.split("/products/", 1)[1].strip("/") for path in paths if path and "/products/" in path}
    return {p.handle: p for p in Product.objects.filter(handle__in=handles)} if handles else {}


def shop_snapshot() -> ShopSnapshot:
    stored = {row.key: row for row in ShopAnalyticsSnapshot.objects.all()}
    out = ShopSnapshot()
    if not stored:
        return out
    out.fetched_at = max((row.fetched_at for row in stored.values() if row.fetched_at), default=None)
    out.errors = {key: row.error for key, row in stored.items() if row.error}

    summary = _rows(stored.get("summary_30d"))
    if summary:
        row = summary[0]
        sessions = _int(row.get("sessions"))
        previous = _int(row.get("comparison_sessions__previous_period"))
        out.summary = {
            "sessions": sessions,
            "previous_sessions": previous,
            "change_pct": pct_change(Decimal(sessions), Decimal(previous)) if previous else None,
            "conversion": _pct(row.get("conversion_rate")),
            "previous_conversion": _pct(row.get("comparison_conversion_rate__previous_period")),
            "orders": _int(row.get("sessions_that_completed_checkout")),
            "added_to_cart": _int(row.get("sessions_with_cart_additions")),
            "reached_checkout": _int(row.get("sessions_that_reached_checkout")),
        }

    for row in _rows(stored.get("sessions_monthly")):
        try:
            month = date.fromisoformat(str(row.get("month"))[:10])
        except ValueError:
            continue
        out.months.append(
            {"label": month.strftime("%b %Y"), "sessions": _int(row.get("sessions")), "conversion": _pct(row.get("conversion_rate"))}
        )
    out.months.sort(key=lambda m: datetime.strptime(m["label"], "%b %Y"))

    page_rows = _rows(stored.get("landing_pages"))
    products = _product_links([row.get("landing_page_path") or "" for row in page_rows])
    for row in page_rows:
        path = row.get("landing_page_path") or ""
        product = None
        if "/products/" in path:
            product = products.get(path.split("/products/", 1)[1].strip("/"))
        out.pages.append(
            {
                "path": path,
                "label": _page_label(path, product),
                "sessions": _int(row.get("sessions")),
                "conversion": _pct(row.get("conversion_rate")),
                "product": product,
            }
        )

    for row in _rows(stored.get("referrers")):
        key = row.get("referrer_source")
        out.referrers.append(
            {
                "key": key,
                "label": REFERRER_LABELS.get(key, str(key).title()),
                "sessions": _int(row.get("sessions")),
                "conversion": _pct(row.get("conversion_rate")),
            }
        )
    for row in _rows(stored.get("devices")):
        key = row.get("session_device_type")
        out.devices.append(
            {
                "key": key,
                "label": DEVICE_LABELS.get(key, str(key).title()),
                "sessions": _int(row.get("sessions")),
                "conversion": _pct(row.get("conversion_rate")),
            }
        )
    return out


def _page_label(path: str, product: Product | None) -> str:
    if product is not None:
        return product.title
    if path in ("", "/"):
        return "Home page"
    tail = path.rstrip("/").rsplit("/", 1)[-1].replace("-", " ")
    if path.startswith("/collections/"):
        return f"Collection: {tail.title()}"
    if path.startswith("/blogs/"):
        return f"Blog: {tail.capitalize()}"
    if path.startswith("/products/"):
        return tail.capitalize()
    return path
