"""Reconciler for failed or abandoned jobs.

A job is abandoned when it is still queued/running but its worker heartbeat (written every
5 s while generating) is older than STALE_AFTER, or it never started and is older than
QUEUED_MAX. Abandoned jobs are marked failed and their reserved credits are released exactly
once (credit_ledger UNIQUE (job_id, kind)). The script also reports ledger anomalies, e.g.
a succeeded job without a capture or a failed job without a release.

Run once:      python -m studio.reconcile --once
Run as loop:   python -m studio.reconcile
"""
import argparse
import logging
import os
import time

from . import credits
from .db import tx
from .logging_conf import job_id_var, log, setup

logger = setup("reconciler")
STALE_AFTER = int(os.getenv("STALE_AFTER_SECONDS", "600"))
QUEUED_MAX = int(os.getenv("QUEUED_MAX_SECONDS", "3600"))
INTERVAL = int(os.getenv("RECONCILE_INTERVAL_SECONDS", "60"))


def reconcile_once() -> dict:
    stats = {"abandoned": 0, "refunded": 0, "anomalies": 0}
    with tx() as cur:
        cur.execute(
            "SELECT id, user_id, cost, status FROM jobs WHERE "
            "(status = 'running' AND heartbeat_at < now() - make_interval(secs => %s)) OR "
            "(status = 'queued' AND created_at < now() - make_interval(secs => %s)) "
            "FOR UPDATE SKIP LOCKED",
            (STALE_AFTER, QUEUED_MAX),
        )
        rows = cur.fetchall()
        for r in rows:
            job_id_var.set(str(r["id"]))
            cur.execute(
                "UPDATE jobs SET status = 'failed', error = 'abandoned: reconciled', updated_at = now() "
                "WHERE id = %s",
                (r["id"],),
            )
            stats["abandoned"] += 1
            if credits.release(cur, str(r["user_id"]), str(r["id"]), r["cost"]):
                stats["refunded"] += 1
            log(logger, logging.WARNING, "abandoned job reconciled", previous_status=r["status"])
        job_id_var.set(None)

        cur.execute(
            "SELECT j.id, j.status FROM jobs j WHERE "
            "(j.status = 'failed' AND NOT EXISTS (SELECT 1 FROM credit_ledger l WHERE l.job_id = j.id AND l.kind IN ('release','capture'))) OR "
            "(j.status = 'succeeded' AND NOT EXISTS (SELECT 1 FROM credit_ledger l WHERE l.job_id = j.id AND l.kind = 'capture'))"
        )
        for r in cur.fetchall():
            stats["anomalies"] += 1
            log(logger, logging.ERROR, "ledger anomaly", job=str(r["id"]), status=r["status"])
    log(logger, logging.INFO, "reconcile pass", **stats)
    return stats


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--once", action="store_true")
    args = p.parse_args()
    while True:
        try:
            reconcile_once()
        except Exception:
            logger.exception("reconcile pass failed")
        if args.once:
            return
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
