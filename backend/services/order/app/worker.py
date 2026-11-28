"""Recover unfinished operations and expire confirmed unpaid stock holds."""

import argparse
import logging
import os
import time
import tempfile
import signal
import threading
from commerce_security.observability import request_scope
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select

from app.clients import CommerceClient
from app.database import SessionLocal
from app.models import Order
from app.operations import reconcile_order
from app.metrics import recovery_predicate, RECOVERABLE

log = logging.getLogger("order.worker")


class RetrySchedule:
    """Bounded process-local backoff; order intents remain durable in PostgreSQL."""

    def __init__(self, clock=time.monotonic):
        self.clock, self.pending = clock, {}

    def ready(self, order_id):
        return self.pending.get(order_id, (0, 0))[1] <= self.clock()

    def failed(self, order_id):
        attempts = min(10, self.pending.get(order_id, (0, 0))[0] + 1)
        if len(self.pending) >= 10000 and order_id not in self.pending:
            self.pending.pop(next(iter(self.pending)))
        self.pending[order_id] = (attempts, self.clock() + min(300, 5 * 2 ** (attempts - 1)))

    def done(self, order_id):
        self.pending.pop(order_id, None)


def still_pending(order):
    return order.status in RECOVERABLE or (
        order.status == "PAID" and order.cart_cleanup_status == "PENDING"
    )


def run_once(factory=SessionLocal, client=None, *, heartbeat=None, retries=None, telemetry=None):
    pulse = heartbeat or (lambda: None)
    pulse()
    own_client = client is None
    client = client or CommerceClient()
    try:
        with factory() as session:
            query = select(Order.id, Order.customer_id).where(recovery_predicate())
            if retries:
                deferred = [oid for oid in retries.pending if not retries.ready(oid)]
                if deferred:
                    query = query.where(Order.id.not_in(deferred))
            work = list(session.execute(query.order_by(Order.updated_at, Order.id).limit(100)))
        completed = 0
        for order_id, customer_id in work:
            pulse()
            if retries and not retries.ready(order_id):
                continue
            outcome = "pending"
            with factory() as session, request_scope():
                try:
                    result = reconcile_order(session, client, order_id, customer_id)
                    if not still_pending(result):
                        completed += 1
                        outcome = "complete"
                        if retries:
                            retries.done(order_id)
                    elif retries:
                        retries.failed(order_id)
                except HTTPException as error:
                    session.rollback()
                    if retries:
                        retries.failed(order_id)
                    log.warning(
                        "Order %s pending reconciliation: HTTP %s", order_id, error.status_code
                    )
                except Exception:
                    session.rollback()
                    outcome = "error"
                    if retries:
                        retries.failed(order_id)
                    log.exception("Order %s reconciliation failed", order_id)
                finally:
                    if telemetry:
                        telemetry.labels(outcome).inc()
                    pulse()
        return completed
    finally:
        if own_client:
            client.close()


def main():
    from prometheus_client import (
        CollectorRegistry,
        Counter,
        Gauge,
        ProcessCollector,
        start_http_server,
    )

    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    registry = CollectorRegistry()
    ProcessCollector(registry=registry)
    attempts = Counter(
        "commerce_worker_attempts_total", "Recovery attempts", ["outcome"], registry=registry
    )
    last_progress = Gauge(
        "commerce_worker_last_progress_timestamp_seconds", "Last worker progress", registry=registry
    )
    deferred = Gauge("commerce_worker_backoff_orders", "Tracked retry entries", registry=registry)
    port = int(os.getenv("WORKER_METRICS_PORT", "0"))
    server = start_http_server(port, registry=registry)[0] if port else None
    stopping = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stopping.set())
    signal.signal(signal.SIGINT, lambda *_: stopping.set())
    retries = RetrySchedule()

    def heartbeat():
        (Path(tempfile.gettempdir()) / "order-worker.heartbeat").touch()
        last_progress.set(time.time())

    try:
        while not stopping.is_set():
            try:
                count = run_once(heartbeat=heartbeat, retries=retries, telemetry=attempts)
                deferred.set(len(retries.pending))
                log.info("Completed recovery for %s orders", count)
            except Exception:
                log.exception("Reconciliation pass failed")
            if args.once:
                return
            remaining = max(5, int(os.getenv("ORDER_WORKER_INTERVAL_SECONDS", "30")))
            while remaining > 0 and not stopping.is_set():
                pause = min(10, remaining)
                stopping.wait(pause)
                remaining -= pause
                heartbeat()
    finally:
        if server:
            server.shutdown()


if __name__ == "__main__":
    main()
