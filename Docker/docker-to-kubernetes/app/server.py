#!/usr/bin/env python3
"""Small standard-library HTTP app for the Docker-to-Kubernetes migration lab."""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(os.getenv("PORT", "8080"))
APP_MESSAGE = os.getenv("APP_MESSAGE", "Hello from the Docker-to-Kubernetes migration demo")
APP_ENV = os.getenv("APP_ENV", "development")
DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))
COUNTER_FILE = DATA_DIR / "visits.txt"


class Handler(BaseHTTPRequestHandler):
    def _send(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            return self._send(200, {"status": "healthy"})
        if self.path == "/ready":
            return self._send(200, {"status": "ready", "data_dir_writable": os.access(DATA_DIR, os.W_OK)})
        if self.path == "/config":
            return self._send(200, {"message": APP_MESSAGE, "environment": APP_ENV})
        if self.path == "/visits":
            try:
                DATA_DIR.mkdir(parents=True, exist_ok=True)
                count = int(COUNTER_FILE.read_text()) if COUNTER_FILE.exists() else 0
                count += 1
                COUNTER_FILE.write_text(str(count))
                return self._send(200, {"visits": count, "storage": str(COUNTER_FILE)})
            except (OSError, ValueError) as exc:
                return self._send(500, {"error": "persistent storage unavailable", "detail": str(exc)})
        if self.path == "/":
            return self._send(200, {
                "application": "docker-to-kubernetes",
                "message": APP_MESSAGE,
                "environment": APP_ENV,
                "hostname": os.uname().nodename,
                "endpoints": ["/health", "/ready", "/config", "/visits"],
            })
        return self._send(404, {"error": "not found"})

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args), flush=True)


if __name__ == "__main__":
    print(f"Starting app on 0.0.0.0:{PORT}; data directory={DATA_DIR}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
