"""Demo app. Behaviour is driven by the version string so failures can be simulated:
   *bad*    -> /health returns 500 (deploy is aborted, traffic never switches)
   *broken* -> /health OK but / returns 500 (caught after switch -> auto rollback)
"""
import os, json
from http.server import BaseHTTPRequestHandler, HTTPServer

VERSION = os.getenv("APP_VERSION", "v1")
COLOR = os.getenv("COLOR", "unknown")

class Handler(BaseHTTPRequestHandler):
    def _send(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            ok = "bad" not in VERSION
            return self._send(200 if ok else 500, {"status": "ok" if ok else "unhealthy"})
        ok = "broken" not in VERSION
        self._send(200 if ok else 500, {"color": COLOR, "version": VERSION})

    def log_message(self, *a):
        pass

if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
