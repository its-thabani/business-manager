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


def data_version() -> tuple:
    """A value that changes whenever anything the figures depend on changes."""
    parts = [
        f"(SELECT MAX(updated_at) FROM {table}), (SELECT COUNT(*) FROM {table})" for table in WATCHED_TABLES
    ]
    parts.append("(SELECT MAX(value) FROM integrations_datastamp)")
    with connection.cursor() as cursor:
        cursor.execute("SELECT " + ", ".join(parts))
        row = cursor.fetchone()
    return tuple(str(value) for value in row)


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
    with _lock:
        _store.clear()


def bump() -> None:
    """Mark the data as changed (for writes that skip ``updated_at``, like bulk updates)."""
    from apps.integrations.models import DataStamp

    DataStamp.bump()
