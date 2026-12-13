import os
from commerce_security.observability import request_headers
from collections.abc import Generator
from uuid import UUID

import httpx
from fastapi import HTTPException
from pydantic import BaseModel

from app.schemas import CatalogProduct, PurchaseProof


def review_names(customer_ids: set[UUID]) -> dict[str, str]:
    """Fetch the current public names once per page. Reviews survive an Auth outage."""
    url = os.getenv("AUTH_SERVICE_URL", "").rstrip("/")
    token = os.getenv("INTERNAL_API_TOKEN", "")
    if not url or not token or not customer_ids:
        return {}
    try:
        response = httpx.post(
            f"{url}/internal/auth/review-names",
            json=[str(uid) for uid in customer_ids],
            headers={"X-Internal-Token": token, **request_headers()},
            timeout=2,
        )
        response.raise_for_status()
        names = response.json()
    except (httpx.HTTPError, ValueError):
        return {}
    if not isinstance(names, dict):
        return {}
    return {
        uid: name.strip()
        for uid, name in names.items()
        if isinstance(name, str) and name.strip() and len(name) <= 120
    }


class PurchaseClient:
    def __init__(self, transport: httpx.BaseTransport | None = None):
        self.product_url = os.getenv("PRODUCT_SERVICE_URL", "http://localhost:8001").rstrip("/")
        self.order_url = os.getenv("ORDER_SERVICE_URL", "http://localhost:8003").rstrip("/")
        self.internal_token = os.getenv("INTERNAL_API_TOKEN", "")
        timeout = float(os.getenv("SERVICE_TIMEOUT_SECONDS", "3"))
        if timeout <= 0:
            raise ValueError("SERVICE_TIMEOUT_SECONDS must be positive")
        self.http = httpx.Client(timeout=timeout, transport=transport, follow_redirects=False)

    def close(self) -> None:
        self.http.close()

    def _get(self, url: str, schema: type[BaseModel], *, product: bool = False, **kwargs):
        kwargs["headers"] = {**kwargs.get("headers", {}), **request_headers()}
        try:
            response = self.http.get(url, **kwargs)
        except httpx.RequestError as error:
            raise HTTPException(
                status_code=503, detail="Purchase verification service did not respond"
            ) from error
        if product and response.status_code == 404:
            raise HTTPException(status_code=404, detail="Product not found")
        if response.status_code >= 500:
            raise HTTPException(
                status_code=503, detail="Purchase verification service is unavailable"
            )
        if response.status_code != 200:
            raise HTTPException(
                status_code=502, detail="Purchase verification returned an unexpected HTTP status"
            )
        try:
            return schema.model_validate(response.json())
        except ValueError as error:
            raise HTTPException(
                status_code=502, detail="Purchase verification returned invalid data"
            ) from error

    def verify_product(self, product_id: int) -> None:
        product = self._get(
            f"{self.product_url}/products/{product_id}", CatalogProduct, product=True
        )
        if product.id != product_id:
            raise HTTPException(status_code=502, detail="Catalog returned a different product")

    def paid_order(self, customer_id: UUID, product_id: int) -> UUID:
        if not self.internal_token:
            raise HTTPException(
                status_code=503, detail="Internal API authentication is not configured"
            )
        proof = self._get(
            f"{self.order_url}/internal/orders/purchase-eligibility",
            PurchaseProof,
            headers={"X-Internal-Token": self.internal_token, **request_headers()},
            params={"customer_id": str(customer_id), "product_id": product_id},
        )
        if proof.customer_id != customer_id or proof.product_id != product_id:
            raise HTTPException(
                status_code=502,
                detail="Order returned purchase proof for a different customer or product",
            )
        if not proof.eligible:
            raise HTTPException(
                status_code=403,
                detail="Bạn chỉ có thể đánh giá sản phẩm sau khi đơn đã giao thành công.",
            )
        return proof.order_id


def get_purchase_client() -> Generator[PurchaseClient, None, None]:
    client = PurchaseClient()
    try:
        yield client
    finally:
        client.close()
