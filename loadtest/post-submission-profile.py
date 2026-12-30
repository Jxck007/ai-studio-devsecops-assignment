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
