import os, time
from datetime import datetime
from redis import Redis
from rq import Queue

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
INTERVAL_MIN = int(os.getenv("JOB_INTERVAL_MIN") or os.getenv("SCHED_INTERVAL_MIN") or "5")
QUEUE_NAME = os.getenv("RQ_QUEUE") or "default"

r = Redis.from_url(REDIS_URL)
q = Queue(name=QUEUE_NAME, connection=r)

def enqueue_ingest():
    job = q.enqueue("tasks.ingest_and_process", job_timeout=600)
    print(f"[scheduler] enqueued queue={QUEUE_NAME} job_id={job.id} at {datetime.utcnow().isoformat()}Z", flush=True)

if __name__ == "__main__":
    print(f"[scheduler] interval={INTERVAL_MIN}min redis={REDIS_URL} queue={QUEUE_NAME}", flush=True)
    while True:
        enqueue_ingest()
        time.sleep(INTERVAL_MIN * 60)
