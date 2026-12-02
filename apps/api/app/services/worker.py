"""Background worker loop (`python -m app.cli kb-worker`).

One process drains, in order: knowledge-base ingestion jobs (Phase 9), Testing Lab suite
cases (Phase 12), then one auto-dialer tick over every live campaign run (Phase 14), then one
call-center tick (offers, wrap-up timers, stale presence; Phase 15), then one
call-intelligence job (Phase 16), then the workflow engine (Phase 17).
Every 10 minutes it also deletes test sessions past their retention date (Phase 12).
"""

from __future__ import annotations

import logging
import time
from typing import Any

from sqlalchemy import text

logger = logging.getLogger("kvl.worker")
PURGE_EVERY_S = 600


def purge_expired(db_factory: Any) -> int:
    db = db_factory()
    try:
        n = int(db.execute(text("SELECT kvl_testing_purge_expired()")).scalar() or 0)
        db.commit()
        return n
    finally:
        db.close()


def worker_loop(db_factory: Any, *, idle_sleep_s: float = 1.0, stop: Any = None) -> None:
    from app.services.analytics import service as analytics
    from app.services.billing import service as billing
    from app.services.callcenter import service as callcenter
    from app.services.execution import engine
    from app.services.intelligence import pipeline as intelligence
    from app.services.kb import ingest
    from app.services.ops.service import heartbeat
    from app.services.privacy import service as privacy
    from app.services.testing import suites
    from app.services.workflows import engine as workflows

    logger.info("worker_started")
    last_purge = 0.0
    last_beat = 0.0
    while stop is None or not stop.is_set():
        busy = False
        for name, step in (
            ("kb", ingest.run_once),
            ("testing", suites.run_once),
            ("dialer", engine.run_once),
            ("callcenter", callcenter.run_once),
            ("intelligence", intelligence.run_once),
            ("workflows", workflows.run_once),
            ("analytics", analytics.run_once),
            ("billing", billing.run_once),
            ("privacy", privacy.run_once),
        ):
            try:
                busy = step(db_factory) is not None or busy
            except Exception:
                logger.exception("worker_error", extra={"queue": name})
        if time.monotonic() - last_purge > PURGE_EVERY_S:
            last_purge = time.monotonic()
            try:
                n = purge_expired(db_factory)
                if n:
                    logger.info("testing_sessions_purged", extra={"count": n})
            except Exception:
                logger.exception("worker_purge_error")
        if time.monotonic() - last_beat > 30:  # Phase 20: stuck-worker detection on the ops console
            last_beat = time.monotonic()
            hb = None
            try:
                hb = db_factory()
                heartbeat(hb, "worker", busy=busy)
                hb.commit()
            except Exception:
                logger.exception("worker_heartbeat_error")
            finally:
                if hb is not None:
                    hb.close()
        if not busy:
            time.sleep(idle_sleep_s)
