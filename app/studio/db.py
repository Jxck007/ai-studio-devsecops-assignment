import os
from contextlib import contextmanager
from threading import Lock

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

_pool: ConnectionPool | None = None
_pool_lock = Lock()


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                # API pool budgets apply across all Uvicorn processes, not per process.
                # RQ/reconciler have no API_PROCESSES setting and retain their own budget.
                maximum = int(os.getenv("DB_POOL_MAX", "10"))
                minimum = min(int(os.getenv("DB_POOL_MIN", "2")), maximum)
                processes = int(os.getenv("API_PROCESSES", "1"))
                if processes < 1 or maximum < processes or minimum < 1:
                    raise ValueError("database pool budget must cover every process")
                maximum = maximum // processes
                minimum = min(maximum, max(1, minimum // processes))
                _pool = ConnectionPool(
                    conninfo=os.environ["DATABASE_URL"],
                    min_size=minimum,
                    max_size=maximum,
                    num_workers=min(3, maximum),
                    kwargs={"row_factory": dict_row, "autocommit": False},
                    open=True,
                )
    return _pool


def close_pool() -> None:
    """Close the process-local pool after API shutdown."""
    global _pool
    with _pool_lock:
        if _pool is not None:
            _pool.close()
            _pool = None


@contextmanager
def tx(user_id: str | None = None, role: str | None = None):
    """One transaction. user_id/role are exposed to Postgres Row Level Security policies
    through app.user_id / app.role (transaction-local, so they cannot leak across pooled connections)."""
    with pool().connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                if user_id is not None:
                    cur.execute("SELECT set_config('app.user_id', %s, true)", (str(user_id),))
                if role is not None:
                    cur.execute("SELECT set_config('app.role', %s, true)", (role,))
                yield cur
