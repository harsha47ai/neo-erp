"""Event worker: delivers outbox events to the products that handle them.

Run with `python -m neo_erp.platform.worker` (Docker Compose runs it as the
`worker` service). Stop with Ctrl+C.
"""

import argparse
import logging
import time

from neo_erp.common.db import get_sessionmaker
from neo_erp.config import get_settings
from neo_erp.logging_config import configure_logging
from neo_erp.platform.events import dispatch_pending
from neo_erp.platform.products import load_event_handlers

log = logging.getLogger("neo_erp.worker")


def run_once() -> int:
    session = get_sessionmaker()()
    try:
        count = dispatch_pending(session)
        session.commit()
        return count
    finally:
        session.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="process pending events once and exit")
    parser.add_argument("--interval", type=float, default=1.0, help="seconds between polls")
    args = parser.parse_args()

    configure_logging(get_settings().log_level)
    load_event_handlers()
    if args.once:
        log.info("processed %d events", run_once())
        return
    log.info("event worker started")
    while True:
        try:
            count = run_once()
        except Exception:  # keep the worker alive through a database restart
            log.exception("dispatch failed")
            count = 0
        if not count:
            time.sleep(args.interval)


if __name__ == "__main__":
    main()
