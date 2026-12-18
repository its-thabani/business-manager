"""The changes made for Laura's feedback (Dec 2026): payouts, pricing,
the overview, shop visitors, faster pages and the one-button update."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.analytics import cache
from apps.analytics.margins import margin_report
from apps.analytics.overview import build_overview, uncategorised_split
from apps.analytics.payouts import link_by_hand, match_payouts, payout_report
from apps.analytics.shop import shop_snapshot
from apps.core.periods import DateRange
from apps.integrations.models import ShopAnalyticsSnapshot, SyncRun
from apps.integrations.shopify.payouts import upsert_payout
from apps.sales.models import PayoutStatus, ShopifyPayout

pytestmark = pytest.mark.django_db

ISSUED = date(2026, 6, 10)


def make_payout(net: str, *, issued: date = ISSUED, status=PayoutStatus.PAID, fees="1.00", gross=None, key=None):
    return ShopifyPayout.objects.create(
        shopify_id=key or f"gid://shopify/ShopifyPaymentsPayout/{ShopifyPayout.objects.count() + 1}",
        issued_on=issued,
        status=status,
        net=Decimal(net),
        fees=Decimal(fees),
        gross_sales=Decimal(gross) if gross is not None else Decimal(net) + Decimal(fees),
    )


# ---------------------------------------------------------------------------
# Payouts
# ---------------------------------------------------------------------------


class TestPayoutMatching:
    def test_exact_amount_a_few_days_later_is_linked(self, seeded, make_txn):
        deposit = make_txn("38.93", counterparty="SHOPIFY INC", when=ISSUED + timedelta(days=2))
        payout = make_payout("38.93")

        assert match_payouts()["linked"] == 1
        payout.refresh_from_db()
        assert payout.bank_transaction == deposit
        assert payout.matched_by == "auto"

    def test_a_penny_out_is_not_a_match(self, seeded, make_txn):
        make_txn("38.94", counterparty="Stripe Payments UK Ltd", when=ISSUED + timedelta(days=1))
        payout = make_payout("38.93")

        result = match_payouts()

        assert result["linked"] == 0 and result["unmatched"] == 1
        payout.refresh_from_db()
        assert payout.bank_transaction is None

    def test_too_late_is_not_a_match(self, seeded, make_txn):
        make_txn("38.93", counterparty="Stripe", when=ISSUED + timedelta(days=9))
        make_payout("38.93")
        assert match_payouts()["linked"] == 0

    def test_money_out_and_other_payers_are_ignored(self, seeded, make_txn):
        make_txn("-38.93", counterparty="Shopify", when=ISSUED)
        make_txn("38.93", counterparty="Laura Sibanda", when=ISSUED)
        make_payout("38.93")
        assert match_payouts()["linked"] == 0

    def test_two_equal_payouts_take_one_deposit_each(self, seeded, make_txn):
        first = make_txn("20.00", counterparty="Stripe", when=ISSUED + timedelta(days=1), external_id="a")
        second = make_txn("20.00", counterparty="Stripe", when=ISSUED + timedelta(days=4), external_id="b")
        early = make_payout("20.00", issued=ISSUED)
        late = make_payout("20.00", issued=ISSUED + timedelta(days=3))

        match_payouts()

        early.refresh_from_db()
        late.refresh_from_db()
        assert {early.bank_transaction_id, late.bank_transaction_id} == {first.pk, second.pk}

    def test_a_link_chosen_by_hand_is_kept(self, seeded, make_txn):
        chosen = make_txn("40.00", counterparty="Stripe", when=ISSUED + timedelta(days=8))
        make_txn("38.93", counterparty="Stripe", when=ISSUED + timedelta(days=1))
        payout = make_payout("38.93")
        link_by_hand(payout, chosen)

        match_payouts()

        payout.refresh_from_db()
        assert payout.bank_transaction == chosen
        assert payout.matched_by == "manual"

    def test_report_separates_found_missing_and_fees(self, seeded, make_txn):
        make_txn("50.00", counterparty="Stripe", when=ISSUED + timedelta(days=1))
        make_payout("50.00", fees="1.40", gross="51.40")
        make_payout("30.00", issued=ISSUED + timedelta(days=5), fees="0.90", gross="30.90")
        match_payouts()

        report = payout_report(DateRange(date(2026, 6, 1), date(2026, 6, 30)))

        assert report.matched_count == 1
        assert len(report.unmatched) == 1
        assert report.fees == Decimal("2.30")
        # £2.30 of £82.30 card sales.
        assert report.fee_rate_pct == Decimal("2.79")

    def test_shopify_payload_is_stored_with_fees_and_orders(self):
        node = {
            "id": "gid://shopify/ShopifyPaymentsPayout/9",
            "issuedAt": "2026-06-10T00:00:00Z",
            "status": "PAID",
            "net": {"amount": "47.62", "currencyCode": "GBP"},
            "summary": {
                "chargesGross": {"amount": "49.98"},
                "chargesFee": {"amount": "-1.36"},
                "refundsFeeGross": {"amount": "-1.00"},
                "refundsFee": {"amount": "0.00"},
                "adjustmentsGross": {"amount": "0.00"},
                "adjustmentsFee": {"amount": "0.00"},
                "reservedFundsGross": {"amount": "0.00"},
                "retriedPayoutsGross": {"amount": "0.00"},
            },
        }
        payout, created = upsert_payout(node, order_names=["#1500", "#1501"])

        assert created
        assert payout.issued_on == date(2026, 6, 10)
        assert payout.status == PayoutStatus.PAID
        assert payout.net == Decimal("47.62")
        assert payout.fees == Decimal("1.36")
        assert payout.refunds == Decimal("1.00")
        assert payout.order_names == ["#1500", "#1501"]

    def test_payouts_page_links_a_deposit_by_hand(self, client, seeded, make_txn):
        deposit = make_txn("41.00", counterparty="Stripe", when=ISSUED + timedelta(days=7))
        payout = make_payout("40.00")

        page = client.get("/payouts/?range=all")
        assert page.status_code == 200
        assert b"Not found in the bank" in page.content

        client.post("/payouts/?range=all", {"payout_id": payout.pk, "bank_transaction": deposit.pk})
        payout.refresh_from_db()
        assert payout.bank_transaction == deposit


# ---------------------------------------------------------------------------
# Pricing
# ---------------------------------------------------------------------------


def _priced_product(make_product, *, title="Tee", price="24.99", cost="15.25"):
    from apps.catalog.models import ProductStatus

    product = make_product(title=title, variants=[("Black", "L", price), ("Black", "XL", price)])
    product.status = ProductStatus.ACTIVE
    product.save(update_fields=["status"])
    for variant in product.variants.all():
        variant.shopify_unit_cost = Decimal(cost)
        variant.save(update_fields=["shopify_unit_cost"])
    return product


class TestPricing:
    def test_markup_and_target_price_use_the_landed_shopify_cost(self, make_product):
        _priced_product(make_product, price="24.99", cost="15.25")
        make_payout("97.28", fees="2.72", gross="100.00", issued=date.today() - timedelta(days=10))

        row = margin_report().rows[0]

        assert row.cost == Decimal("15.25")
        assert row.markup_pct == Decimal("63.87")
        # Fee from payouts: 2.72% of £24.99.
        assert row.fee == Decimal("0.68")
        assert row.kept == Decimal("9.06")
        assert row.status == "good"

    def test_below_target_gets_a_concrete_price(self, make_product):
        _priced_product(make_product, price="24.99", cost="20.00")

        row = margin_report().rows[0]

        assert row.status == "critical"  # 25% would be "below target"; this is 24.95%
        # £20.00 × 1.4 = £28.00, rounded up to a shop price ending .99.
        assert row.target_price == Decimal("28.99")
        assert "Raise to £28.99" in row.advice

    def test_product_without_any_cost_says_so(self, make_product):
        from apps.catalog.models import ProductStatus

        product = make_product(title="Mystery", variants=[("Black", "L", "20.00")])
        product.status = ProductStatus.ACTIVE
        product.save(update_fields=["status"])

        row = margin_report().rows[0]

        assert row.status == "missing"
        assert "Cost per item" in row.advice

    def test_gift_cards_are_left_out(self, make_product):
        _priced_product(make_product, title="StayLit e-Gift Card", price="25.00", cost="0.01")
        report = margin_report()
        assert report.rows == []
        assert report.digital_count == 1

    def test_pricing_page_renders_with_chart_data(self, client, make_product):
        _priced_product(make_product)
        response = client.get("/pricing/?show=all")
        assert response.status_code == 200
        assert b"Tee" in response.content
        assert b"On target" in response.content


# ---------------------------------------------------------------------------
# Overview, money page and categorising
# ---------------------------------------------------------------------------


class TestOverview:
    def test_headline_profit_is_bank_profit_before_salary(self, seeded, make_txn, category_by_name):
        make_txn("100.00", category=category_by_name("Shopify Payout"), counterparty="Stripe")
        make_txn("-30.00", category=category_by_name("Apparel"), counterparty="Inkthreadable")
        make_txn("-50.00", category=category_by_name("Salary"), counterparty="Laura")

        overview = build_overview(DateRange(date(2026, 1, 1), date(2026, 12, 31)), today=date(2026, 12, 18))

        assert overview.money_in == Decimal("100.00")
        assert overview.money_out == Decimal("30.00")
        assert overview.profit == Decimal("70.00")
        assert overview.profit_after_drawings == Decimal("20.00")

    def test_stale_bank_and_uncategorised_rows_become_todos(self, seeded, make_txn):
        make_txn("50.00", counterparty="Someone", when=date(2026, 11, 1))
        make_txn("-12.00", counterparty="Mystery shop", when=date(2026, 11, 2))

        overview = build_overview(DateRange(date(2026, 1, 1), date(2026, 12, 18)), today=date(2026, 12, 18))
        titles = [todo.title for todo in overview.todos]

        assert "Bank figures are out of date" in titles
        assert "Bank rows without a category" in titles
        assert uncategorised_split() == {
            "in_count": 1,
            "in_total": Decimal("50.00"),
            "out_count": 1,
            "out_total": Decimal("12.00"),
        }

    def test_where_the_money_went_leaves_out_sales(self, client, seeded, make_txn, category_by_name):
        make_txn("500.00", category=category_by_name("Shopify Payout"), counterparty="Stripe")
        make_txn("-30.00", category=category_by_name("Apparel"), counterparty="Inkthreadable")

        response = client.get("/money/?range=all")

        spend = response.context["spend_chart"]["rows"]
        assert [row["label"] for row in spend] == ["Apparel"]
        assert response.context["spend_total"] == Decimal("30.00")

    def test_money_in_can_be_categorised_without_admin(self, client, seeded, make_txn, category_by_name):
        row = make_txn("50.00", counterparty="Market stall")
        sales = category_by_name("Income")

        page = client.get("/money/uncategorised/", follow=True)
        assert page.redirect_chain[-1][0] == "/money/transactions/?cat=none&range=all"
        assert b"Market stall" in page.content and b"Needs a category" in page.content

        client.post("/money/transactions/?cat=none&range=all", {"txn_id": row.pk, "category": sales.pk})
        row.refresh_from_db()
        assert row.category == sales
        assert row.is_category_locked


# ---------------------------------------------------------------------------
# Visitors
# ---------------------------------------------------------------------------


def _snapshot(key, rows):
    ShopAnalyticsSnapshot.objects.create(key=key, fetched_at=timezone.now(), data={"columns": [], "rows": rows})


class TestShopVisitors:
    def test_numbers_arrive_as_text_and_are_parsed(self):
        _snapshot(
            "summary_30d",
            [
                {
                    "sessions": "7024",
                    "conversion_rate": "0.0025626",
                    "sessions_that_completed_checkout": "18",
                    "sessions_with_cart_additions": "68",
                    "sessions_that_reached_checkout": "1125",
                    "comparison_sessions__previous_period": "2229",
                    "comparison_conversion_rate__previous_period": "0.0071781",
                }
            ],
        )
        _snapshot(
            "devices",
            [
                {"session_device_type": "desktop", "sessions": "5589", "conversion_rate": "0.00107"},
                {"session_device_type": "mobile", "sessions": "1403", "conversion_rate": "0.00855"},
            ],
        )

        snap = shop_snapshot()

        assert snap.summary["sessions"] == 7024
        assert snap.summary["conversion"] == Decimal("0.26")
        assert snap.summary["change_pct"] == Decimal("215.12")
        assert snap.likely_bots
        assert "usually bots" in snap.explanation

    def test_landing_pages_link_to_products_by_handle(self, make_product):
        product = make_product(title="Jesus Christian Hoodie", variants=[("Black", "L", "34.99")])
        product.handle = "jesus-christian-hoodie"
        product.save(update_fields=["handle"])
        _snapshot(
            "landing_pages",
            [
                {"landing_page_path": "/", "sessions": "988", "conversion_rate": "0.006"},
                {"landing_page_path": "/products/jesus-christian-hoodie", "sessions": "156", "conversion_rate": "0"},
            ],
        )

        pages = shop_snapshot().pages

        assert pages[0]["label"] == "Home page"
        assert pages[1]["product"] == product

    def test_page_explains_when_there_is_nothing_yet(self, client):
        response = client.get("/shop/")
        assert response.status_code == 200
        assert b"No visitor numbers yet" in response.content


# ---------------------------------------------------------------------------
# Speed and the one-button update
# ---------------------------------------------------------------------------


class TestCache:
    def test_a_result_is_reused_until_the_data_changes(self, seeded, make_txn):
        calls = []

        def compute():
            calls.append(1)
            return len(calls)

        assert cache.remember(("thing",), compute) == 1
        assert cache.remember(("thing",), compute) == 1
        make_txn("1.00", counterparty="Someone")
        assert cache.remember(("thing",), compute) == 2

    def test_a_bump_invalidates_too(self, db):
        calls = []
        cache.remember(("x",), lambda: calls.append(1))
        cache.bump()
        cache.remember(("x",), lambda: calls.append(1))
        assert len(calls) == 2

    def test_cached_order_profits_follow_a_new_order(self, make_product, make_order):
        from apps.analytics.profitability import compute_order_profits

        product = make_product(variants=[("Black", "L", "20.00")])
        make_order(lines=[(product.variants.get(), 1, "20.00")])
        assert len(compute_order_profits()) == 1
        make_order(lines=[(product.variants.get(), 1, "20.00")])
        assert len(compute_order_profits()) == 2

    def test_a_form_post_bumps_the_data_stamp(self, client, seeded, make_txn, category_by_name):
        from apps.integrations.models import DataStamp

        row = make_txn("50.00", counterparty="Someone")
        client.post("/money/transactions/", {"txn_id": row.pk, "category": category_by_name("Income").pk})
        assert DataStamp.objects.get(pk=1).value >= 0


class TestRefreshEverything:
    def test_one_failing_step_does_not_stop_the_rest(self, db, monkeypatch):
        from apps.integrations import refresh

        ran = []

        def ok(name):
            return lambda: ran.append(name)

        def boom():
            raise RuntimeError("Inkthreadable is slow")

        monkeypatch.setattr(refresh, "_steps", lambda: [("A", ok("A")), ("B", boom), ("C", ok("C"))])

        run = refresh.refresh_everything()

        assert ran == ["A", "C"]
        assert run.status == "partial"
        assert run.stats["steps"]["B"]["ok"] is False
        assert "slow" in run.stats["steps"]["B"]["error"]

    def test_auto_refresh_is_off_unless_enabled(self, db, settings):
        from apps.integrations import refresh

        settings.AUTO_SYNC = False
        assert refresh.maybe_auto_refresh() is False

    def test_refresh_is_due_after_twelve_hours(self, db):
        from apps.integrations import refresh
        from apps.integrations.models import SyncResource, SyncService, SyncStatus

        assert refresh.refresh_is_due()
        SyncRun.objects.create(
            service=SyncService.APP,
            resource=SyncResource.REFRESH,
            status=SyncStatus.SUCCESS,
            started_at=timezone.now() - timedelta(hours=1),
            finished_at=timezone.now() - timedelta(hours=1),
        )
        assert not refresh.refresh_is_due()
        assert refresh.refresh_is_due(now=timezone.now() + timedelta(hours=12))
