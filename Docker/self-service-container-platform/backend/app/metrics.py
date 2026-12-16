import time

from fastapi import Request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from starlette.responses import Response

CPU = Gauge("scp_deployment_cpu_percent", "CPU usage of a deployment (%)", ["deployment", "owner"])
MEM = Gauge("scp_deployment_memory_bytes", "Memory usage of a deployment", ["deployment", "owner"])
MEM_LIMIT = Gauge("scp_deployment_memory_limit_bytes", "Memory limit of a deployment", ["deployment", "owner"])
NET_RX = Gauge("scp_deployment_network_rx_bytes", "Network bytes received", ["deployment", "owner"])
NET_TX = Gauge("scp_deployment_network_tx_bytes", "Network bytes sent", ["deployment", "owner"])
BY_STATUS = Gauge("scp_deployments", "Number of deployments by status", ["status"])
ACTIONS = Counter("scp_deployment_actions_total", "Deployment actions", ["action", "result"])
HTTP_REQS = Counter("scp_http_requests_total", "HTTP requests", ["method", "path", "status"])
HTTP_LAT = Histogram("scp_http_request_seconds", "HTTP request latency", ["method", "path"])


async def http_metrics(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    route = request.scope.get("route")
    path = getattr(route, "path", "unmatched")
    HTTP_REQS.labels(request.method, path, response.status_code).inc()
    HTTP_LAT.labels(request.method, path).observe(time.perf_counter() - start)
    return response


def forget(name: str, owner: str) -> None:
    for g in (CPU, MEM, MEM_LIMIT, NET_RX, NET_TX):
        try:
            g.remove(name, owner)
        except KeyError:
            pass


def metrics_response() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
