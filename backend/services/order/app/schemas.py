from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


OrderStatus = Literal[
    "CHECKOUT_PENDING", "PENDING_PAYMENT", "CHECKOUT_FAILED", "CANCEL_PENDING", "CANCELLED",
    "PAYMENT_PENDING", "PAYMENT_CONFIRMING", "PAYMENT_RELEASING", "PAID", "PAYMENT_FAILED",
]


class CheckoutRequest(BaseModel):
    """The server obtains items, prices, and customer identity from trusted sources."""
    model_config = ConfigDict(extra="forbid")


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
    status: OrderStatus
    total_amount: Decimal
    currency: Literal["VND"]
    payment_id: UUID | None
    payment_status: Literal["SUCCEEDED", "FAILED"] | None
    last_error: str | None
    items: list[OrderItemRead]
    created_at: datetime
    updated_at: datetime


class CartLine(BaseModel):
    product_id: int = Field(gt=0, le=2147483647, strict=True)
    quantity: int = Field(gt=0, le=2147483647, strict=True)


class CartSnapshot(BaseModel):
    customer_id: UUID
    items: list[CartLine] = Field(max_length=1000)

    @model_validator(mode="after")
    def unique_products(self) -> "CartSnapshot":
        if len({item.product_id for item in self.items}) != len(self.items):
            raise ValueError("Duplicate cart products")
        return self


class ProductSnapshot(BaseModel):
    id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=1, max_length=200)
    price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    stock: int = Field(ge=0, strict=True)


class ReservationSnapshot(BaseModel):
    order_id: UUID
    status: Literal["RESERVED", "COMMITTED", "RELEASED"]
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
