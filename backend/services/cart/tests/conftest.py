import sys
from pathlib import Path
from uuid import UUID

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from testsupport.security import security_environment  # noqa: F401

from app.catalog import get_catalog_client
from app.database import Base, get_session
from app.main import app
from app.models import CartItem  # noqa: F401 - ensure tables are registered
from app.schemas import CatalogProduct


class StubCatalog:
    products = {
        1: CatalogProduct(id=1, stock=5),
        2: CatalogProduct(id=2, stock=0),
    }

    def get_product(self, product_id: int) -> CatalogProduct:
        product = self.products.get(product_id)
        if product is None:
            raise HTTPException(status_code=404, detail="Product not found")
        return product


@pytest.fixture
def test_session_factory():
    test_engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=test_engine)
    factory = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)
    yield factory
    Base.metadata.drop_all(bind=test_engine)
    test_engine.dispose()


@pytest.fixture
def db_session(test_session_factory):
    session = test_session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client(test_session_factory):
    def override_get_session():
        session = test_session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_catalog_client] = StubCatalog
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def customer_id() -> UUID:
    return UUID("11111111-1111-4111-8111-111111111111")


@pytest.fixture
def other_customer_id() -> UUID:
    return UUID("22222222-2222-4222-8222-222222222222")
