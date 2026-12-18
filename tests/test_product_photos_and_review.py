"""Product photos from Shopify and the "Prices to review" list."""

from __future__ import annotations

from decimal import Decimal

import pytest

from apps.analytics.margins import FeeRate, MarginReport, ProductMargin, review_queue
from apps.catalog.models import Product
from apps.integrations.models import SyncResource, SyncRun, SyncService, SyncStatus
from apps.integrations.shopify import sync as shopify_sync
from tests.test_sync import product_payload

PHOTO = "https://cdn.shopify.com/s/files/1/tee_240x240.jpg?v=1"


@pytest.mark.django_db
class TestPhotos:
    def test_featured_photo_is_stored(self):
        payload = product_payload()
        payload["featuredMedia"] = {"preview": {"image": {"url": PHOTO, "altText": "A black tee"}}}
        product, _ = shopify_sync.upsert_product(payload)
        assert product.image_url == PHOTO
        assert product.image_alt == "A black tee"

    def test_product_without_media_has_no_photo(self):
        product, _ = shopify_sync.upsert_product({**product_payload(), "featuredMedia": None})
        assert product.image_url == ""

    def test_first_sync_after_upgrade_rereads_every_product(self, monkeypatch):
        from datetime import timedelta

        from django.utils import timezone

        SyncRun.objects.create(
            service=SyncService.SHOPIFY, resource=SyncResource.PRODUCTS, status=SyncStatus.SUCCESS,
            cursor="2026-12-01T00:00:00Z", stats={}, started_at=timezone.now() - timedelta(days=1),
        )
        seen = []

        class Client:
            def iter_products(self, *, updated_after=None):
                seen.append(updated_after)
                return iter([product_payload()])

            def count_products(self):
                return 0

        shopify_sync.sync_products(Client())
        shopify_sync.sync_products(Client())
        assert seen[0] is None  # full re-read once, for the photos
        assert seen[1] == "2026-06-01T10:00:00Z"  # then incremental again
        assert SyncRun.objects.filter(resource=SyncResource.PRODUCTS).first().stats.get("images") is True

    def test_pricing_shows_the_photo(self, client, make_product):
        from tests.test_laura_feedback import _priced_product

        product = _priced_product(make_product, title="Photo Tee")
        Product.objects.filter(pk=product.pk).update(image_url=PHOTO)
        assert PHOTO.encode() in client.get("/pricing/?show=all").content


def _row(make_product, title, *, price, cost, status, units, target_price=None, recent=None, kept=None):
    product = make_product(title=title)
    Product.objects.filter(pk=product.pk).update(shopify_id=f"gid://shopify/Product/{product.pk}")
    product.refresh_from_db()
    return ProductMargin(
        product=product, price=Decimal(price), price_low=Decimal(price), price_high=Decimal(price),
        cost=Decimal(cost) if cost else None, kept=Decimal(kept) if kept else None,
        markup_pct=Decimal("4") if cost else None, target_price=Decimal(target_price) if target_price else None,
        units_12m=units, recent_actual_cost=Decimal(recent) if recent else None, status=status,
    )


@pytest.mark.django_db
class TestReviewQueue:
    def _report(self, rows):
        return MarginReport(rows=rows, target=Decimal("40"), fee_rate=FeeRate(Decimal("2.7"), Decimal("0"), "test"),
                            postage=Decimal("3.15"))

    def test_order_and_kinds(self, make_product):
        rows = [
            _row(make_product, "Missing", price="20.00", cost=None, status="missing", units=1),
            _row(make_product, "Small raise", price="24.99", cost="20.00", status="warning", units=1,
                 target_price="27.99", kept="4.40"),
            _row(make_product, "Big raise", price="36.99", cost="35.57", status="critical", units=3,
                 target_price="49.99", kept="0.41"),
            _row(make_product, "Drifted", price="44.99", cost="23.81", status="good", units=3, recent="38.26"),
            _row(make_product, "Fine", price="24.99", cost="15.00", status="good", units=9),
            _row(make_product, "Not sold", price="10.00", cost="9.90", status="critical", units=0, target_price="13.99"),
        ]
        queue = review_queue(self._report(rows))
        assert [(i.row.product.title, i.kind) for i in queue] == [
            ("Big raise", "raise"), ("Small raise", "raise"), ("Drifted", "cost"), ("Missing", "missing"),
        ]
        big = queue[0]
        assert big.new_price == Decimal("49.99") and big.extra_per_sale == Decimal("13.00")
        assert big.extra_12m == Decimal("39.00")
        # £49.99 − £35.57 − 2.7% fee (£1.35) = £13.07.
        assert "£13.07 at the new price" in big.detail

    def test_out_of_date_cost_prices_from_what_the_printer_charged(self, make_product):
        rows = [_row(make_product, "Hoodie", price="44.99", cost="23.81", status="good", units=3, recent="38.26")]
        item = review_queue(self._report(rows))[0]
        # £38.26 × 1.4 = £53.56 → £53.99.
        assert item.new_price == Decimal("53.99")
        assert "Update it to about £38.26" in item.detail

    def test_pricing_page_links_each_item_to_shopify_admin(self, client, settings, make_product, monkeypatch):
        from apps.web import pages

        rows = [_row(make_product, "Big raise", price="36.99", cost="35.57", status="critical", units=3,
                     target_price="49.99", kept="0.41")]
        monkeypatch.setattr(pages, "margin_report", lambda today=None: self._report(rows))
        settings.SHOPIFY = {**getattr(settings, "SHOPIFY", {}), "STORE": "example-shop.myshopify.com"}
        page = client.get("/pricing/")
        product = rows[0].product
        assert f"https://admin.shopify.com/store/example-shop/products/{product.pk}".encode() in page.content
        assert b"1 price to review" in page.content
        assert b"data-done-key" in page.content
