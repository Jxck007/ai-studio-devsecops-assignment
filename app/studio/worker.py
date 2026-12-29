"""Background worker. Simulates a 30-90 s video generation.

Run with:  rq worker --url $REDIS_URL generation
"""
import logging
import os
import random
import time

from rq import get_current_job

from . import credits
from .db import tx
from .logging_conf import job_id_var, log, request_id_var, setup

logger = setup("worker")

SIM_MIN = float(os.getenv("SIM_MIN_SECONDS", "30"))
SIM_MAX = float(os.getenv("SIM_MAX_SECONDS", "90"))
FAIL_RATE = float(os.getenv("SIM_FAIL_RATE", "0.05"))


# Proprietary prompt/business rules live server-side only (previously shipped in the frontend bundle).
PROMPT_TEMPLATE = os.getenv("PROMPT_TEMPLATE", "Create a short product video ad for: {prompt}")


class GenerationError(Exception):
    pass


def generate(job_id: str, request_id: str | None = None) -> str:
    job_id_var.set(job_id)
    request_id_var.set(request_id)
    rq_job = get_current_job()
    retries_left = rq_job.retries_left if rq_job and rq_job.retries_left is not None else 0

    with tx() as cur:
        cur.execute(
            "UPDATE jobs SET status = 'running', attempts = attempts + 1, heartbeat_at = now(), "
            "updated_at = now() WHERE id = %s AND status IN ('queued', 'running') "
            "RETURNING user_id, cost, attempts",
            (job_id,),
        )
        row = cur.fetchone()
    if row is None:
        # Already finished (duplicate delivery) or reconciled: do nothing, charge nothing.
        log(logger, logging.WARNING, "job not runnable, skipping", reason="already_final")
        return "skipped"

    user_id, cost, attempt = str(row["user_id"]), row["cost"], row["attempts"]
    log(logger, logging.INFO, "generation started", attempt=attempt, retries_left=retries_left)

    duration = random.uniform(SIM_MIN, SIM_MAX)
    deadline = time.time() + duration
    while time.time() < deadline:
        time.sleep(min(5, max(0, deadline - time.time())))
        with tx() as cur:
            cur.execute("UPDATE jobs SET heartbeat_at = now() WHERE id = %s", (job_id,))

    try:
        if random.random() < FAIL_RATE:
            raise GenerationError("simulated renderer failure")
    except GenerationError as exc:
        if retries_left > 0:
            log(logger, logging.WARNING, "generation failed, will retry", error=str(exc))
            with tx() as cur:
                cur.execute(
                    "UPDATE jobs SET status = 'queued', error = %s, updated_at = now() WHERE id = %s",
                    (str(exc), job_id),
                )
            raise
        with tx() as cur:
            cur.execute(
                "UPDATE jobs SET status = 'failed', error = %s, updated_at = now() "
                "WHERE id = %s AND status <> 'succeeded'",
                (str(exc), job_id),
            )
            refunded = credits.release(cur, user_id, job_id, cost)
        log(logger, logging.ERROR, "generation failed permanently", error=str(exc), refunded=refunded)
        raise

    with tx() as cur:
        captured = credits.capture(cur, user_id, job_id, cost)
        cur.execute(
            "UPDATE jobs SET status = 'succeeded', result_url = %s, error = NULL, updated_at = now() "
            "WHERE id = %s",
            (f"/media/demo/{job_id}.mp4", job_id),
        )
    log(logger, logging.INFO, "generation succeeded", duration_s=round(duration, 1), captured=captured)
    return "succeeded"
