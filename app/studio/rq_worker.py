"""Start a regular forking RQ worker with job modules already imported."""
import os
from importlib import import_module

import redis
from rq import Worker


def main() -> None:
    # RQ normally imports job code in every workhorse after fork. Load the job
    # module once in the idle parent instead. It initializes no DB pool until
    # generate() runs in the child; never share live DB sockets across fork.
    import_module("studio.worker")
    connection = redis.from_url(os.getenv("REDIS_URL", "redis://redis:6379/0"))
    worker = Worker(["generation"], connection=connection)
    worker.work(with_scheduler=True)


if __name__ == "__main__":
    main()
