from __future__ import annotations

import argparse
import json
import logging
import signal
import threading
from datetime import datetime

from sqlalchemy import select

from app.core.datastore import Record, initialize, transaction
from app.core.domain import utc_now

logger = logging.getLogger(__name__)


def expire_sessions(batch_size: int = 100) -> int:
    if not 1 <= batch_size <= 1000:
        raise ValueError("Batch size must be between 1 and 1000")
    removed = 0
    after = ""
    while True:
        with transaction() as session:
            rows = list(session.scalars(
                select(Record).where(Record.kind == "session", Record.id > after)
                .order_by(Record.id).limit(batch_size)
            ))
            for row in rows:
                data = json.loads(row.payload)
                expiry = datetime.fromisoformat(data["expires_at"])
                if expiry.tzinfo is None:
                    raise ValueError("Session expiration requires a timezone")
                if expiry <= utc_now():
                    session.delete(row)
                    removed += 1
            if rows:
                after = rows[-1].id
            if len(rows) < batch_size:
                return removed


def run_once() -> dict[str, int]:
    initialize()
    result = {"expired_sessions": expire_sessions()}
    logger.info("Maintenance finished: %s", result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Run local workspace maintenance")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=int, default=60)
    args = parser.parse_args()
    if not 5 <= args.interval <= 86400:
        parser.error("Interval must be between 5 and 86400 seconds")
    logging.basicConfig(level=logging.INFO)
    stopped = threading.Event()

    def request_stop(signum: int, frame: object) -> None:
        stopped.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    while not stopped.is_set():
        run_once()
        if args.once:
            break
        stopped.wait(args.interval)


if __name__ == "__main__":
    main()
