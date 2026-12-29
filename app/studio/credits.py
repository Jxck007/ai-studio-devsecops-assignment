"""Credit handling.

Model: reserve on submit, capture on success, release on final failure.
  * reserve  -> balance is decremented inside the same transaction that creates the job,
                guarded by a CHECK (credits_balance >= 0), so a user can never overspend.
  * capture  -> no balance change; records that the reserved credits were consumed.
  * release  -> balance is given back.
Every step inserts into credit_ledger with UNIQUE (job_id, kind). A retried worker, a
duplicated queue message or the reconciler can therefore call capture/release any number
of times and the user is charged or refunded exactly once.
"""


class InsufficientCredits(Exception):
    pass


def reserve(cur, user_id: str, job_id: str, amount: int) -> None:
    cur.execute(
        "UPDATE users SET credits_balance = credits_balance - %s "
        "WHERE id = %s AND credits_balance >= %s RETURNING credits_balance",
        (amount, user_id, amount),
    )
    if cur.fetchone() is None:
        raise InsufficientCredits()
    cur.execute(
        "INSERT INTO credit_ledger (user_id, job_id, kind, amount) VALUES (%s, %s, 'reserve', %s)",
        (user_id, job_id, amount),
    )


def capture(cur, user_id: str, job_id: str, amount: int) -> bool:
    """Returns True only the first time; later calls are no-ops."""
    cur.execute(
        "INSERT INTO credit_ledger (user_id, job_id, kind, amount) VALUES (%s, %s, 'capture', %s) "
        "ON CONFLICT (job_id, kind) DO NOTHING RETURNING id",
        (user_id, job_id, amount),
    )
    return cur.fetchone() is not None


def release(cur, user_id: str, job_id: str, amount: int) -> bool:
    """Refund reserved credits once. Refuses to refund a job whose credits were captured."""
    cur.execute("SELECT 1 FROM credit_ledger WHERE job_id = %s AND kind = 'capture'", (job_id,))
    if cur.fetchone() is not None:
        return False
    cur.execute(
        "INSERT INTO credit_ledger (user_id, job_id, kind, amount) VALUES (%s, %s, 'release', %s) "
        "ON CONFLICT (job_id, kind) DO NOTHING RETURNING id",
        (user_id, job_id, amount),
    )
    if cur.fetchone() is None:
        return False
    cur.execute(
        "UPDATE users SET credits_balance = credits_balance + %s WHERE id = %s", (amount, user_id)
    )
    return True
