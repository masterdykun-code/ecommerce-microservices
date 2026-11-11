import sys
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from testsupport.security import authorization, security_environment  # noqa: F401
from app.clients import PurchaseClient, get_purchase_client
from app.database import Base, get_session
from app.main import app
from app import models  # noqa: F401


CUSTOMER = UUID("11111111-1111-4111-8111-111111111111")
OTHER = UUID("22222222-2222-4222-8222-222222222222")


class PurchaseBackend:
    def __init__(self):
        self.mode = None
        self.calls = []
        self.order_id = uuid4()

    def __call__(self, request):
        self.calls.append(request)
        if request.url.path.startswith("/products/"):
            if self.mode == "catalog_timeout":
                raise httpx.ReadTimeout("offline", request=request)
            if self.mode == "missing_product":
                return httpx.Response(404)
            if self.mode == "catalog_500":
                return httpx.Response(500)
            product_id = int(request.url.path.rsplit("/", 1)[-1])
            return httpx.Response(200, json={"id": product_id + 1 if self.mode == "wrong_product" else product_id})
        assert request.url.path == "/internal/orders/purchase-eligibility"
        assert request.headers["X-Internal-Token"] == "test-internal-token"
        if self.mode == "order_timeout":
            raise httpx.ConnectError("offline", request=request)
        if self.mode == "order_500":
            return httpx.Response(503)
        if self.mode == "unexpected_status":
            return httpx.Response(202, json={})
        if self.mode == "invalid_data":
            return httpx.Response(200, json={"status": "ok"})
        customer = request.url.params["customer_id"]
        product = int(request.url.params["product_id"])
        proof = {"customer_id": customer, "product_id": product,
                 "eligible": True, "order_id": str(self.order_id)}
        if self.mode == "not_paid":
            proof.update(eligible=False, order_id=None)
        if self.mode == "wrong_customer":
            proof["customer_id"] = str(uuid4())
        if self.mode == "wrong_proof_product":
            proof["product_id"] = product + 1
        if self.mode == "no_order_reference":
            proof["order_id"] = None
        if self.mode == "ambiguous_proof":
            proof["eligible"] = False
        if self.mode == "non_boolean":
            proof["eligible"] = "true"
        return httpx.Response(200, json=proof)


@pytest.fixture
def backend():
    return PurchaseBackend()


@pytest.fixture
def session_factory():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def client(session_factory, backend):
    def session_override():
        with session_factory() as session:
            yield session

    purchase = PurchaseClient(transport=httpx.MockTransport(backend))
    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[get_purchase_client] = lambda: purchase
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        purchase.close()


@pytest.fixture
def headers():
    return authorization(CUSTOMER)
