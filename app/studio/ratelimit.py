"""Small Redis fixed-window limiters (defence in depth behind the edge limits)."""
import time


def hit(redis_conn, key: str, limit: int, window_s: int) -> tuple[bool, int]:
    """Count one event. Returns (allowed, retry_after_seconds)."""
    bucket = int(time.time() // window_s)
    k = f"rl:{key}:{bucket}"
    pipe = redis_conn.pipeline()
    pipe.incr(k)
    pipe.expire(k, window_s + 1)
    count, _ = pipe.execute()
    if count > limit:
        return False, window_s - int(time.time() % window_s)
    return True, 0


def blocked(redis_conn, key: str, limit: int, window_s: int) -> int:
    """Check without counting. Returns retry_after (0 when not blocked)."""
    bucket = int(time.time() // window_s)
    raw = redis_conn.get(f"rl:{key}:{bucket}")
    if raw is not None and int(raw) >= limit:
        return window_s - int(time.time() % window_s)
    return 0
