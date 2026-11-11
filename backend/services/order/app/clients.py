import os
from collections.abc import Generator
from uuid import UUID

import httpx
from pydantic import BaseModel, ValidationError

from app.schemas import CartSnapshot, PaymentSnapshot, ProductSnapshot, ReservationSnapshot


class DependencyError(Exception):
    def __init__(self, status_code: int, message: str, *, rejected: bool = False):
        super().__init__(message)
        self.status_code = status_code
        # Only explicit 404/409 from the reserve API establish a failed reservation.
        self.rejected = rejected


class CommerceClient:
    def __init__(self, transport: httpx.BaseTransport | None = None):
        self.cart_url = os.getenv("CART_SERVICE_URL", "http://localhost:8002").rstrip("/")
        self.product_url = os.getenv("PRODUCT_SERVICE_URL", "http://localhost:8001").rstrip("/")
        self.payment_url = os.getenv("PAYMENT_SERVICE_URL", "http://localhost:8004").rstrip("/")
        self.internal_token = os.getenv("INTERNAL_API_TOKEN", "")
        timeout = float(os.getenv("SERVICE_TIMEOUT_SECONDS", "3"))
        if timeout <= 0:
            raise ValueError("SERVICE_TIMEOUT_SECONDS must be positive")
        self.http = httpx.Client(timeout=timeout, transport=transport, follow_redirects=False)

    def close(self) -> None:
        self.http.close()

    def _request(self, method: str, url: str, *, reservation: bool = False, **kwargs):
        try:
            response = self.http.request(method, url, **kwargs)
        except httpx.RequestError as exc:
            raise DependencyError(503, "A required service did not respond; retry safely") from exc
        if response.status_code in (404, 409):
            message = "Product or reservation not found" if response.status_code == 404 else "Inventory conflict"
            raise DependencyError(409, message, rejected=reservation)
        if response.status_code >= 500:
            raise DependencyError(503, "A required service is unavailable; retry safely")
        # 202 does not confirm that a reservation has actually been persisted.
        if response.status_code not in (200, 201):
            raise DependencyError(502, "A required service returned an unexpected HTTP status")
        return response

    @staticmethod
    def _parse(response: httpx.Response, schema: type[BaseModel]):
        try:
            return schema.model_validate(response.json())
        except (ValueError, ValidationError) as exc:
            raise DependencyError(502, "A required service returned invalid data") from exc

    def get_cart(self, customer_id: UUID) -> CartSnapshot:
        response = self._request(
            "GET", f"{self.cart_url}/internal/carts/{customer_id}", headers=self._internal_headers()
        )
        cart = self._parse(response, CartSnapshot)
        if cart.customer_id != customer_id:
            raise DependencyError(502, "Cart returned a different customer")
        return cart

    def get_product(self, product_id: int) -> ProductSnapshot:
        response = self._request("GET", f"{self.product_url}/products/{product_id}")
        product = self._parse(response, ProductSnapshot)
        if product.id != product_id:
            raise DependencyError(502, "Catalog returned a different product")
        return product

    def _internal_headers(self) -> dict[str, str]:
        if not self.internal_token:
            raise DependencyError(503, "Internal API authentication is not configured")
        return {"X-Internal-Token": self.internal_token}

    def reserve(self, order_id: UUID, items: list[dict]) -> ReservationSnapshot:
        response = self._request(
            "POST", f"{self.product_url}/internal/stock/reservations",
            reservation=True, json={"order_id": str(order_id), "items": items},
            headers=self._internal_headers(),
        )
        result = self._parse(response, ReservationSnapshot)
        self._check_reservation(result, order_id, items, "RESERVED")
        return result

    def release(self, order_id: UUID, items: list[dict]) -> ReservationSnapshot:
        response = self._request(
            "POST", f"{self.product_url}/internal/stock/reservations/{order_id}/release", headers=self._internal_headers()
        )
        result = self._parse(response, ReservationSnapshot)
        self._check_reservation(result, order_id, items, "RELEASED")
        return result

    def commit_stock(self, order_id: UUID, items: list[dict]) -> ReservationSnapshot:
        response = self._request(
            "POST", f"{self.product_url}/internal/stock/reservations/{order_id}/commit", headers=self._internal_headers()
        )
        result = self._parse(response, ReservationSnapshot)
        self._check_reservation(result, order_id, items, "COMMITTED")
        return result

    def create_payment(self, order_id: UUID, customer_id: UUID, amount, currency: str, outcome: str) -> PaymentSnapshot:
        if not self.internal_token:
            raise DependencyError(503, "Payment authentication is not configured")
        response = self._request(
            "POST", f"{self.payment_url}/internal/payments",
            headers={"X-Internal-Token": self.internal_token, "Idempotency-Key": str(order_id)},
            json={"order_id": str(order_id), "customer_id": str(customer_id),
                  "amount": str(amount), "currency": currency, "outcome": outcome},
        )
        result = self._parse(response, PaymentSnapshot)
        expected_status = "SUCCEEDED" if outcome == "success" else "FAILED"
        if (
            result.order_id != order_id or result.customer_id != customer_id
            or result.amount != amount or result.currency != currency or result.status != expected_status
        ):
            raise DependencyError(502, "Payment data does not match the order and requested outcome")
        return result

    @staticmethod
    def _check_reservation(result, order_id, items, expected_status):
        expected = sorted((item["product_id"], item["quantity"]) for item in items)
        actual = sorted((item.product_id, item.quantity) for item in result.items)
        if result.order_id != order_id or actual != expected or result.status != expected_status:
            raise DependencyError(502, "Catalog reservation does not match the requested operation")


def get_commerce_client() -> Generator[CommerceClient, None, None]:
    client = CommerceClient()
    try:
        yield client
    finally:
        client.close()
