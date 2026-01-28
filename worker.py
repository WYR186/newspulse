import os
import logging
from redis import Redis
from rq import Queue
from rq.worker import Worker, SpawnWorker

def main():
    redis_url = os.getenv("REDIS_URL", "redis://redis:6379/0")
    queue_names = [q.strip() for q in os.getenv("RQ_QUEUES", "default").split(",") if q.strip()]

    # Windows 兼容：默认 SpawnWorker
    worker_mode = os.getenv("RQ_WORKER_CLASS", "spawn").lower()
    WorkerCls = SpawnWorker if worker_mode in ("spawn", "spawnworker") else Worker

    conn = Redis.from_url(redis_url)
    queues = [Queue(name, connection=conn) for name in queue_names]

    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    print(f"[worker] class={WorkerCls.__name__} redis={redis_url} queues={queue_names}", flush=True)

    w = WorkerCls(queues, connection=conn)
    w.work(with_scheduler=False)

if __name__ == "__main__":
    main()
