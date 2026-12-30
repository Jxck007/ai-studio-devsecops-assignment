"""Temporary profiling of database acquisition, statements, commit and return."""
import re
from pathlib import Path

p = Path("app/studio/db.py")
s = p.read_text()
s = s.replace("import os", "import os\nimport logging\nimport time\nfrom contextvars import ContextVar\nfrom prometheus_client import Histogram, Counter\nfrom .logging_conf import log", 1)
s = s.replace("_pool: ConnectionPool | None = None", """_pool: ConnectionPool | None = None
REVIEW_POST = ContextVar("review_post", default=False)
_BUCKETS = (.001,.005,.01,.025,.05,.1,.2,.3,.5,.75,1,2,5)
WAIT = Histogram("review_db_pool_wait_seconds", "Pool acquisition time", ["scope"], buckets=_BUCKETS)
TX = Histogram("review_db_transaction_seconds", "DB transaction residence before commit", ["scope"], buckets=_BUCKETS)
COMMIT = Histogram("review_db_commit_seconds", "Transaction context exit, including commit or rollback", ["scope", "outcome"], buckets=_BUCKETS)
RETURN = Histogram("review_db_return_seconds", "Return from transaction exit through pool context exit", ["scope"], buckets=_BUCKETS)
QUERY = Histogram("review_db_query_seconds", "Synchronous SQL execution", ["scope", "kind"], buckets=_BUCKETS)
INIT = Counter("review_db_pool_initializations_total", "Pool initializations")
_REVIEW_LOG = logging.getLogger("review_db")

def _query_kind(sql):
    # Fixed categories only. Never log SQL source, params or any token.
    stmt = str(sql).strip().lower()
    if "set_config(" in stmt: return "rls_context"
    if "auth_lookup(" in stmt: return "auth_lookup"
    if stmt.startswith("with debited as"): return "create_and_reserve"
    if "active_job_count" in stmt: return "lookup_and_active_jobs"
    if stmt.startswith("select") and "from jobs" in stmt and "count(" in stmt: return "active_jobs"
    if stmt.startswith("select") and "from jobs" in stmt: return "job_lookup"
    if stmt.startswith("insert into jobs"): return "job_insert"
    if stmt.startswith("update users"): return "balance_update"
    if stmt.startswith("insert into credit_ledger"): return "ledger_insert"
    return "other"

class _ReviewCursor:
    def __init__(self, cur, scope):
        self._cur = cur
        self.scope = scope
        self.query_seconds = 0.0
        self.query_ms = {}
    def __getattr__(self, name):
        return getattr(self._cur, name)
    def execute(self, query, *args, **kwargs):
        kind = _query_kind(query)
        start = time.perf_counter()
        try:
            self._cur.execute(query, *args, **kwargs)
            return self
        finally:
            elapsed = time.perf_counter() - start
            self.query_seconds += elapsed
            self.query_ms[kind] = self.query_ms.get(kind, 0.0) + elapsed * 1000
            QUERY.labels(self.scope, kind).observe(elapsed)
""", 1)
s, n = re.subn(r"(?m)^([ ]+)_pool = ConnectionPool\(", r"\1INIT.inc()\n\1_pool = ConnectionPool(", s)
assert n == 1
marker = '    with pool().connection() as conn:'
assert s.count(marker) == 1
before = s[:s.index(marker)]
# Preserve the sole tx initial RLS statements and exact transaction structure.
s = before + """    scope = "tenant" if user_id is not None else "system"
    started = time.perf_counter()
    entered = body_done = tx_done = None
    cur = None
    outcome = "commit"
    try:
        with pool().connection() as conn:
            entered = time.perf_counter()
            WAIT.labels(scope).observe(entered-started)
            try:
                with conn.transaction():
                    with conn.cursor() as inner:
                        cur = _ReviewCursor(inner, scope)
                        try:
                            if user_id is not None:
                                cur.execute("SELECT set_config('app.user_id', %s, true)", (str(user_id),))
                            if role is not None:
                                cur.execute("SELECT set_config('app.role', %s, true)", (role,))
                            yield cur
                        finally:
                            body_done = time.perf_counter()
                            TX.labels(scope).observe(body_done-entered)
            except BaseException:
                outcome = "rollback_or_error"
                raise
            finally:
                tx_done = time.perf_counter()
                if body_done is not None:
                    COMMIT.labels(scope, outcome).observe(tx_done-body_done)
    finally:
        returned = time.perf_counter()
        if tx_done is not None:
            RETURN.labels(scope).observe(returned-tx_done)
        if REVIEW_POST.get() and cur is not None and body_done is not None and tx_done is not None:
            log(_REVIEW_LOG, logging.INFO, "review transaction", scope=scope, outcome=outcome,
                pool_wait_ms=round((entered-started)*1000,2),
                transaction_ms=round((body_done-entered)*1000,2),
                commit_exit_ms=round((tx_done-body_done)*1000,2),
                pool_return_ms=round((returned-tx_done)*1000,2),
                query_ms={k:round(v,2) for k,v in cur.query_ms.items()})
"""
assert "role" in s and "yield cur" in s
compile(s, str(p), "exec")
p.write_text(s)

# Stage timings in both variants: first-wave dispatch, auth and enqueue, tied to
# existing request IDs. No token, prompt or customer data is recorded.
p = Path("app/studio/api.py")
s = p.read_text().replace("import hashlib", "import hashlib\nfrom contextvars import ContextVar\nfrom functools import wraps", 1)
s = s.replace('logger = setup("api")', 'from .db import REVIEW_POST\n\nlogger = setup("api")', 1)
marker = 'logger = setup("api")'
s = s.replace(marker, marker + """

_REVIEW_START = ContextVar("review_start", default=None)

def _review_timed(phase):
    def decorate(fn):
        @wraps(fn)
        def measured(*args, **kwargs):
            entered = time.perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                start = _REVIEW_START.get()
                log(logger, logging.INFO, "review phase", phase=phase,
                    offset_ms=round((entered-start)*1000, 2) if start is not None else None,
                    elapsed_ms=round((time.perf_counter()-entered)*1000, 2))
        return measured
    return decorate
""", 1)
s = s.replace('    start = time.perf_counter()\n    status', '    start = time.perf_counter()\n    _REVIEW_START.set(start)\n    REVIEW_POST.set(request.method == "POST" and request.url.path == "/api/generate")\n    status', 1)
s = s.replace('def current_user(', '@_review_timed("auth")\ndef current_user(', 1)
s = s.replace('def generate(\n', '@_review_timed("submit")\ndef generate(\n', 1)
s = s.replace('queue = Queue(QUEUE_NAME, connection=redis_conn)', 'queue = Queue(QUEUE_NAME, connection=redis_conn)\nqueue.enqueue = _review_timed("enqueue")(queue.enqueue)', 1)
assert all(x in s for x in ('@_review_timed("auth")', '@_review_timed("submit")', 'queue.enqueue = _review_timed', '_REVIEW_START.set(start)'))
compile(s, str(p), "exec")
p.write_text(s)

