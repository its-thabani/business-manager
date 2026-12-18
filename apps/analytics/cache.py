"""Remember expensive figures until the data under them changes.

Every page used to recalculate order profit for every order on every view,
which is most of why pages took a second or more. Here results are kept in
memory, keyed by a "data version": one cheap SQL query that reads the latest
``updated_at`` and row count of each table the figures depend on, plus a
counter (``DataStamp``) bumped after every form post and sync. When any of
those move, the old results are simply never looked up again.

Each server process keeps its own copy; nothing is shared or written to disk.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from contextlib import contextmanager

from django.db import connection

WATCHED_TABLES = (
    "sales_order",
    "sales_orderline",
    "sales_refund",
    "sales_refundline",
    "sales_shopifypayout",
    "catalog_product",
    "catalog_productvariant",
    "catalog_productgroup",
    "supplier_supplierorder",
    "supplier_suppliervariantcost",
    "supplier_variantmapping",
    "supplier_productmapping",
    "finance_banktransaction",
    "finance_category",
    "finance_cashlink",
)

_MAX_ENTRIES = 64
_lock = threading.Lock()
_store: OrderedDict[tuple, object] = OrderedDict()


_last_version: tuple | None = None
_frozen_tables: tuple | None = None
_request = threading.local()


@contextmanager
def one_version_per_request():
    """Check the data version once for a whole page view, not once per figure.

    Each check is a database round trip; on a remote database a page asking
    seven times waits seven times. Only used for reads (GET), and ``bump()``
    forgets the remembered version, so a write in the same thread still shows.
    """
    _request.active = True
    _request.version = None
    try:
        yield
    finally:
        _request.active = False
        _request.version = None


def data_version() -> tuple:
    """A value that changes whenever anything the figures depend on changes.

    While a sync or "Update now" is running, the tables change row by row for
    minutes. Pages would then recalculate everything on every view, competing
    with the sync for the database. So during a run the table part is frozen
    at its last value from before the run: pages show the figures from before
    the update, then recalculate once when it finishes. The form-post counter
    (``DataStamp``) is never frozen, so a change made by hand shows at once.
    """
    if getattr(_request, "active", False) and _request.version is not None:
        return _request.version
    version = _read_version()
    if getattr(_request, "active", False):
        _request.version = version
    return version


def _read_version() -> tuple:
    global _last_version, _frozen_tables
    parts = [
        f"(SELECT MAX(updated_at) FROM {table}), (SELECT COUNT(*) FROM {table})" for table in WATCHED_TABLES
    ]
    parts.append("(SELECT MAX(value) FROM integrations_datastamp)")
    # Only runs that can still be going: one cut short by a restart must not
    # hold the figures still.
    parts.append("(SELECT COUNT(*) FROM integrations_syncrun WHERE status = 'running' AND started_at >= %s)")
    from apps.integrations.jobs import live_since

    with connection.cursor() as cursor:
        cursor.execute("SELECT " + ", ".join(parts), [live_since()])
        row = cursor.fetchone()
    *values, running = row
    tables, stamp = tuple(str(v) for v in values[:-1]), str(values[-1])
    with _lock:
        if running:
            if _frozen_tables is None:
                _frozen_tables = _last_version[:-1] if _last_version is not None else tables
            return (*_frozen_tables, stamp)
        _frozen_tables = None
        _last_version = (*tables, stamp)
        return _last_version


def remember(key: tuple, compute, *, version: tuple | None = None):
    """Return the cached value for ``key`` at the current data version, computing it once."""
    version = version if version is not None else data_version()
    full_key = (version, *key)
    with _lock:
        if full_key in _store:
            _store.move_to_end(full_key)
            return _store[full_key]
    value = compute()
    with _lock:
        _store[full_key] = value
        while len(_store) > _MAX_ENTRIES:
            _store.popitem(last=False)
    return value


def clear() -> None:
    global _last_version, _frozen_tables
    with _lock:
        _store.clear()
        _last_version = None
        _frozen_tables = None


def bump() -> None:
    """Mark the data as changed (for writes that skip ``updated_at``, like bulk updates)."""
    from apps.integrations.models import DataStamp

    _request.version = None

    DataStamp.bump()
