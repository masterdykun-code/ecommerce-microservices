import json
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from testsupport.gateway import nginx_binary, nginx_prefix, running_gateway


def unused_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def handler_for(state):
    class Handler(BaseHTTPRequestHandler):
        def handle_request(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            request = {"method": self.command, "path": self.path,
                       "headers": dict(self.headers), "body": body.decode(), "service": state.name}
            state.calls.append(request)
            if state.mode == "close":
                self.connection.shutdown(socket.SHUT_RDWR)
                self.connection.close()
                return
            if state.mode == "slow":
                time.sleep(1)
            status = state.status
            content_type = "application/json"
            if self.path == "/docs":
                payload = b"<html><script>url: '/openapi.json'</script></html>"
                content_type = "text/html"
            elif self.path == "/health":
                payload = json.dumps({"status": "ok", "service": state.name}).encode()
            elif status != 200:
                payload = json.dumps({"detail": {"order_id": "existing-order", "order_status": "PAYMENT_PENDING"}}).encode()
            else:
                if self.path == "/openapi.json":
                    request["paths"] = {"/health": {"get": {}}}
                payload = json.dumps(request).encode()
            try:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(payload)))
                if status == 401:
                    self.send_header("WWW-Authenticate", "Bearer")
                self.end_headers()
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = handle_request

        def log_message(self, format, *args):
            pass

    return Handler


@pytest.fixture(scope="module")
def upstreams():
    servers, threads, states, addresses = [], [], {}, {}
    for name in ("auth", "product", "cart", "order", "payment", "payment_ipn", "review"):
        state = SimpleNamespace(name=name, calls=[], status=200, mode=None)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(state))
        server.daemon_threads = True
        thread = threading.Thread(target=lambda s=server: s.serve_forever(poll_interval=0.05), daemon=True)
        thread.start()
        servers.append(server)
        threads.append(thread)
        states[name] = state
        addresses[name] = f"127.0.0.1:{server.server_port}"
    try:
        yield states, addresses
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()
        for thread in threads:
            thread.join(timeout=2)


@pytest.fixture
def gateway(tmp_path, upstreams):
    if nginx_binary() is None:
        pytest.skip("Real nginx required: install nginx or set NGINX_BINARY")
    states, addresses = upstreams
    for state in states.values():
        state.calls.clear()
        state.status, state.mode = 200, None
    port = unused_port()
    prefix = nginx_prefix(tmp_path / "nginx")
    with running_gateway(prefix, port, addresses, timeout="250ms") as url:
        with httpx.Client(base_url=url, timeout=5, trust_env=False) as client:
            yield client, states, addresses, prefix, port
