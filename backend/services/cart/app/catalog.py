import os
from commerce_security.observability import request_headers

import httpx
from fastapi import HTTPException, status
from pydantic import ValidationError

from app.schemas import CatalogProduct


class CatalogClient:
    def __init__(self) -> None:
        self.base_url = os.getenv("PRODUCT_SERVICE_URL", "http://localhost:8001").rstrip("/")
        self.timeout_seconds = float(os.getenv("CATALOG_TIMEOUT_SECONDS", "3"))

    def get_product(self, product_id: int) -> CatalogProduct:
        try:
            response = httpx.get(
                f"{self.base_url}/products/{product_id}",
                timeout=self.timeout_seconds,
                headers=request_headers(),
            )
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Product catalog is unavailable",
            ) from exc

        if response.status_code == status.HTTP_404_NOT_FOUND:
            raise HTTPException(status_code=404, detail="Product not found")
        if response.status_code >= 500:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Product catalog is unavailable",
            )
        if not response.is_success:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Product catalog returned an unexpected response",
            )

        try:
            product = CatalogProduct.model_validate(response.json())
        except (ValueError, ValidationError) as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Product catalog returned invalid product data",
            ) from exc
        if product.id != product_id:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Product catalog returned a mismatched product",
            )
        if not product.is_active:
            raise HTTPException(409, "Sản phẩm đã ngừng bán.")
        return product


def get_catalog_client() -> CatalogClient:
    return CatalogClient()
