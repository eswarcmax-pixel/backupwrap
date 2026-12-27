"""Everything that happens without a request: reading backup servers, timeouts, alerts and reports.

    python -m app.worker
"""

import logging
import signal
import threading
import time
from pathlib import Path

from . import automation, db, delivery, direct
from .config import HISTORY_DAYS
from .incidents import evaluate
from .operations import expire
from .protection import evaluate as classify_assets

log = logging.getLogger("backupwrap.worker")
ALIVE = Path("/tmp/worker-alive")  # its age is the container's health check


def housekeeping():
    """Offline agents, timeouts, escalations and scheduled reports."""
    with db.system():
        expire()
        orgs = [row["id"] for row in db.all_rows("select id from org")]
        delivery.run()
        # Status history older than the reporting window is never shown, so it is not kept. The audit log is.
        for table in ("job_event", "health_event"):
            db.run(f"delete from {table} where at < now() - make_interval(days => %s)", HISTORY_DAYS)
    for org in orgs:
        with db.for_org(org):
            classify_assets(org)
            evaluate(org)
            automation.evaluate(org)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    db.start()
    collector = direct.Collector()
    stop = threading.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: stop.set())

    def minutely():
        while not stop.is_set():
            try:
                housekeeping()
            except Exception:
                log.exception("housekeeping failed")
            stop.wait(60)

    threading.Thread(target=minutely, daemon=True).start()
    log.info("worker started")
    while not stop.is_set():
        try:
            with db.system():
                collector.due()
            ALIVE.write_text(str(time.time()))
            with db.system():
                db.run("insert into heartbeat (name, at) values ('worker', now()) "
                       "on conflict (name) do update set at = now()")
        except Exception:
            log.exception("collector failed")
        stop.wait(3)
    collector.stop()
    db.pool.close()


if __name__ == "__main__":
    main()
