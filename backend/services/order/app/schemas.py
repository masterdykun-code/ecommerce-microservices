from datetime import datetime, date, timezone
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


OrderStatus = Literal[
    "CHECKOUT_PENDING",
    "PENDING_PAYMENT",
    "CHECKOUT_FAILED",
    "CANCEL_PENDING",
    "CANCELLED",
    "PAYMENT_PENDING",
    "PAYMENT_CONFIRMING",
    "PAYMENT_RELEASING",
    "PAID",
    "PAYMENT_FAILED",
]


class CouponCodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    coupon_code: str | None = Field(
        default=None, min_length=3, max_length=32, pattern=r"^[A-Z0-9][A-Z0-9_-]*$"
    )

    @field_validator("coupon_code", mode="before")
    @classmethod
    def normalize_code(cls, value):
        return value.strip().upper() if isinstance(value, str) else value


class ShippingAddress(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(pattern=r"^\+?[0-9]{9,15}$")
    address: str = Field(min_length=5, max_length=300)
    city: str = Field(min_length=2, max_length=100)


class CheckoutRequest(CouponCodeRequest):
    """Server prices and identity; delivery details are snapshotted with the order."""

    shipping: ShippingAddress | None = None

    @field_validator("shipping")
    @classmethod
    def canonical_recipient_phone(cls, value):
        if value is not None:
            from commerce_security.phone_numbers import normalize_phone

            phone = normalize_phone(value.phone)
            if phone is None:
                raise ValueError("Phone is required")
            return value.model_copy(update={"phone": phone})
        return value


class OrderItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    product_id: int
    product_name: str
    quantity: int
    unit_price: Decimal


class OrderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    customer_id: UUID
    shipping: ShippingAddress | None
    fulfillment_status: Literal["UNFULFILLED", "PACKING", "SHIPPED", "DELIVERED"]
    tracking_number: str | None
    courier: str | None
    cancellation_reason: str | None
    checkout_expires_at: datetime | None
    status: OrderStatus
    shipping_fee: Decimal
    payment_provider: Literal["mock", "vnpay_sandbox"]
    replaces_order_id: UUID | None
    return_supported: bool
    delivered_at: datetime | None
    total_amount: Decimal
    subtotal_amount: Decimal
    discount_amount: Decimal
    coupon_code: str | None
    paid_at: datetime | None
    currency: Literal["VND"]
    payment_id: UUID | None
    payment_status: Literal["SUCCEEDED", "FAILED"] | None
    cart_cleanup_status: Literal["PENDING", "APPLIED", "NOT_REQUIRED"]
    cart_cleanup_error: str | None
    cart_synced_at: datetime | None
    last_error: str | None
    items: list[OrderItemRead]
    created_at: datetime
    updated_at: datetime

    @field_validator("paid_at", "created_at", "updated_at", "checkout_expires_at", "cart_synced_at")
    @classmethod
    def utc_dates(cls, value):
        return (
            value.replace(tzinfo=timezone.utc)
            if value is not None and value.tzinfo is None
            else value
        )


class CartLine(BaseModel):
    product_id: int = Field(gt=0, le=2147483647, strict=True)
    quantity: int = Field(gt=0, le=2147483647, strict=True)


class CheckoutCartLine(CartLine):
    generation: UUID
    added_through: int = Field(ge=1, le=9223372036854775807, strict=True)

    @model_validator(mode="after")
    def valid_unit_boundary(self):
        if self.added_through < self.quantity:
            raise ValueError("Invalid cart unit boundary")
        return self


class CartSnapshot(BaseModel):
    customer_id: UUID
    items: list[CheckoutCartLine] = Field(max_length=1000)

    @model_validator(mode="after")
    def unique_products(self) -> "CartSnapshot":
        if len({item.product_id for item in self.items}) != len(self.items):
            raise ValueError("Duplicate cart products")
        return self


class ProductSnapshot(BaseModel):
    is_active: bool = True
    id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=1, max_length=200)
    price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    stock: int = Field(ge=0, strict=True)


class ReservationSnapshot(BaseModel):
    order_id: UUID
    status: Literal["RESERVED", "COMMITTED", "RELEASED", "RETURNED"]
    items: list[CartLine] = Field(min_length=1, max_length=1000)


class PayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Literal["success", "failure"]


class PaymentSnapshot(BaseModel):
    id: UUID
    order_id: UUID
    customer_id: UUID
    amount: Decimal = Field(gt=0, max_digits=26, decimal_places=2)
    currency: Literal["VND"]
    status: Literal["SUCCEEDED", "FAILED"]


class PurchaseEligibilityRead(BaseModel):
    customer_id: UUID
    product_id: int
    eligible: bool
    order_id: UUID | None


class CouponCreate(CouponCodeRequest):
    coupon_code: str = Field(min_length=3, max_length=32, pattern=r"^[A-Z0-9][A-Z0-9_-]*$")
    kind: Literal["PERCENT", "FIXED"]
    value: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    min_subtotal: Decimal = Field(default=Decimal("0"), ge=0, max_digits=26, decimal_places=2)
    max_discount: Decimal | None = Field(default=None, gt=0, max_digits=26, decimal_places=2)
    usage_limit: int | None = Field(default=None, gt=0, le=2147483647, strict=True)
    per_customer_limit: int = Field(default=1, gt=0, le=2147483647, strict=True)
    starts_at: datetime
    ends_at: datetime
    is_active: bool = Field(default=True, strict=True)

    @field_validator("starts_at", "ends_at")
    @classmethod
    def aware_datetime(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Coupon times require a timezone")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def valid_terms(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("End must be after start")
        if self.kind == "PERCENT" and self.value >= 100:
            raise ValueError("Percentage must be below 100; zero-value orders are not supported")
        if self.kind == "FIXED" and self.max_discount is not None:
            raise ValueError("Maximum discount applies only to percentages")
        return self


class CouponStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool = Field(strict=True)


class CouponRead(CouponCreate):
    id: UUID
    created_at: datetime
    updated_at: datetime
    consumed_uses: int
    reserved_uses: int
    remaining_uses: int | None
    state: Literal["ACTIVE", "SCHEDULED", "EXPIRED", "DISABLED", "EXHAUSTED"]


class CouponPreview(BaseModel):
    shipping_fee: Decimal = Decimal("0")
    coupon_code: str
    subtotal_amount: Decimal
    discount_amount: Decimal
    total_amount: Decimal
    currency: Literal["VND"] = "VND"


class CouponPage(BaseModel):
    items: list[CouponRead]
    total: int
    offset: int
    limit: int


class RevenuePoint(BaseModel):
    shipping_amount: Decimal = Decimal("0")
    refund_amount: Decimal = Decimal("0")
    net_amount: Decimal = Decimal("0")
    period_start: date
    subtotal_amount: Decimal
    discount_amount: Decimal
    revenue_amount: Decimal
    paid_orders: int
    estimated_paid_orders: int


class RevenueReport(BaseModel):
    source: Literal["all", "mock", "vnpay_sandbox"] = "all"
    period: Literal["day", "week", "month", "year"]
    start_date: date
    end_date: date
    timezone: str = "Asia/Ho_Chi_Minh"
    currency: Literal["VND"] = "VND"
    summary: RevenuePoint
    average_order_value: Decimal
    points: list[RevenuePoint]
    order_counts: dict[str, int]
    recent_orders: list[OrderRead]


class FulfillmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    status: Literal["PACKING", "SHIPPED", "DELIVERED"]
    expected_status: Literal["UNFULFILLED", "PACKING", "SHIPPED", "DELIVERED"]
    tracking_number: str | None = Field(default=None, min_length=1, max_length=100)
    courier: str | None = Field(default=None, min_length=1, max_length=100)
    note: str | None = Field(default=None, max_length=300)


class OrderEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    actor_id: UUID | None
    action: str
    previous_state: str | None
    new_state: str
    note: str | None
    created_at: datetime


class CartCompletionSnapshot(BaseModel):
    order_id: UUID
    customer_id: UUID
    status: Literal["APPLIED"]
    removed_items: list[CartLine] = Field(max_length=1000)


class PhoneEligibilitySnapshot(BaseModel):
    customer_id: UUID
    phone: str
    matches_account: bool = Field(strict=True)


class PaymentSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GatewaySession(BaseModel):
    id: UUID
    order_id: UUID
    customer_id: UUID
    amount: Decimal = Field(gt=0, max_digits=26, decimal_places=2)
    currency: Literal["VND"]
    status: Literal["PENDING", "SUCCEEDED", "FAILED"]
    payment_url: str | None
    expires_at: datetime
    provider: Literal["vnpay_sandbox"]

    paid_at: datetime | None = None
    paid_at_estimated: bool = True


class NotificationContact(BaseModel):
    customer_id: UUID
    email: str = Field(min_length=3, max_length=320)
    eligible: bool = Field(strict=True)

    @field_validator("email")
    @classmethod
    def valid_mailbox(cls, value):
        from email.utils import parseaddr

        if "\r" in value or "\n" in value or "@" not in value or parseaddr(value)[1] != value:
            raise ValueError("Invalid notification address")
        return value


class RefundSnapshot(BaseModel):
    id: UUID
    order_id: UUID
    payment_id: UUID
    customer_id: UUID
    amount: Decimal = Field(gt=0, max_digits=26, decimal_places=2)
    currency: Literal["VND"]
    status: Literal["PENDING", "SUCCEEDED", "FAILED"]
    provider: Literal["mock", "vnpay_sandbox"]
    last_error: str | None = None
