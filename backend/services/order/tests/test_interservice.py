"""Real HTTP between six independent processes; isolated SQLite files, not PostgreSQL."""

import os
import socket
import sqlite3
import subprocess
import sys
import time
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from testsupport.smtp import MailServer
from testsupport.gateway import nginx_binary, nginx_prefix, running_gateway


BOOTSTRAP = """
import sqlite3
import sys
from sqlalchemy import event
from sqlalchemy.engine import Engine

@event.listens_for(Engine, 'connect')
def enforce_foreign_keys(connection, record):
    if isinstance(connection, sqlite3.Connection):
        connection.execute('PRAGMA foreign_keys=ON')

from alembic import command
from alembic.config import Config
command.upgrade(Config('alembic.ini'), 'head')

if sys.argv[2] == 'auth':
    from app.database import SessionLocal
    from app.models import User
    from app.security import password_hash
    with SessionLocal() as session:
        session.add(User(email='admin@example.com', password_hash=password_hash.hash('Integration-admin-password-123'), role='admin', is_email_verified=True))
        session.commit()

import uvicorn
uvicorn.run('app.main:app', host='127.0.0.1', port=int(sys.argv[1]), log_level='warning')
"""


def unused_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


@pytest.fixture(scope="module", params=["direct", "gateway"])
def live_services(tmp_path_factory, request):
    if request.param == "gateway" and nginx_binary() is None:
        pytest.skip("Real nginx required: install nginx or set NGINX_BINARY")
    root = Path(__file__).resolve().parents[2]
    temp = tmp_path_factory.mktemp("checkout-http")
    ports = {name: unused_port() for name in ("auth", "product", "cart", "payment", "order", "review")}
    urls = {name: f"http://127.0.0.1:{port}" for name, port in ports.items()}
    paths = {name: temp / f"{name}.sqlite" for name in ports}
    if request.param == "gateway" and getattr(request.module, "PAYMENT_TEST_PROVIDER", None) == "vnpay_sandbox":
        ports["payment_ipn"] = unused_port()
        urls["payment_ipn"] = f"http://127.0.0.1:{ports['payment_ipn']}"
    processes, logs = {}, []
    mailbox = MailServer(temp/"mail.jsonl",require_code=not getattr(request.module,"ORDER_EMAIL_TEST_ENABLED",False))
    paths["mail"] = mailbox.path
    def start_service(name):
        service = "payment" if name == "payment_ipn" else name
        env = dict(os.environ, DATABASE_URL=f"sqlite+pysqlite:///{paths[service].as_posix()}",
                   PRODUCT_SERVICE_URL=urls["product"], CART_SERVICE_URL=urls["cart"],
                   PAYMENT_SERVICE_URL=urls["payment"], INTERNAL_API_TOKEN="integration-test-token",
                   ORDER_SERVICE_URL=urls["order"],
                   ORDER_EMAIL_ENABLED="true" if getattr(request.module,"ORDER_EMAIL_TEST_ENABLED",False) else "false",
                   PAYMENT_PROVIDER=getattr(request.module,"PAYMENT_TEST_PROVIDER","mock"),
                   VNPAY_TMN_CODE="INTEGRATION", VNPAY_HASH_SECRET="integration-sandbox-secret-only",
                   VNPAY_RETURN_URL="http://localhost:8080/thanh-toan/ket-qua",
                   JWT_SECRET_KEY="integration-jwt-secret-key-at-least-32-bytes-long",
                   JWT_ISSUER="cloud-ecommerce-auth", JWT_AUDIENCE="cloud-ecommerce",
                   SERVICE_TIMEOUT_SECONDS="2", CATALOG_TIMEOUT_SECONDS="2",
                   EMAIL_VERIFICATION_REQUIRED="true", REQUIRE_SHIPPING_ADDRESS="false", REQUIRE_ACCOUNT_PHONE="true" if request.module.__name__.endswith("test_browser") else "false", APP_ENV="development", AUTH_SERVICE_URL=urls["auth"],
                   SMTP_HOST="127.0.0.1", SMTP_PORT=str(mailbox.port), SMTP_FROM="shop@example.com", SMTP_STARTTLS="false", SMTP_SSL="false", MEDIA_ROOT=str(temp/"uploads"),
                   AUTH_SESSION_CHECK_URL="" if service == "auth" else urls["auth"]+"/internal/auth/introspect")
        log = open(temp / f"{name}.log", "w+", encoding="utf-8")
        logs.append(log)
        bootstrap = BOOTSTRAP if name != "payment_ipn" else (
            "import sys, uvicorn\n"
            "uvicorn.run('app.ipn_main:app', host='127.0.0.1', port=int(sys.argv[1]), log_level='warning')"
        )
        process = subprocess.Popen(
            [sys.executable, "-c", bootstrap, str(ports[name]), service],
            cwd=root / service, env=env, stdout=log, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        processes[name] = process
        deadline = time.monotonic() + 15
        ready = False
        with httpx.Client(timeout=0.5, trust_env=False) as probe:
            while process.poll() is None and time.monotonic() < deadline:
                try:
                    ready = probe.get(f"{urls[name]}/health").status_code == 200
                except httpx.RequestError:
                    pass
                if ready:
                    break
                time.sleep(0.1)
        if not ready:
            log.flush()
            log.seek(0)
            pytest.fail(f"{name} did not start: {log.read()}")

    def stop_service(name):
        process = processes[name]
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)

    try:
        for name in ports:
            start_service(name)
        with httpx.Client(timeout=5, trust_env=False) as http:
            http.test_mailbox = mailbox.messages
            http.test_smtp_port = mailbox.port
            http.test_deliveries = mailbox.deliveries
            http.test_internal_urls = dict(urls)
            http.test_stop_service = stop_service
            http.test_start_service = start_service
            if request.param == "gateway":
                upstreams = {name: f"127.0.0.1:{port}" for name, port in ports.items()}
                with running_gateway(nginx_prefix(temp / "nginx"), unused_port(), upstreams) as gateway_url:
                    yield http, {name: gateway_url for name in urls}, paths
            else:
                yield http, urls, paths
    finally:
        mailbox.close()
        for name in reversed(processes):
            stop_service(name)
        for log in logs:
            log.close()


def customer_headers(http, urls):
    credentials = {"email": f"customer-{uuid4().hex}@example.com", "password": "Integration-customer-password-123"}
    registered = http.post(f"{urls['auth']}/auth/register", json=credentials)
    assert registered.status_code == 201
    assert http.post(f"{urls['auth']}/auth/email/request-code", json={"email":credentials["email"]}).status_code == 202
    code = http.test_mailbox[credentials["email"]][-1]
    assert http.post(f"{urls['auth']}/auth/email/verify", json={"email":credentials["email"],"code":code}).status_code == 200
    login = http.post(f"{urls['auth']}/auth/login", json=credentials)
    assert login.status_code == 200
    return UUID(registered.json()["id"]), {"Authorization": "Bearer " + login.json()["access_token"], "Idempotency-Key": str(uuid4())}


def admin_headers(http, urls):
    login = http.post(f"{urls['auth']}/auth/login", json={
        "email": "admin@example.com", "password": "Integration-admin-password-123",
    })
    assert login.status_code == 200
    return {"Authorization": "Bearer " + login.json()["access_token"]}


def test_real_checkout_and_cancellation_verify_all_three_databases(live_services):
    http, urls, paths = live_services
    customer, headers = customer_headers(http, urls)
    created = http.post(f"{urls['product']}/products", headers=admin_headers(http, urls), json={
        "name": "HTTP integration product", "price": "12.25", "stock": 4,
    })
    assert created.status_code == 201
    product = created.json()
    listed = http.get(f"{urls['product']}/products").json()
    assert any(p["id"] == product["id"] for p in listed)
    added = http.put(f"{urls['cart']}/cart/items/{product['id']}", headers=headers, json={"quantity": 2})
    assert added.status_code == 200
    checkout = http.post(f"{urls['order']}/orders/checkout", headers=headers, json={})
    assert checkout.status_code == 201, checkout.text
    order = checkout.json()
    assert order["status"] == "PENDING_PAYMENT"
    assert Decimal(order["total_amount"]) == Decimal("24.50")
    with sqlite3.connect(paths["order"]) as db:
        stored = db.execute("SELECT status, total_amount FROM orders WHERE id = ?", (UUID(order["id"]).hex,)).fetchone()
        assert stored == ("PENDING_PAYMENT", 24.5)
        lines = db.execute("SELECT product_id, quantity, unit_price FROM order_items WHERE order_id = ?",
                           (UUID(order["id"]).hex,)).fetchall()
        assert lines == [(product["id"], 2, 12.25)]
    with sqlite3.connect(paths["product"]) as db:
        assert db.execute("SELECT stock FROM products WHERE id = ?", (product["id"],)).fetchone() == (2,)
        assert db.execute("SELECT status FROM inventory_reservations WHERE order_id = ?",
                          (UUID(order["id"]).hex,)).fetchone() == ("RESERVED",)
    with sqlite3.connect(paths["cart"]) as db:
        assert db.execute("SELECT quantity FROM cart_items WHERE customer_id = ? AND product_id = ?",
                          (customer.hex, product["id"])).fetchone() == (2,)

    replay = http.post(f"{urls['order']}/orders/checkout", headers=headers, json={})
    assert replay.status_code == 200 and replay.json()["id"] == order["id"]
    for _ in range(2):
        cancelled = http.post(f"{urls['order']}/orders/{order['id']}/cancel", headers=headers)
        assert cancelled.status_code == 200 and cancelled.json()["status"] == "CANCELLED"
    with sqlite3.connect(paths["product"]) as db:
        assert db.execute("SELECT stock FROM products WHERE id = ?", (product["id"],)).fetchone() == (4,)
        assert db.execute("SELECT status FROM inventory_reservations WHERE order_id = ?",
                          (UUID(order["id"]).hex,)).fetchone() == ("RELEASED",)
    with sqlite3.connect(paths["order"]) as db:
        assert db.execute("SELECT status FROM orders WHERE id = ?", (UUID(order["id"]).hex,)).fetchone() == ("CANCELLED",)


def test_real_checkout_rechecks_stock_after_product_was_added_to_cart(live_services):
    http, urls, paths = live_services
    customer, headers = customer_headers(http, urls)
    admin = admin_headers(http, urls)
    product = http.post(f"{urls['product']}/products", headers=admin, json={
        "name": "Stock changes before checkout", "price": "9.99", "stock": 2,
    }).json()
    added = http.put(f"{urls['cart']}/cart/items/{product['id']}", headers=headers, json={"quantity": 1})
    assert added.status_code == 200
    updated = http.patch(f"{urls['product']}/products/{product['id']}/stock", headers=admin, json={"stock": 0, "expected_stock_version": product["stock_version"]})
    assert updated.status_code == 200
    checkout = http.post(f"{urls['order']}/orders/checkout", headers=headers, json={})
    assert checkout.status_code == 409
    with sqlite3.connect(paths["order"]) as db:
        assert db.execute("SELECT COUNT(*) FROM orders WHERE customer_id = ?", (customer.hex,)).fetchone() == (0,)
    with sqlite3.connect(paths["product"]) as db:
        assert db.execute("SELECT stock FROM products WHERE id = ?", (product["id"],)).fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM inventory_reservation_items WHERE product_id = ?",
                          (product["id"],)).fetchone() == (0,)


@pytest.mark.parametrize("outcome,order_state,payment_state,reservation_state,remaining", [
    ("success", "PAID", "SUCCEEDED", "COMMITTED", 2),
    ("failure", "PAYMENT_FAILED", "FAILED", "RELEASED", 4),
])
def test_real_payment_and_replay_verify_four_databases(
    outcome, order_state, payment_state, reservation_state, remaining, live_services
):
    http, urls, paths = live_services
    customer, headers = customer_headers(http, urls)
    product_response = http.post(f"{urls['product']}/products", headers=admin_headers(http, urls), json={
        "name": f"Payment HTTP {outcome}", "price": "12.25", "stock": 4,
    })
    assert product_response.status_code == 201
    product = product_response.json()
    added = http.put(f"{urls['cart']}/cart/items/{product['id']}", headers=headers, json={"quantity": 2})
    assert added.status_code == 200
    checkout_response = http.post(f"{urls['order']}/orders/checkout", headers=headers, json={})
    assert checkout_response.status_code == 201
    order = checkout_response.json()
    result = http.post(f"{urls['order']}/orders/{order['id']}/pay", headers=headers, json={"outcome": outcome})
    assert result.status_code == 200, result.text
    paid = result.json()
    assert paid["status"] == order_state and paid["payment_status"] == payment_state
    payment_read = http.get(f"{urls['payment']}/payments/{paid['payment_id']}", headers=headers)
    assert payment_read.status_code == 200
    assert payment_read.json()["order_id"] == order["id"]
    assert Decimal(payment_read.json()["amount"]) == Decimal("24.50")
    for _ in range(2):
        replay = http.post(f"{urls['order']}/orders/{order['id']}/pay", headers=headers, json={"outcome": outcome})
        assert replay.status_code == 200 and replay.json() == paid
    wrong_result = "failure" if outcome == "success" else "success"
    assert http.post(f"{urls['order']}/orders/{order['id']}/pay", headers=headers, json={"outcome": wrong_result}).status_code == 409
    assert http.post(f"{urls['order']}/orders/{order['id']}/cancel", headers=headers).status_code == 409

    with sqlite3.connect(paths["order"]) as db:
        stored = db.execute(
            "SELECT status, total_amount, currency, payment_id, payment_status FROM orders WHERE id = ?",
            (UUID(order["id"]).hex,),
        ).fetchone()
        assert stored == (order_state, 24.5, "VND", UUID(paid["payment_id"]).hex, payment_state)
        assert db.execute("SELECT quantity, unit_price FROM order_items WHERE order_id = ?",
                          (UUID(order["id"]).hex,)).fetchall() == [(2, 12.25)]
    with sqlite3.connect(paths["payment"]) as db:
        rows = db.execute("SELECT id, amount, currency, status, customer_id FROM payments WHERE order_id = ?",
                          (UUID(order["id"]).hex,)).fetchall()
        assert rows == [(UUID(paid["payment_id"]).hex, 24.5, "VND", payment_state, customer.hex)]
    with sqlite3.connect(paths["product"]) as db:
        assert db.execute("SELECT stock FROM products WHERE id = ?", (product["id"],)).fetchone() == (remaining,)
        assert db.execute("SELECT status FROM inventory_reservations WHERE order_id = ?",
                          (UUID(order["id"]).hex,)).fetchone() == (reservation_state,)
    with sqlite3.connect(paths["cart"]) as db:
        assert db.execute("SELECT quantity FROM cart_items WHERE customer_id = ? AND product_id = ?",
                          (customer.hex, product["id"])).fetchone() == (None if outcome == "success" else (2,))


def test_real_auth_prevents_role_and_customer_header_spoofing(live_services):
    http, urls, paths = live_services
    alice, alice_headers = customer_headers(http, urls)
    bob, bob_headers = customer_headers(http, urls)
    forbidden = http.post(f"{urls['product']}/products", headers=bob_headers, json={
        "name": "Forbidden product", "price": "1.00", "stock": 10,
    })
    assert forbidden.status_code == 403
    admin = admin_headers(http, urls)
    created = http.post(f"{urls['product']}/products", headers=admin, json={
        "name": "JWT ownership test", "price": "5.00", "stock": 2,
    })
    assert created.status_code == 201
    product = created.json()
    spoofed = dict(alice_headers, **{"X-User-ID": str(bob), "X-Role": "admin"})
    added = http.put(f"{urls['cart']}/cart/items/{product['id']}", headers=spoofed, json={"quantity": 1})
    assert added.status_code == 200
    assert http.get(f"{urls['cart']}/cart", headers=spoofed).json()["customer_id"] == str(alice)
    assert http.get(f"{urls['cart']}/cart", headers=bob_headers).json()["items"] == []
    checkout = http.post(f"{urls['order']}/orders/checkout", headers=spoofed, json={})
    assert checkout.status_code == 201 and checkout.json()["customer_id"] == str(alice)
    order_id = checkout.json()["id"]
    impersonation = dict(bob_headers, **{"X-User-ID": str(alice)})
    assert http.get(f"{urls['order']}/orders/{order_id}", headers=impersonation).status_code == 404
    assert http.post(f"{urls['order']}/orders/{order_id}/pay", headers=impersonation, json={"outcome": "success"}).status_code == 404
    paid = http.post(f"{urls['order']}/orders/{order_id}/pay", headers=alice_headers, json={"outcome": "success"})
    assert paid.status_code == 200 and paid.json()["status"] == "PAID"
    assert http.get(f"{urls['payment']}/payments/{paid.json()['payment_id']}", headers=impersonation).status_code == 404
    assert http.get(f"{urls['cart']}/cart", headers={"X-User-ID": str(alice)}).status_code == 401
    internal_body = {"order_id": str(uuid4()), "items": [{"product_id": product["id"], "quantity": 1}]}
    internal_status = http.post(f"{urls['product']}/internal/stock/reservations", headers=admin, json=internal_body).status_code
    assert internal_status == (404 if urls["auth"] == urls["product"] else 401)
    with sqlite3.connect(paths["auth"]) as db:
        rows = db.execute("SELECT role, password_hash FROM users WHERE id IN (?, ?)", (alice.hex, bob.hex)).fetchall()
        assert len(rows) == 2 and all(role == "customer" and encoded.startswith("$argon2id$") for role, encoded in rows)
    with sqlite3.connect(paths["cart"]) as db:
        assert db.execute("SELECT customer_id FROM cart_items WHERE product_id = ?", (product["id"],)).fetchall() == []


def test_invalid_bearer_is_rejected_by_every_public_protected_service(live_services):
    http, urls, paths = live_services
    forged = {"Authorization": "Bearer invalid.jwt.signature", "X-User-ID": str(uuid4())}
    for name, path in (("auth", "/auth/me"), ("cart", "/cart"), ("order", "/orders"),
                       ("payment", f"/payments/{uuid4()}")):
        response = http.get(urls[name] + path, headers=forged)
        assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"
    write = http.post(f"{urls['product']}/products", headers=forged,
                      json={"name": "Invalid bearer", "price": "1.00", "stock": 1})
    assert write.status_code == 401


def test_real_swagger_openapi_and_health_are_available_for_each_service(live_services):
    http, urls, paths = live_services
    via_gateway = urls["auth"] == urls["product"]
    for service, url in urls.items():
        docs_path = f"/docs/{service}" if via_gateway else "/docs"
        schema_path = f"/openapi/{service}.json" if via_gateway else "/openapi.json"
        health_path = f"/health/{service}" if via_gateway else "/health"
        docs = http.get(url + docs_path)
        assert docs.status_code == 200 and schema_path in docs.text
        schema = http.get(url + schema_path)
        assert schema.status_code == 200 and schema.json()["openapi"].startswith("3.")
        assert health_path in schema.json()["paths"]
        assert http.get(url + health_path).json() == {"status": "ok", "database": "ok"}
    if via_gateway:
        assert http.get(urls["auth"] + "/health").json() == {"status": "ok", "service": "gateway"}


def test_real_delivered_purchase_allows_review_and_moderation_preserves_order_and_stock(live_services):
    http, urls, paths = live_services
    customer, headers = customer_headers(http, urls)
    other, other_headers = customer_headers(http, urls)
    admin = admin_headers(http, urls)
    product_response = http.post(f"{urls['product']}/products", headers=admin,
                                 json={"name": "Verified review", "price": "7.50", "stock": 3})
    assert product_response.status_code == 201
    product_id = product_response.json()["id"]
    assert http.put(f"{urls['cart']}/cart/items/{product_id}", headers=headers, json={"quantity": 1}).status_code == 200
    checkout = http.post(f"{urls['order']}/orders/checkout", headers=headers, json={"shipping":{"full_name":"Review Buyer","phone":"+84901234567","address":"123 Review Street","city":"Ha Noi"}})
    assert checkout.status_code == 201
    order_id = checkout.json()["id"]
    paid = http.post(f"{urls['order']}/orders/{order_id}/pay", headers=headers, json={"outcome": "success"})
    assert paid.status_code == 200 and paid.json()["status"] == "PAID"
    before_delivery=http.post(f"{urls['review']}/reviews",headers=headers,json={"product_id":product_id,"rating":5})
    assert before_delivery.status_code==403
    previous="UNFULFILLED"
    for state in ("PACKING","SHIPPED","DELIVERED"):
        response=http.patch(f"{urls['order']}/orders/admin/{order_id}/fulfillment",headers=admin,
            json={"expected_status":previous,"status":state,**({"courier":"Test carrier","tracking_number":"TEST-REVIEW"} if state=="SHIPPED" else {})})
        assert response.status_code==200,response.text
        previous=state
    body = {"product_id": product_id, "rating": 5, "comment": " Good item "}
    for no_purchase in (other_headers, admin):
        assert http.post(f"{urls['review']}/reviews", headers=no_purchase, json=body).status_code == 403
    spoofed = dict(headers, **{"X-User-ID": str(other)})
    created = http.post(f"{urls['review']}/reviews", headers=spoofed, json=body)
    assert created.status_code == 201, created.text
    review = created.json()
    assert review["customer_id"] == str(customer) and review["verified_purchase"] is True
    assert "verified_order_id" not in review
    assert http.post(f"{urls['review']}/reviews", headers=headers, json=body).status_code == 409
    assert http.get(f"{urls['review']}/reviews", params={"product_id": product_id}).json() == [review]
    review_path = f"{urls['review']}/reviews/{review['id']}"
    assert http.patch(review_path, headers=other_headers, json={"rating": 1}).status_code == 404
    assert http.delete(review_path, headers=other_headers).status_code == 404
    assert http.patch(review_path, headers=admin, json={"rating": 1}).status_code == 404
    updated = http.patch(review_path, headers=headers, json={"rating": 4, "comment": "Updated"})
    assert updated.status_code == 200 and updated.json()["rating"] == 4
    summary = http.get(f"{urls['review']}/reviews/summary", params={"product_id": product_id}).json()
    assert summary["total_reviews"] == 1 and Decimal(summary["average_rating"]) == Decimal("4.00")
    with sqlite3.connect(paths["review"]) as db:
        stored = db.execute("SELECT customer_id, product_id, rating, comment, verified_order_id FROM reviews WHERE id = ?",
                            (UUID(review["id"]).hex,)).fetchone()
        assert stored == (customer.hex, product_id, 4, "Updated", UUID(order_id).hex)
    with sqlite3.connect(paths["order"]) as db:
        assert db.execute("SELECT status, payment_status FROM orders WHERE id = ?", (UUID(order_id).hex,)).fetchone() == ("PAID", "SUCCEEDED")
    assert http.delete(review_path, headers=admin).status_code == 204
    assert http.get(review_path).status_code == 404
    assert http.get(f"{urls['review']}/reviews/summary", params={"product_id": product_id}).json() == {
        "product_id": product_id, "total_reviews": 0, "average_rating": None,
    }
    with sqlite3.connect(paths["review"]) as db:
        assert db.execute("SELECT COUNT(*) FROM reviews WHERE product_id = ?", (product_id,)).fetchone() == (0,)
    with sqlite3.connect(paths["product"]) as db:
        assert db.execute("SELECT stock FROM products WHERE id = ?", (product_id,)).fetchone() == (2,)


@pytest.mark.parametrize("outcome", [None, "failure"])
def test_real_unpaid_or_failed_order_cannot_create_review(outcome, live_services):
    http, urls, paths = live_services
    customer, headers = customer_headers(http, urls)
    product_response = http.post(f"{urls['product']}/products", headers=admin_headers(http, urls),
                                 json={"name": "No paid proof", "price": "2.50", "stock": 2})
    assert product_response.status_code == 201
    product_id = product_response.json()["id"]
    assert http.put(f"{urls['cart']}/cart/items/{product_id}", headers=headers, json={"quantity": 1}).status_code == 200
    checkout = http.post(f"{urls['order']}/orders/checkout", headers=headers, json={})
    assert checkout.status_code == 201
    order_id = checkout.json()["id"]
    if outcome:
        failed = http.post(f"{urls['order']}/orders/{order_id}/pay", headers=headers, json={"outcome": outcome})
        assert failed.status_code == 200 and failed.json()["status"] == "PAYMENT_FAILED"
    rejected = http.post(f"{urls['review']}/reviews", headers=headers, json={"product_id": product_id, "rating": 5})
    assert rejected.status_code == 403
    with sqlite3.connect(paths["review"]) as db:
        assert db.execute("SELECT COUNT(*) FROM reviews WHERE customer_id = ?", (customer.hex,)).fetchone() == (0,)
    with sqlite3.connect(paths["order"]) as db:
        expected = "PAYMENT_FAILED" if outcome else "PENDING_PAYMENT"
        assert db.execute("SELECT status FROM orders WHERE id = ?", (UUID(order_id).hex,)).fetchone() == (expected,)
