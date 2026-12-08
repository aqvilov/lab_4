from time import perf_counter

from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, generate_latest
from starlette.responses import Response


registry = CollectorRegistry()
requests = Counter("http_requests_total", "Completed HTTP requests",
                   ("method", "route", "status"), registry=registry)
duration = Histogram("http_request_duration_seconds", "HTTP request duration in seconds",
                     ("method", "route"), registry=registry)


class RequestMetrics:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] == "/metrics":
            await self.app(scope, receive, send)
            return

        start = perf_counter()
        status = 500

        async def record_status(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, record_status)
        finally:
            route = getattr(scope.get("route"), "path", "unmatched")
            requests.labels(scope["method"], route, status).inc()
            duration.labels(scope["method"], route).observe(perf_counter() - start)


def metrics():
    return Response(generate_latest(registry), headers={"Content-Type": CONTENT_TYPE_LATEST})
