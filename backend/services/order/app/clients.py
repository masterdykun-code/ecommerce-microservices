import os
from commerce_security.observability import request_headers
from collections.abc import Generator
from uuid import UUID

import httpx
from pydantic import BaseModel, ValidationError

from app.schemas import (
    CartSnapshot,
    CartCompletionSnapshot,
    PhoneEligibilitySnapshot,
    PaymentSnapshot,
    ProductSnapshot,
    ReservationSnapshot,
)


class DependencyError(Exception):
    def __init__(self, status_code: int, message: str, *, rejected: bool = False):
        super().__init__(message)
        self.status_code = status_code
        # Only explicit 404/409 from the reserve API establish a failed reservation.
        self.rejected = rejected


class CommerceClient:
    def __init__(self, transport: httpx.BaseTransport | None = None):
        self.auth_url = os.getenv("AUTH_SERVICE_URL", "http://localhost:8005").rstrip("/")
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

    def _request(
        self,
        method: str,
        url: str,
        *,
        reservation: bool = False,
        allow_missing: bool = False,
        preserve_throttle: bool = False,
        **kwargs,
    ):
        kwargs["headers"] = {**kwargs.get("headers", {}), **request_headers()}
        try:
            response = self.http.request(method, url, **kwargs)
        except httpx.RequestError as exc:
            raise DependencyError(503, "A required service did not respond; retry safely") from exc
        if preserve_throttle and response.status_code == 429:
            from fastapi import HTTPException

            raw = response.headers.get("Retry-After", "60")
            retry = str(min(3600, max(1, int(raw)))) if raw.isdigit() else "60"
            raise HTTPException(
                429, "Vui lòng chờ trước khi đối soát lại.", headers={"Retry-After": retry}
            )
        if allow_missing and response.status_code == 404:
            return None
        if response.status_code in (404, 409):
            message = (
                "Product or reservation not found"
                if response.status_code == 404
                else "Inventory conflict"
            )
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

    def notification_contact(self, customer_id):
        from app.schemas import NotificationContact

        response = self._request(
            "GET",
            f"{self.auth_url}/internal/auth/notification-contact",
            params={"customer_id": str(customer_id)},
            headers=self._internal_headers(),
        )
        contact = self._parse(response, NotificationContact)
        if contact.customer_id != customer_id:
            raise DependencyError(502, "Notification contact does not match the customer")
        return contact

    def check_account_phone(self, customer_id, phone):
        from commerce_security.phone_numbers import normalize_phone
        from fastapi import HTTPException

        canonical = normalize_phone(phone)
        response = self._request(
            "GET",
            f"{self.auth_url}/internal/auth/phone-eligibility",
            params={"customer_id": str(customer_id), "phone": canonical},
            headers=self._internal_headers(),
        )
        result = self._parse(response, PhoneEligibilitySnapshot)
        if result.customer_id != customer_id or result.phone != canonical:
            raise DependencyError(502, "Account phone data does not match the recipient")
        if not result.matches_account:
            raise HTTPException(
                409,
                "Số điện thoại nhận hàng phải trùng số đã lưu trong tài khoản. Nếu đổi số, hãy xác nhận qua email.",
            )

    def complete_cart(self, order):
        items = [
            {
                "product_id": item.product_id,
                "quantity": item.quantity,
                "generation": str(item.cart_generation) if item.cart_generation else None,
                "added_through": item.cart_added_through,
            }
            for item in order.items
        ]
        from datetime import timezone

        created = order.created_at
        created = created.replace(tzinfo=timezone.utc) if created.tzinfo is None else created
        payload = {
            "order_id": str(order.id),
            "items": items,
            "legacy_before": created.isoformat()
            if any(item["generation"] is None for item in items)
            else None,
        }
        response = self._request(
            "POST",
            f"{self.cart_url}/internal/carts/{order.customer_id}/complete-checkout",
            json=payload,
            headers=self._internal_headers(),
        )
        result = self._parse(response, CartCompletionSnapshot)
        expected = {item.product_id: item.quantity for item in order.items}
        seen = set()
        if result.order_id != order.id or result.customer_id != order.customer_id:
            raise DependencyError(502, "Cart cleanup receipt does not match the order")
        for item in result.removed_items:
            if (
                item.product_id in seen
                or item.product_id not in expected
                or item.quantity > expected[item.product_id]
            ):
                raise DependencyError(502, "Cart cleanup returned invalid removed quantities")
            seen.add(item.product_id)
        return result

    def get_product(self, product_id: int) -> ProductSnapshot:
        response = self._request("GET", f"{self.product_url}/products/{product_id}")
        product = self._parse(response, ProductSnapshot)
        if not product.is_active:
            raise DependencyError(409, "Sản phẩm đã ngừng bán.")
        if product.id != product_id:
            raise DependencyError(502, "Catalog returned a different product")
        return product

    def _internal_headers(self) -> dict[str, str]:
        if not self.internal_token:
            raise DependencyError(503, "Internal API authentication is not configured")
        return {"X-Internal-Token": self.internal_token}

    def reserve(self, order_id: UUID, items: list[dict]) -> ReservationSnapshot:
        response = self._request(
            "POST",
            f"{self.product_url}/internal/stock/reservations",
            reservation=True,
            json={"order_id": str(order_id), "items": items},
            headers=self._internal_headers(),
        )
        result = self._parse(response, ReservationSnapshot)
        self._check_reservation(result, order_id, items, "RESERVED")
        return result

    def release(self, order_id: UUID, items: list[dict]) -> ReservationSnapshot:
        response = self._request(
            "POST",
            f"{self.product_url}/internal/stock/reservations/{order_id}/release",
            headers=self._internal_headers(),
        )
        result = self._parse(response, ReservationSnapshot)
        self._check_reservation(result, order_id, items, "RELEASED")
        return result

    def commit_stock(self, order_id: UUID, items: list[dict]) -> ReservationSnapshot:
        response = self._request(
            "POST",
            f"{self.product_url}/internal/stock/reservations/{order_id}/commit",
            headers=self._internal_headers(),
        )
        result = self._parse(response, ReservationSnapshot)
        self._check_reservation(result, order_id, items, "COMMITTED")
        return result

    def create_payment(
        self, order_id: UUID, customer_id: UUID, amount, currency: str, outcome: str
    ) -> PaymentSnapshot:
        if not self.internal_token:
            raise DependencyError(503, "Payment authentication is not configured")
        response = self._request(
            "POST",
            f"{self.payment_url}/internal/payments",
            headers={"X-Internal-Token": self.internal_token, "Idempotency-Key": str(order_id)},
            json={
                "order_id": str(order_id),
                "customer_id": str(customer_id),
                "amount": str(amount),
                "currency": currency,
                "outcome": outcome,
            },
        )
        result = self._parse(response, PaymentSnapshot)
        expected_status = "SUCCEEDED" if outcome == "success" else "FAILED"
        if (
            result.order_id != order_id
            or result.customer_id != customer_id
            or result.amount != amount
            or result.currency != currency
            or result.status != expected_status
        ):
            raise DependencyError(
                502, "Payment data does not match the order and requested outcome"
            )
        return result

    def vnpay_session(self, order, *, client_ip="127.0.0.1", create=False):
        from app.schemas import GatewaySession
        from urllib.parse import urlsplit

        if create:
            from datetime import timezone

            expires = order.checkout_expires_at
            if expires is None:
                raise DependencyError(502, "Payment order has no hold expiration")
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            response = self._request(
                "POST",
                f"{self.payment_url}/internal/payments/vnpay/sessions",
                headers=self._internal_headers(),
                json={
                    "order_id": str(order.id),
                    "customer_id": str(order.customer_id),
                    "amount": str(order.total_amount),
                    "currency": order.currency,
                    "expires_at": expires.isoformat(),
                    "client_ip": client_ip,
                },
            )
        else:
            response = self._request(
                "GET",
                f"{self.payment_url}/internal/payments/vnpay/orders/{order.id}",
                headers=self._internal_headers(),
                params={"customer_id": str(order.customer_id)},
                allow_missing=True,
                timeout=15,
            )
            if response is None:
                return self.vnpay_session(order, client_ip=client_ip, create=True)
        result = self._parse(response, GatewaySession)
        if (
            result.order_id != order.id
            or result.customer_id != order.customer_id
            or result.amount != order.total_amount
            or result.currency != order.currency
        ):
            raise DependencyError(502, "Payment session does not match the order")
        if result.payment_url:
            url = urlsplit(result.payment_url)
            if (
                url.scheme != "https"
                or url.netloc != "sandbox.vnpayment.vn"
                or url.path != "/paymentv2/vpcpay.html"
            ):
                raise DependencyError(502, "Unexpected payment redirect")
        return result

    def return_stock(self, order):
        response = self._request(
            "POST",
            f"{self.product_url}/internal/stock/reservations/{order.id}/return",
            headers=self._internal_headers(),
        )
        result = self._parse(response, ReservationSnapshot)
        self._check_reservation(
            result,
            order.id,
            [{"product_id": i.product_id, "quantity": i.quantity} for i in order.items],
            "RETURNED",
        )
        return result

    def create_refund(self, order, claim):
        from app.schemas import RefundSnapshot

        response = self._request(
            "POST",
            f"{self.payment_url}/internal/payments/refunds",
            headers=self._internal_headers(),
            timeout=15,
            json={
                "id": str(claim.id),
                "order_id": str(order.id),
                "payment_id": str(order.payment_id),
                "customer_id": str(order.customer_id),
                "actor_id": str(claim.reviewed_by),
                "amount": str(claim.amount),
                "currency": order.currency,
                "reason": claim.reason,
            },
        )
        result = self._parse(response, RefundSnapshot)
        self._check_refund(result, order, claim)
        return result

    def read_refund(self, order, claim):
        from app.schemas import RefundSnapshot

        response = self._request(
            "GET",
            f"{self.payment_url}/internal/payments/refunds/{claim.id}",
            headers=self._internal_headers(),
            params={"customer_id": str(order.customer_id)},
            timeout=15,
        )
        result = self._parse(response, RefundSnapshot)
        self._check_refund(result, order, claim)
        return result

    @staticmethod
    def _check_refund(result, order, claim):
        if (
            result.id != claim.id
            or result.order_id != order.id
            or result.payment_id != order.payment_id
            or result.customer_id != order.customer_id
            or result.amount != claim.amount
            or result.currency != order.currency
            or result.provider != order.payment_provider
        ):
            raise DependencyError(502, "Kết quả hoàn tiền không khớp giao dịch.")

    def require_vnpay_configuration(self):
        response = self._request("GET", f"{self.payment_url}/payments/config")
        try:
            config = response.json()
        except ValueError as error:
            raise DependencyError(502, "Invalid payment configuration response") from error
        if (
            not isinstance(config, dict)
            or config.get("provider") != "vnpay_sandbox"
            or config.get("configured") is not True
        ):
            from fastapi import HTTPException

            raise HTTPException(
                503, "VNPAY Sandbox chưa được cấu hình. Vui lòng liên hệ quản trị cửa hàng."
            )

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
