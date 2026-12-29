import os
from contextlib import contextmanager

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

_pool: ConnectionPool | None = None


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            conninfo=os.environ["DATABASE_URL"],
            min_size=2,
            max_size=int(os.getenv("DB_POOL_MAX", "10")),
            kwargs={"row_factory": dict_row, "autocommit": False},
            open=True,
        )
    return _pool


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
