import os
import socket

from flask import Flask, jsonify, request

app = Flask(__name__)


@app.route("/")
def index():
    return jsonify(
        app="flask-app",
        container=socket.gethostname(),  # changes per replica when scaled
        message="Hello from Flask behind Nginx!",
        seen_headers={
            "Host": request.headers.get("Host"),
            "X-Real-IP": request.headers.get("X-Real-IP"),
            "X-Forwarded-For": request.headers.get("X-Forwarded-For"),
            "X-Forwarded-Proto": request.headers.get("X-Forwarded-Proto"),
        },
    )


@app.route("/health")
def health():
    return jsonify(status="ok")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")))
