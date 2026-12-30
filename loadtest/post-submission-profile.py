"""Temporary instrumentation for the post-submission A/B experiment only."""
import re
from pathlib import Path

p = Path("app/studio/db.py")
s = p.read_text()
s = s.replace("import os", "import os\nimport time\nfrom prometheus_client import Histogram, Counter", 1)
s = s.replace("_pool: ConnectionPool | None = None", """_pool: ConnectionPool | None = None
WAIT = Histogram("review_db_pool_wait_seconds", "Pool acquisition time", ["scope"],
                 buckets=(.001,.005,.01,.025,.05,.1,.2,.3,.5,.75,1,2,5))
TX = Histogram("review_db_transaction_seconds", "DB transaction residence time before commit", ["scope"],
               buckets=(.001,.005,.01,.025,.05,.1,.2,.3,.5,.75,1,2,5))
INIT = Counter("review_db_pool_initializations_total", "Pool initializations")
""", 1)
s, n = re.subn(r"(?m)^([ ]+)_pool = ConnectionPool\(", r"\1INIT.inc()\n\1_pool = ConnectionPool(", s)
assert n == 1
s = s.replace("    with pool().connection() as conn:", """    scope = "tenant" if user_id is not None else "system"
    started = time.perf_counter()
    with pool().connection() as conn:
        WAIT.labels(scope).observe(time.perf_counter()-started)
        entered = time.perf_counter()""", 1)
s = s.replace("                yield cur", "                try:\n                    yield cur\n                finally:\n                    TX.labels(scope).observe(time.perf_counter()-entered)", 1)
assert "WAIT.labels(scope)" in s and "TX.labels(scope)" in s
compile(s, str(p), "exec")
p.write_text(s)

# Stage timings in both variants: first-wave dispatch, auth and enqueue, tied to
# existing request IDs. No token, prompt or customer data is recorded.
p = Path("app/studio/api.py")
s = p.read_text().replace("import hashlib", "import hashlib\nfrom contextvars import ContextVar\nfrom functools import wraps", 1)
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
s = s.replace('    start = time.perf_counter()\n    status', '    start = time.perf_counter()\n    _REVIEW_START.set(start)\n    status', 1)
s = s.replace('def current_user(', '@_review_timed("auth")\ndef current_user(', 1)
s = s.replace('def generate(\n', '@_review_timed("submit")\ndef generate(\n', 1)
s = s.replace('queue = Queue(QUEUE_NAME, connection=redis_conn)', 'queue = Queue(QUEUE_NAME, connection=redis_conn)\nqueue.enqueue = _review_timed("enqueue")(queue.enqueue)', 1)
assert all(x in s for x in ('@_review_timed("auth")', '@_review_timed("submit")', 'queue.enqueue = _review_timed', '_REVIEW_START.set(start)'))
compile(s, str(p), "exec")
p.write_text(s)
