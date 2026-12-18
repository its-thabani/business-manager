"""Start long Shopify / Inkthreadable pulls from the UI without blocking a tab.

The work runs in a background thread so the page can return immediately.
Progress is the existing SyncRun rows. A 'running' row that cannot still be
running is marked as cut short, so it cannot block the next update: one older
than six hours, or, on the hosted app (one server process), one started before
this process did. Render restarts the app on every deploy and puts it to sleep
when nobody is using it, which stops a background update part-way.
"""

from __future__ import annotations

import logging
import threading
from datetime import timedelta

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from apps.integrations.models import SyncRun, SyncStatus

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_running: set[str] = set()
_STALE_AFTER = timedelta(hours=6)
_PROCESS_STARTED = timezone.now()

CUT_SHORT = "Did not finish: the app restarted or went to sleep part-way through. The next update starts again."


def live_since():
    """A 'running' row started before this moment is not really running."""
    cutoff = timezone.now() - _STALE_AFTER
    if getattr(settings, "AUTO_SYNC", False):
        cutoff = max(cutoff, _PROCESS_STARTED)
    return cutoff


def mark_stale_runs() -> int:
    return SyncRun.objects.filter(
        status=SyncStatus.RUNNING,
        started_at__lt=live_since(),
    ).update(
        status=SyncStatus.FAILED,
        finished_at=timezone.now(),
        error=CUT_SHORT,
    )


def is_sync_running() -> bool:
    mark_stale_runs()
    if _running:
        return True
    return SyncRun.objects.filter(status=SyncStatus.RUNNING).exists()


def start_job(key: str, fn) -> bool:
    """Start ``fn`` in a daemon thread. Returns False if that job is already up."""
    mark_stale_runs()
    with _lock:
        if key in _running or SyncRun.objects.filter(status=SyncStatus.RUNNING).exists():
            return False
        _running.add(key)

    def run() -> None:
        close_old_connections()
        try:
            fn()
        except Exception:
            logger.exception("background job %s failed", key)
        finally:
            close_old_connections()
            with _lock:
                _running.discard(key)

    threading.Thread(target=run, name=f"sync-{key}", daemon=True).start()
    return True
