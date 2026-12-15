"""Tiny demo app: reads its DB password from a Docker secret, never from env vars."""
import os, http.server

def read_secret(name):
    path = f"/run/secrets/{name}"
    with open(path) as f:
        return f.read().strip()

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers()
        self.wfile.write(b"ok")

if __name__ == "__main__":
    _ = read_secret("db_password")  # loaded, never logged
    http.server.HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
