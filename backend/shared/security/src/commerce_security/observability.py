"""Bounded-label HTTP metrics and secret-free request correlation for all APIs."""
from contextlib import contextmanager
from contextvars import ContextVar
import json
import logging
import re
import time
from uuid import uuid4

from fastapi import Response, Request
from fastapi.responses import JSONResponse
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, ProcessCollector, generate_latest, CONTENT_TYPE_LATEST

_request_id = ContextVar("commerce_request_id", default=None)
log = logging.getLogger("commerce.http")
log.setLevel(logging.INFO)
log.propagate = False
if not log.handlers:
    log.addHandler(logging.StreamHandler())


def request_headers():
    value = _request_id.get()
    return {"X-Request-ID": value} if value else {}


@contextmanager
def request_scope(value=None):
    token = _request_id.set(value or uuid4().hex)
    try:
        yield
    finally:
        _request_id.reset(token)


class Telemetry:
    def __init__(self, service):
        self.service = service
        self.registry = CollectorRegistry()
        ProcessCollector(registry=self.registry)
        self.requests = Counter("commerce_http_requests_total", "Completed HTTP requests", ["service", "method", "route", "status"], registry=self.registry)
        self.latency = Histogram("commerce_http_request_duration_seconds", "HTTP duration", ["service", "method", "route"], registry=self.registry, buckets=(.01,.05,.1,.25,.5,1,2,5,10,30))
        self.inflight = Gauge("commerce_http_inflight", "In-progress HTTP requests", ["service"], registry=self.registry)


class RequestTelemetry:
    def __init__(self, app, telemetry):
        self.app, self.telemetry = app, telemetry

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] in ("/metrics", "/health"):
            return await self.app(scope, receive, send)
        supplied = dict(scope.get("headers", [])).get(b"x-request-id", b"").decode("latin1")
        correlation = supplied if re.fullmatch(r"[A-Za-z0-9._-]{1,128}", supplied) else uuid4().hex
        scope.setdefault("state", {})["request_id"] = correlation
        token = _request_id.set(correlation)
        method = scope["method"] if scope["method"] in {"GET","POST","PUT","PATCH","DELETE","HEAD","OPTIONS"} else "OTHER"
        started, status = time.perf_counter(), 500
        self.telemetry.inflight.labels(self.telemetry.service).inc()

        async def traced_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = [(key,value) for key,value in message.get("headers",[]) if key.lower() != b"x-request-id"]
                message = {**message, "headers": headers + [(b"x-request-id",correlation.encode())]}
            await send(message)

        try:
            await self.app(scope, receive, traced_send)
        finally:
            elapsed = time.perf_counter() - started
            route = getattr(scope.get("route"), "path", "__unmatched__")
            self.telemetry.requests.labels(self.telemetry.service, method, route, str(status)).inc()
            self.telemetry.latency.labels(self.telemetry.service, method, route).observe(elapsed)
            self.telemetry.inflight.labels(self.telemetry.service).dec()
            log.info(json.dumps({"service": self.telemetry.service, "request_id":correlation, "method":method, "route":route, "status":status, "duration_seconds":round(elapsed,6)}))
            _request_id.reset(token)


def instrument(app, service):
    telemetry = Telemetry(service)
    app.state.telemetry = telemetry
    app.add_middleware(RequestTelemetry, telemetry=telemetry)

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        return Response(generate_latest(telemetry.registry), headers={"Content-Type":CONTENT_TYPE_LATEST, "Cache-Control":"no-store"})

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, error: Exception):
        return JSONResponse({"detail":"Internal server error"},status_code=500,headers={"X-Request-ID":getattr(request.state,"request_id",uuid4().hex)})

    return telemetry
