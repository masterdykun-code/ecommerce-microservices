import socket

import httpx
import pytest

from conftest import unused_port
from testsupport.gateway import nginx_prefix, running_gateway


@pytest.mark.parametrize("method,path,service", [
    ("POST", "/auth/register", "auth"), ("POST", "/auth/login", "auth"), ("GET", "/auth/me", "auth"),
    ("POST", "/auth/email/request-code", "auth"), ("POST", "/auth/email/verify", "auth"),
    ("POST", "/auth/password/request-code", "auth"), ("POST", "/auth/password/reset", "auth"), ("POST", "/auth/password/verify-code", "auth"), ("PATCH", "/auth/me", "auth"),
    ("GET", "/auth/google/config", "auth"), ("POST", "/auth/google", "auth"), ("POST", "/auth/google/link", "auth"),
    ("POST", "/auth/logout", "auth"), ("POST", "/auth/logout-all", "auth"),
    ("GET", "/auth/admin/customers?active=false", "auth"), ("GET", "/auth/admin/audit", "auth"),
    ("PATCH", "/auth/admin/customers/70a5858d-e7c9-4c4e-911b-ea93b2dc6adb/status", "auth"),
    ("POST", "/products/media", "product"), ("GET", "/orders/admin/list", "order"),
    ("GET", "/products?search=keyboard&limit=2", "product"),
    ("PATCH", "/products/42/stock", "product"),
    ("POST", "/auth/phone/change/request-code", "auth"), ("POST", "/auth/phone/change/confirm", "auth"),
    ("GET", "/cart", "cart"), ("PUT", "/cart/items/42", "cart"),
    ("POST", "/orders/checkout", "order"), ("POST", "/orders/some-order/pay", "order"),
    ("GET", "/payments/some-payment", "payment"),
    ("GET", "/payments/vnpay/ipn?vnp_TxnRef=sandbox-test", "payment_ipn"),
    ("POST", "/reviews", "review"), ("GET", "/reviews/summary?product_id=42", "review"),
    ("PATCH", "/reviews/some-review", "review"),
])
def test_business_routes_preserve_method_path_query_and_body(method, path, service, gateway):
    client, states, addresses, prefix, port = gateway
    response = client.request(method, path, content=b'{"quantity":2}', headers={"Content-Type": "application/json"})
    assert response.status_code == 200
    echoed = response.json()
    assert echoed["service"] == service and echoed["method"] == method and echoed["path"] == path
    assert echoed["body"] == '{"quantity":2}'
    assert len(states[service].calls) == 1


def test_credentials_are_forwarded_and_untrusted_identity_internal_headers_are_removed(gateway):
    client, states, addresses, prefix, port = gateway
    response = client.post("/orders/checkout", content=b'{"password":"not-for-logs"}', headers={
        "Authorization": "Bearer jwt-secret-not-for-logs", "Idempotency-Key": "checkout-key-001",
        "X-Internal-Token": "internal-secret-not-for-logs", "X-User-ID": "another-customer",
        "X-Role": "admin", "X-Forwarded-For": "203.0.113.7", "Forwarded": "for=203.0.113.7",
        "X-Request-ID": "client-cannot-choose-this", "X-Forwarded-Prefix": "/internal",
    })
    assert response.status_code == 200
    headers = {k.lower(): v for k, v in response.json()["headers"].items()}
    assert headers["authorization"] == "Bearer jwt-secret-not-for-logs"
    assert headers["idempotency-key"] == "checkout-key-001"
    for forbidden in ("x-internal-token", "x-user-id", "x-role", "forwarded", "x-forwarded-prefix"):
        assert forbidden not in headers
    assert headers["x-forwarded-for"] == "127.0.0.1"
    assert headers["x-request-id"] == response.headers["x-request-id"] != "client-cannot-choose-this"
    access_log = (prefix / "logs/access.log").read_text(encoding="utf-8")
    assert "not-for-logs" not in access_log


@pytest.mark.parametrize("path", [
    "/internal", "/internal/stock/reservations", "/internal/payments", "/internal/carts/customer",
    "//internal/payments", "/%69nternal/payments", "/%2569nternal/payments",
    "/products/%2e%2e/internal/payments", "/docs/%2e%2e/internal/payments", "/auth/internal/payments",
])
def test_internal_and_encoded_paths_never_reach_backend_even_with_internal_token(path, gateway):
    client, states, addresses, prefix, port = gateway
    with socket.create_connection(("127.0.0.1", port), timeout=3) as connection:
        raw = (f"POST {path} HTTP/1.1\r\nHost: localhost\r\nX-Internal-Token: trusted-token\r\n"
               "Content-Length: 2\r\nConnection: close\r\n\r\n{}")
        connection.sendall(raw.encode())
        response = connection.recv(4096)
    assert response.split(b"\r\n", 1)[0].split()[1] == b"404"
    assert all(not state.calls for state in states.values())


@pytest.mark.parametrize("service", ["auth", "product", "cart", "order", "payment", "review"])
def test_swagger_and_openapi_select_the_right_service(service, gateway):
    client, states, addresses, prefix, port = gateway
    docs = client.get(f"/docs/{service}")
    assert docs.status_code == 200 and f"/openapi/{service}.json" in docs.text
    schema = client.get(f"/openapi/{service}.json")
    assert schema.status_code == 200 and schema.json()["service"] == service
    assert schema.json()["path"] == "/openapi.json"
    assert f"/health/{service}" in schema.json()["paths"]


def test_gateway_health_is_liveness_and_service_health_is_proxied(gateway):
    client, states, addresses, prefix, port = gateway
    assert client.get("/health").json() == {"status": "ok", "service": "gateway"}
    for service in ("auth", "product", "cart", "order", "payment", "review"):
        assert client.get(f"/health/{service}").json()["service"] == service
    assert client.get("/unknown").status_code == 404


def test_storefront_and_deep_links_serve_html_without_opening_api_paths(gateway):
    from pathlib import Path
    import re
    if not (Path(__file__).resolve().parents[2] / 'frontend/dist/index.html').exists():
        pytest.skip('Build frontend with npm run build to verify static serving')
    client, states, addresses, prefix, port = gateway
    for path in ('/', '/san-pham', '/san-pham/1', '/don-hang', '/tai-khoan', '/quan-ly', '/ve-moc', '/lien-he'):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers['content-type'].startswith('text/html')
        assert '<div id="root">' in response.text
    bundle = re.search(r'src="(/assets/[^\"]+\.js)"', response.text).group(1)
    asset = client.get(bundle)
    assert asset.status_code == 200 and 'javascript' in asset.headers['content-type']
    assert 'immutable' in asset.headers['cache-control']
    assert client.get('/images/mug.jpg').headers['content-type'] == 'image/jpeg'
    assert client.get('/assets/missing.js').status_code == 404
    assert client.get('/internal/payments').status_code == 404
    assert client.get('/auth/unknown').status_code == 404
    assert all(not state.calls for state in states.values())


@pytest.mark.parametrize('method,path', [('POST','/auth/phone/request-code'),('POST','/auth/phone/verify'),('GET','/auth/phone/test-message')])
def test_removed_phone_sms_routes_never_reach_auth(method, path, gateway):
    client, states, *_ = gateway
    assert client.request(method, path).status_code == 404
    assert not states['auth'].calls


@pytest.mark.parametrize("status", [401, 409, 502, 503])
def test_backend_errors_preserve_business_recovery_details(status, gateway):
    client, states, addresses, prefix, port = gateway
    states["order"].status = status
    response = client.post("/orders/checkout", json={})
    assert response.status_code == status
    assert response.json()["detail"] == {"order_id": "existing-order", "order_status": "PAYMENT_PENDING"}
    if status == 401:
        assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("mode", ["close", "slow"])
def test_upstream_disconnect_or_timeout_returns_503_without_replaying_post(mode, gateway):
    client, states, addresses, prefix, port = gateway
    states["order"].mode = mode
    response = client.post("/orders/checkout", json={}, headers={"Idempotency-Key": "one-checkout"})
    assert response.status_code == 503
    assert "retry" in response.json()["detail"]
    assert len(states["order"].calls) == 1
    assert client.get("/health").status_code == 200
    states["order"].mode = None
    retry = client.post("/orders/checkout", json={}, headers={"Idempotency-Key": "one-checkout"})
    assert retry.status_code == 200 and len(states["order"].calls) == 2


def test_ipn_can_arrive_when_the_payment_api_is_unavailable(gateway):
    client, states, *_ = gateway
    states["payment"].mode = "close"
    assert client.get("/payments/config").status_code == 503
    callback = client.get("/payments/vnpay/ipn?vnp_TxnRef=sandbox-test")
    assert callback.status_code == 200 and callback.json()["service"] == "payment_ipn"
    assert len(states["payment"].calls) == len(states["payment_ipn"].calls) == 1


def test_oversized_body_is_rejected_before_proxying(gateway):
    client, states, addresses, prefix, port = gateway
    response = client.post("/products", content=b"x" * (1024 * 1024 + 1))
    assert response.status_code == 413
    assert not states["product"].calls


def test_larger_body_limit_is_scoped_to_photo_uploads(gateway):
    client, states, *_ = gateway
    payload = b"x" * (1024 * 1024 + 1)
    uid = "291a37de-8268-4be9-b89d-d012b0b0ab25"
    for path in ("/reviews", f"/reviews/{uid}", f"/orders/{uid}/returns"):
        assert client.post(path, content=payload).status_code == 413
    for path in ("/reviews/with-images", f"/reviews/{uid}/with-images", f"/orders/{uid}/returns/with-images"):
        assert client.post(path, content=payload).status_code == 200
    assert len(states["review"].calls) == 2 and len(states["order"].calls) == 1


def test_authentication_is_rate_limited_by_actual_remote_address(gateway, tmp_path):
    client, states, addresses, prefix, port = gateway
    with running_gateway(nginx_prefix(tmp_path / "limited"), unused_port(), addresses, rate="1r/m") as url:
        with httpx.Client(base_url=url, trust_env=False) as limited:
            replies = [limited.post("/auth/login", json={}, headers={"X-Forwarded-For": f"203.0.113.{i}"}) for i in range(15)]
    assert any(reply.status_code == 429 for reply in replies)
    assert len(states["auth"].calls) <= 11
    assert all(reply.headers.get("retry-after") == "60" for reply in replies if reply.status_code == 429)


@pytest.mark.parametrize("protocol,expected", [("https","https"),("http","http"),("javascript","http")])
def test_trusted_edge_preserves_original_client_and_valid_protocol_only(gateway,tmp_path,protocol,expected):
    _,states,addresses,_,_=gateway
    from conftest import unused_port
    port=unused_port()
    with running_gateway(nginx_prefix(tmp_path/"trusted-edge"),port,addresses,trusted_proxy="127.0.0.1/32") as url:
        with httpx.Client(base_url=url,trust_env=False) as client:
            response=client.get('/products',headers={'X-Forwarded-For':'203.0.113.20','X-Forwarded-Proto':protocol})
    assert response.status_code==200
    headers={k.lower():v for k,v in response.json()['headers'].items()}
    assert headers['x-forwarded-for']=='203.0.113.20'
    assert headers['x-forwarded-proto']==expected
