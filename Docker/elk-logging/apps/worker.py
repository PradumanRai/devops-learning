"""Demo background worker: processes jobs, retries, and occasionally fails."""
import json, random, sys, time, traceback
from datetime import datetime, timezone

def log(level, event, **fields):
    rec = {"ts": datetime.now(timezone.utc).isoformat(),
           "level": level, "service": "worker", "event": event, **fields}
    stream = sys.stderr if level in ("ERROR", "CRITICAL") else sys.stdout
    print(json.dumps(rec), file=stream, flush=True)

job = 1000
log("INFO", "worker_started", queue="emails")
while True:
    job += 1
    log("INFO", "job_started", job_id=job)
    time.sleep(random.uniform(0.5, 2))
    r = random.random()
    if r < 0.08:
        try:
            raise ValueError("invalid recipient address")
        except ValueError:
            # Tip: put the traceback in ONE field. Multi-line tracebacks printed as plain text
            # would arrive as separate, unrelated log events through the GELF driver.
            log("ERROR", "job_failed", job_id=job, traceback=traceback.format_exc())
    elif r < 0.2:
        log("WARN", "job_retry", job_id=job, attempt=2, reason="smtp 421 try again later")
    else:
        log("INFO", "job_done", job_id=job, duration_ms=random.randint(50, 900))
    time.sleep(random.uniform(0.5, 2))
