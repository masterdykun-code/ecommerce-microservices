import json
import sys
from pathlib import Path
from uuid import UUID, uuid4, uuid5, NAMESPACE_DNS

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from testsupport.security import authorization, security_environment  # noqa: F401

from app.clients import CommerceClient, get_commerce_client
from app.database import Base, get_session
from app.main import app
from app import models  # noqa: F401


CUSTOMER = UUID("11111111-1111-4111-8111-111111111111")
OTHER_CUSTOMER = UUID("22222222-2222-4222-8222-222222222222")


class CommerceBackend:
    """Stateful HTTP fake: inventory side effects are independent of the Order DB."""
    def __init__(self):
        self.cart_items = [{"product_id": 1, "quantity": 2}, {"product_id": 2, "quantity": 1}]
        self.products = {
            1: {"id": 1, "name": "Keyboard", "price": "19.95", "stock": 5},
            2: {"id": 2, "name": "Mouse", "price": "10.10", "stock": 3},
        }
        self.reservations = {}
        self.payments = {}
        self.calls = []
        self.reserve_mode = None
        self.release_mode = None
        self.cart_timeout = False
        self.product_timeout = False
        self.before_product = None
        self.payment_mode = None
        self.commit_mode = None
        self.phone_mode = None
        self.cart_cleanup_mode = None
        self.cart_completions = {}

    def __call__(self, request):
        path = request.url.path
        self.calls.append((request.method, path))
        if path == "/internal/auth/phone-eligibility":
            if self.phone_mode == "unavailable":return httpx.Response(503)
            if self.phone_mode == "timeout":raise httpx.ReadTimeout('phone timeout',request=request)
            result = {'customer_id':request.url.params['customer_id'], 'phone':request.url.params['phone'], 'matches_account':self.phone_mode!='mismatch'}
            if self.phone_mode == 'wrong-customer': result['customer_id'] = str(uuid4())
            if self.phone_mode == 'wrong-phone': result['phone'] = '+84999999999'
            if self.phone_mode == 'invalid': result['matches_account'] = 'true'
            return httpx.Response(200,json=result)
        if path == "/internal/payments":
            body = json.loads(request.content)
            if self.payment_mode == "timeout":
                raise httpx.ReadTimeout("payment timeout", request=request)
            if self.payment_mode == "unavailable":
                return httpx.Response(503)
            if self.payment_mode == "conflict":
                return httpx.Response(409)
            record = self.payments.get(body["order_id"])
            if record is None:
                record = {key: body[key] for key in ("order_id", "customer_id", "amount", "currency")}
                record.update(id=str(uuid4()), status="SUCCEEDED" if body["outcome"] == "success" else "FAILED")
                self.payments[body["order_id"]] = record
            if self.payment_mode == "lost_response":
                self.payment_mode = None
                raise httpx.ReadTimeout("payment result lost", request=request)
            result = dict(record)
            if self.payment_mode == "wrong_amount":
                result["amount"] = "0.01"
            if self.payment_mode == "wrong_order":
                result["order_id"] = str(OTHER_CUSTOMER)
            if self.payment_mode == "wrong_customer":
                result["customer_id"] = str(OTHER_CUSTOMER)
            if self.payment_mode == "wrong_status":
                result["status"] = "FAILED" if record["status"] == "SUCCEEDED" else "SUCCEEDED"
            if self.payment_mode == "invalid_data":
                result = {"status": "ok"}
            return httpx.Response(201, json=result)
        if path.endswith('/complete-checkout'):
            body=json.loads(request.content)
            if self.cart_cleanup_mode=='timeout':raise httpx.ReadTimeout('cart cleanup timeout',request=request)
            if self.cart_cleanup_mode=='unavailable':return httpx.Response(503)
            order_id=body['order_id']
            record=self.cart_completions.get(order_id)
            if record is None:
                record={'order_id':order_id,'customer_id':path.split('/')[-2],'status':'APPLIED','removed_items':[]}
                for line in body['items']:
                    for item in list(self.cart_items):
                        if item['product_id']==line['product_id']:
                            removed=min(item['quantity'],line['quantity'])
                            item['quantity']-=removed
                            record['removed_items'].append({'product_id':line['product_id'],'quantity':removed})
                            if item['quantity']==0:self.cart_items.remove(item)
                self.cart_completions[order_id]=record
            if self.cart_cleanup_mode=='lost_response':
                self.cart_cleanup_mode=None
                raise httpx.ReadTimeout('cleanup result lost',request=request)
            if self.cart_cleanup_mode=='invalid':return httpx.Response(200,json={'status':'ok'})
            return httpx.Response(200,json=record)
        if path.startswith("/internal/carts/"):
            if self.cart_timeout:
                raise httpx.ReadTimeout("cart timeout", request=request)
            return httpx.Response(200, json={
                "customer_id": path.rsplit("/", 1)[-1], "items": [{**item,"generation":str(uuid5(NAMESPACE_DNS,str(item["product_id"]))),"added_through":item["quantity"]} for item in self.cart_items],
            })
        if path.startswith("/products/"):
            if self.before_product is not None:
                callback, self.before_product = self.before_product, None
                callback()
            if self.product_timeout:
                raise httpx.ConnectError("catalog offline", request=request)
            product = self.products.get(int(path.rsplit("/", 1)[-1]))
            return httpx.Response(200, json=product) if product else httpx.Response(404)
        if path.endswith("/commit"):
            record = self.reservations.get(path.split("/")[-2])
            if record is None:
                return httpx.Response(404)
            if self.commit_mode == "timeout":
                raise httpx.ReadTimeout("commit timeout", request=request)
            if self.commit_mode == "wrong_status":
                return httpx.Response(200, json=record)
            record["status"] = "COMMITTED"
            if self.commit_mode == "lost_response":
                self.commit_mode = None
                raise httpx.ReadTimeout("commit result lost", request=request)
            return httpx.Response(200, json=record)
        if path.endswith("/release"):
            order_id = path.split("/")[-2]
            record = self.reservations.get(order_id)
            if record is None:
                return httpx.Response(404)
            if self.release_mode == "timeout":
                raise httpx.ReadTimeout("release timeout", request=request)
            if self.release_mode == "wrong_status":
                return httpx.Response(200, json=record)
            if record["status"] == "RESERVED":
                for item in record["items"]:
                    self.products[item["product_id"]]["stock"] += item["quantity"]
                record["status"] = "RELEASED"
            if self.release_mode == "lost_response":
                self.release_mode = None
                raise httpx.ReadTimeout("release response lost", request=request)
            return httpx.Response(200, json=record)
        if path == "/internal/stock/reservations":
            body = json.loads(request.content)
            if self.reserve_mode == "timeout":
                raise httpx.ReadTimeout("reserve timeout", request=request)
            if self.reserve_mode == "unavailable":
                return httpx.Response(503)
            if self.reserve_mode == "out_of_stock":
                return httpx.Response(409)
            if self.reserve_mode == "missing":
                return httpx.Response(404)
            if self.reserve_mode == "accepted_only":
                return httpx.Response(202, json={})
            record = self.reservations.get(body["order_id"])
            if record is None:
                if any(self.products[i["product_id"]]["stock"] < i["quantity"] for i in body["items"]):
                    return httpx.Response(409)
                record = dict(body, status="RESERVED")
                for item in body["items"]:
                    self.products[item["product_id"]]["stock"] -= item["quantity"]
                self.reservations[body["order_id"]] = record
            if self.reserve_mode == "lost_response":
                self.reserve_mode = None
                raise httpx.ReadTimeout("reserve response lost", request=request)
            if self.reserve_mode == "invalid_data":
                return httpx.Response(200, json={"status": "ok"})
            if self.reserve_mode == "wrong_order":
                return httpx.Response(200, json=dict(record, order_id=str(OTHER_CUSTOMER)))
            if self.reserve_mode == "wrong_items":
                return httpx.Response(200, json=dict(record, items=[{"product_id": 1, "quantity": 1}]))
            if self.reserve_mode in ("RELEASED", "COMMITTED"):
                return httpx.Response(200, json=dict(record, status=self.reserve_mode))
            return httpx.Response(201, json=record)
        raise AssertionError(f"Unexpected upstream request: {request.method} {path}")


@pytest.fixture
def backend():
    return CommerceBackend()


@pytest.fixture
def session_factory():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def client(session_factory, backend, monkeypatch):
    monkeypatch.setenv("INTERNAL_API_TOKEN", "test-internal-token")
    def session_override():
        with session_factory() as session:
            yield session

    commerce = CommerceClient(transport=httpx.MockTransport(backend))
    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[get_commerce_client] = lambda: commerce
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        commerce.close()


@pytest.fixture
def headers():
    return {**authorization(CUSTOMER), "Idempotency-Key": "checkout-001"}
