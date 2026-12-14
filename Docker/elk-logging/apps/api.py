"""Demo API service: emits one JSON log line per simulated request."""
import json, random, sys, time
from datetime import datetime, timezone

PATHS = ["/users", "/orders", "/orders/42", "/search", "/login", "/health"]

def log(level, event, **fields):
    rec = {"ts": datetime.now(timezone.utc).isoformat(),
           "level": level, "service": "api", "event": event, **fields}
    stream = sys.stderr if level in ("ERROR", "CRITICAL") else sys.stdout
    print(json.dumps(rec), file=stream, flush=True)

log("INFO", "startup", version="1.4.2")
while True:
    path = random.choice(PATHS)
    latency = int(random.lognormvariate(4.5, 0.7))
    r = random.random()
    if r < 0.05:
        log("ERROR", "request_failed", path=path, status=500, latency_ms=latency + 2000,
            error="DatabaseTimeout", detail="connection to db-primary timed out after 2000ms",
            user_id=random.randint(1, 50))
    elif r < 0.15:
        log("WARN", "slow_request", path=path, status=200, latency_ms=latency + 800,
            user_id=random.randint(1, 50))
    else:
        log("INFO", "request", path=path, status=200, latency_ms=latency,
            user_id=random.randint(1, 50))
    time.sleep(random.uniform(0.3, 1.5))
