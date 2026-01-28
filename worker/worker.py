import os
import logging
from redis import Redis
from rq import Queue
from rq.worker import Worker

# 兜底：某些环境可用 SimpleWorker（不 fork），但 Docker(Linux)一般不需要
try:
    from rq.worker import SimpleWorker
except Exception:
    SimpleWorker = None

def main():
    redis_url = os.getenv("REDIS_URL", "redis://redis:6379/0")
    queue_names = [q.strip() for q in os.getenv("RQ_QUEUES", "default").split(",") if q.strip()]

    mode = os.getenv("RQ_WORKER_CLASS", "worker").lower()
    WorkerCls = Worker
    if mode in ("simple", "simpleworker") and SimpleWorker is not None:
        WorkerCls = SimpleWorker

    conn = Redis.from_url(redis_url)
    queues = [Queue(name, connection=conn) for name in queue_names]

    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    print(f"[worker] class={WorkerCls.__name__} redis={redis_url} queues={queue_names}", flush=True)

    w = WorkerCls(queues, connection=conn)
    w.work(with_scheduler=False)

if __name__ == "__main__":
    main()
