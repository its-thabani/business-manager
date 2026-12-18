"""The Transactions page, the Ignore / Between my accounts categories, and the health strip."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from apps.analytics.cashflow import Mode, compute_cash_metrics
from apps.analytics.overview import Health, build_health
from apps.core.periods import DateRange
from apps.finance.categorisation import categorise
from apps.finance.importers import import_monzo_csv
from apps.finance.models import BankTransaction, CategorySource

YEAR = DateRange(date(2026, 1, 1), date(2026, 12, 31))

HEADER = (
    "Transaction ID,Date,Time,Type,Name,Emoji,Category,Amount,Currency,Local amount,"
    "Local currency,Notes and #tags,Address,Receipt,Description,Category split,"
    "Money Out,Money In,Balance,Balance currency\n"
)
TRANSFER_ROW = (
    "mm_transfer_1,01/11/2026,09:00:00,Faster payment,A Friend,,Transfers,-500.00,GBP,"
    "-500.00,GBP,,,,Salary,,-500.00,,1000.00,GBP"
)


@pytest.mark.django_db
class TestCategoriesOutsideProfit:
    def test_ignore_and_between_accounts_exist_and_stay_out_of_profit(self, seeded, make_txn, category_by_name):
        make_txn("100.00", category=category_by_name("Shopify Payout"), when=date(2026, 3, 1))
        make_txn("-40.00", category=category_by_name("Apparel"), when=date(2026, 3, 2))
        before = compute_cash_metrics(YEAR, mode=Mode.STANDARD).net_profit_excluding_distributions

        make_txn("-2000.00", category=category_by_name("Ignore"), when=date(2026, 3, 3))
        make_txn("2000.20", category=category_by_name("Ignore"), when=date(2026, 3, 4))
        make_txn("-9000.00", category=category_by_name("Between my accounts"), when=date(2026, 3, 5))

        after = compute_cash_metrics(YEAR, mode=Mode.STANDARD)
        assert after.net_profit_excluding_distributions == before == Decimal("60.00")
        assert after.net_profit == Decimal("60.00")

    def test_tithe_is_not_part_of_profit(self, seeded, make_txn, category_by_name):
        make_txn("100.00", category=category_by_name("Shopify Payout"), when=date(2026, 3, 1))
        make_txn("-10.00", category=category_by_name("Tithe"), when=date(2026, 3, 2))
        metrics = compute_cash_metrics(YEAR, mode=Mode.STANDARD)
        assert metrics.net_profit_excluding_distributions == Decimal("100.00")
        assert metrics.distributions == Decimal("10.00")

    def test_spreadsheet_comparison_still_leaves_out_ignore(self, seeded, make_txn, category_by_name):
        make_txn("100.00", category=category_by_name("Income"), when=date(2026, 3, 1))
        make_txn("-500.00", category=category_by_name("Ignore"), when=date(2026, 3, 2))
        make_txn("-300.00", category=category_by_name("Between my accounts"), when=date(2026, 3, 2))
        legacy = compute_cash_metrics(YEAR, mode=Mode.LEGACY)
        assert legacy.revenue == Decimal("100.00")
        assert legacy.operating_expenses == Decimal("0.00")


@pytest.mark.django_db
class TestTransactionsPage:
    def test_lists_money_in_and_out(self, client, seeded, make_txn, category_by_name):
        make_txn("25.00", counterparty="Market stall", when=date(2026, 5, 1))
        make_txn("-12.00", counterparty="Canva", category=category_by_name("Software"), when=date(2026, 5, 2))
        page = client.get("/money/transactions/?range=all")
        assert page.status_code == 200
        assert b"Market stall" in page.content and b"Canva" in page.content

    def test_filters(self, client, seeded, make_txn, category_by_name):
        make_txn("25.00", counterparty="Market stall", when=date(2026, 5, 1))
        make_txn("-12.00", counterparty="Canva", category=category_by_name("Software"), when=date(2026, 5, 2))
        make_txn("-9.00", counterparty="Savings", category=category_by_name("Between my accounts"), when=date(2026, 5, 3))

        assert b"Canva" not in client.get("/money/transactions/?range=all&dir=in").content
        assert b"Market stall" not in client.get("/money/transactions/?range=all&dir=out").content
        none = client.get("/money/transactions/?range=all&cat=none").content
        assert b"Market stall" in none and b"Canva" not in none
        outside = client.get("/money/transactions/?range=all&cat=outside").content
        assert b"Savings" in outside and b"Canva" not in outside
        by_amount = client.get("/money/transactions/?range=all&q=12.00").content
        assert b"Canva" in by_amount and b"Market stall" not in by_amount

    def test_csv(self, client, seeded, make_txn):
        make_txn("-12.00", counterparty="Canva", when=date(2026, 5, 2))
        response = client.get("/money/transactions/?range=all&export=csv")
        assert response["Content-Type"].startswith("text/csv")
        assert b"Canva" in response.content

    def test_choosing_a_category_locks_it(self, client, seeded, make_txn, category_by_name):
        row = make_txn("-2000.00", counterparty="Someone", description="Salary", when=date(2026, 11, 24))
        ignore = category_by_name("Ignore")
        response = client.post("/money/transactions/?range=all", {"txn_id": row.pk, "category": ignore.pk})
        assert response.status_code == 302 and response["Location"].endswith(f"#t{row.pk}")
        row.refresh_from_db()
        assert row.category == ignore
        assert row.is_category_locked and row.category_source == CategorySource.MANUAL

    def test_let_the_rules_decide_unlocks(self, client, seeded, make_txn, category_by_name):
        row = make_txn("-30.00", counterparty="Facebook", when=date(2026, 6, 1))
        row.set_manual_category(category_by_name("Ignore"))
        client.post("/money/transactions/", {"txn_id": row.pk, "category": "auto"})
        row.refresh_from_db()
        assert not row.is_category_locked
        assert row.category == category_by_name("Marketing")
        assert row.category_source == CategorySource.RULE

    def test_old_needs_a_category_address_redirects(self, client, seeded):
        response = client.get("/money/uncategorised/")
        assert response.status_code == 302
        assert response["Location"] == "/money/transactions/?cat=none&range=all"


@pytest.mark.django_db
class TestCorrectionsSurvive:
    def test_rules_and_reupload_keep_a_hand_set_category(self, tmp_path, seeded, account, category_by_name):
        path = tmp_path / "monzo.csv"
        path.write_text(HEADER + TRANSFER_ROW + "\n", encoding="utf-8")
        import_monzo_csv(path, account=account)
        row = BankTransaction.objects.get(external_id="mm_transfer_1")
        between = category_by_name("Between my accounts")
        row.set_manual_category(between)

        categorise()
        report = import_monzo_csv(path, account=account)

        assert report.created == 0
        row.refresh_from_db()
        assert row.category == between and row.is_category_locked


class TestHealth:
    def test_break_even_rounds_up(self):
        health = Health(orders_per_month=Decimal("10.5"), kept_per_order=Decimal("19.00"),
                        running_costs_per_month=Decimal("125.00"))
        assert health.break_even_orders == 7
        assert health.break_even_status == "good"
        assert health.left_after_running_costs == Decimal("74.50")

    def test_not_covered(self):
        health = Health(orders_per_month=Decimal("5"), kept_per_order=Decimal("19.00"),
                        running_costs_per_month=Decimal("125.00"))
        assert health.break_even_status == "critical"
        assert health.left_after_running_costs < 0

    def test_orders_trend(self):
        assert Health(orders_per_month=Decimal("10"), orders_per_month_last_year=Decimal("25")).orders_status == "critical"
        assert Health(orders_per_month=Decimal("22"), orders_per_month_last_year=Decimal("25")).orders_status == "neutral"
        assert Health(orders_per_month=Decimal("30"), orders_per_month_last_year=Decimal("25")).orders_status == "good"
        assert Health(orders_per_month=Decimal("10")).orders_change_pct is None

    @pytest.mark.django_db
    def test_build_health_from_data(self, seeded, make_txn, category_by_name, make_product, make_order):
        make_txn("-120.00", category=category_by_name("Software"), when=date(2026, 3, 1))
        make_txn("-120.00", category=category_by_name("Software"), when=date(2026, 4, 1))
        product = make_product()
        variant = product.variants.first()
        make_order(lines=[(variant, 1, "20.00")], when=date(2026, 3, 10))
        make_order(lines=[(variant, 1, "20.00")], when=date(2026, 4, 10))
        span = DateRange(date(2026, 3, 1), date(2026, 4, 30))
        bank = compute_cash_metrics(span, mode=Mode.STANDARD)
        from apps.analytics.profitability import compute_order_profits

        health = build_health(span, bank, compute_order_profits(span), today=date(2026, 5, 1),
                              last_bank_date=date(2026, 4, 30))
        # Counted from the first sale (10 Mar), not the start of the range.
        assert health.orders_per_month == Decimal("1.2")
        assert health.running_costs_per_month == Decimal("119.76")
        assert health.orders_per_month_last_year is None
        assert len(health.orders_by_month) == 12


@pytest.mark.django_db
class TestBankCorrectsSpreadsheetCopies:
    ROW = (
        "mm_usd_1,05/08/2026,10:28:00,Card payment,Namecheap,,Bills,-7.44,GBP,"
        "-9.98,USD,,,,NAME-CHEAP.COM PHOENIX USA,,-7.44,,986.90,GBP"
    )

    def test_monzo_figures_replace_a_spreadsheet_copy(self, tmp_path, seeded, account, category_by_name):
        from apps.finance.models import TransactionSource

        hosting = category_by_name("Store Hosting")
        copy = BankTransaction.objects.create(
            account=account, source=TransactionSource.LEGACY_TRANSACTIONS, external_id="mm_usd_1",
            fingerprint=BankTransaction.build_fingerprint(
                account_id=account.pk, external_id="mm_usd_1", occurred_on=date(2026, 8, 5),
                amount=Decimal("-9.98"), counterparty="Namecheap", description="",
            ),
            occurred_on=date(2026, 8, 5), amount=Decimal("-9.98"), counterparty="Namecheap",
            category=hosting, category_source=CategorySource.IMPORTED, is_category_locked=True,
        )
        path = tmp_path / "monzo.csv"
        path.write_text(HEADER + self.ROW + "\n", encoding="utf-8")

        report = import_monzo_csv(path, account=account)

        assert report.created == 0 and report.duplicates == 1
        assert report.corrected == [(date(2026, 8, 5), "Namecheap", Decimal("-9.98"), Decimal("-7.44"))]
        copy.refresh_from_db()
        assert copy.amount == Decimal("-7.44")
        assert copy.balance_after == Decimal("986.90")
        assert copy.source == TransactionSource.MONZO_CSV
        assert copy.category == hosting

        # A second upload finds nothing left to correct.
        assert import_monzo_csv(path, account=account).corrected == []

    def test_rows_from_monzo_itself_are_never_rewritten(self, tmp_path, seeded, account):
        path = tmp_path / "monzo.csv"
        path.write_text(HEADER + self.ROW + "\n", encoding="utf-8")
        import_monzo_csv(path, account=account)
        changed = self.ROW.replace("-7.44,GBP,", "-8.00,GBP,", 1)
        path.write_text(HEADER + changed + "\n", encoding="utf-8")
        report = import_monzo_csv(path, account=account)
        assert report.corrected == []
        assert BankTransaction.objects.get(external_id="mm_usd_1").amount == Decimal("-7.44")


@pytest.mark.django_db
class TestCacheDuringSync:
    def test_figures_stay_put_while_a_sync_runs_but_hand_edits_show(self, seeded, make_txn, category_by_name):
        from django.utils import timezone

        from apps.analytics import cache
        from apps.integrations.models import SyncResource, SyncRun, SyncService, SyncStatus

        cache.clear()
        make_txn("-10.00", category=category_by_name("Software"))
        before = cache.data_version()

        run = SyncRun.objects.create(service=SyncService.SHOPIFY, resource=SyncResource.PRODUCTS,
                                     status=SyncStatus.RUNNING, started_at=timezone.now())
        make_txn("-20.00", category=category_by_name("Software"))  # the sync writing rows
        assert cache.data_version() == before

        cache.bump()  # a form post during the sync
        assert cache.data_version() != before

        run.status = SyncStatus.SUCCESS
        run.save(update_fields=["status"])
        after = cache.data_version()
        assert after != before and after[:-1] != before[:-1]

    def test_one_version_check_per_page_view(self, seeded, make_txn, category_by_name, django_assert_num_queries):
        from apps.analytics import cache

        cache.clear()
        with cache.one_version_per_request():
            first = cache.data_version()
            with django_assert_num_queries(0):
                assert cache.data_version() == first
            make_txn("-5.00", category=category_by_name("Software"))
            cache.bump()  # a write in the same request is still seen
            assert cache.data_version() != first

    def test_warming_after_refresh_fills_the_cache(self, seeded, make_txn, category_by_name):
        from apps.analytics import cache
        from apps.integrations.refresh import warm_figures

        cache.clear()
        make_txn("-5.00", category=category_by_name("Software"))
        warm_figures()
        assert any(key[1] == "margin_report" for key in cache._store)


@pytest.mark.django_db
class TestUpdatesCutShortByARestart:
    """Render restarts the app on deploy and on waking: a half-done update must not block the next one."""

    def _run(self, resource, started_at, service=None):
        from apps.integrations.models import SyncRun, SyncService, SyncStatus

        return SyncRun.objects.create(
            service=service or SyncService.SHOPIFY, resource=resource, status=SyncStatus.RUNNING, started_at=started_at
        )

    def test_runs_from_before_a_restart_are_marked_cut_short(self, settings, monkeypatch):
        from datetime import timedelta

        from django.utils import timezone

        from apps.integrations import jobs
        from apps.integrations.models import SyncResource, SyncStatus

        settings.AUTO_SYNC = True
        booted = timezone.now()
        monkeypatch.setattr(jobs, "_PROCESS_STARTED", booted)
        orphan = self._run(SyncResource.PRODUCTS, booted - timedelta(minutes=5))
        current = self._run(SyncResource.ORDERS, booted + timedelta(seconds=1))

        assert jobs.mark_stale_runs() == 1
        orphan.refresh_from_db()
        current.refresh_from_db()
        assert orphan.status == SyncStatus.FAILED and orphan.error == jobs.CUT_SHORT
        assert current.status == SyncStatus.RUNNING

    def test_locally_a_run_from_another_process_is_left_alone(self, settings, monkeypatch):
        from datetime import timedelta

        from django.utils import timezone

        from apps.integrations import jobs
        from apps.integrations.models import SyncResource

        settings.AUTO_SYNC = False
        monkeypatch.setattr(jobs, "_PROCESS_STARTED", timezone.now())
        self._run(SyncResource.PRODUCTS, timezone.now() - timedelta(minutes=5))
        assert jobs.mark_stale_runs() == 0

    def test_a_cut_short_update_is_due_again_and_does_not_hold_figures(self, settings, monkeypatch):
        from datetime import timedelta

        from django.utils import timezone

        from apps.analytics import cache
        from apps.integrations import jobs
        from apps.integrations.models import SyncResource, SyncService
        from apps.integrations.refresh import refresh_is_due

        settings.AUTO_SYNC = True
        booted = timezone.now()
        monkeypatch.setattr(jobs, "_PROCESS_STARTED", booted)
        self._run(SyncResource.REFRESH, booted - timedelta(minutes=3), service=SyncService.APP)

        cache.clear()
        assert cache.data_version()[-1] == cache._last_version[-1]  # not frozen
        assert cache._frozen_tables is None
        assert refresh_is_due() is True
