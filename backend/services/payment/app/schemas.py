from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class PaymentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: UUID
    customer_id: UUID
    amount: Decimal = Field(gt=0, max_digits=26, decimal_places=2)
    currency: Literal["VND"]
    outcome: Literal["success", "failure"]


class PaymentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_id: UUID
    customer_id: UUID
    amount: Decimal
    currency: Literal["VND"]
    status: Literal["SUCCEEDED", "FAILED"]
    created_at: datetime


class SessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: UUID
    customer_id: UUID
    amount: Decimal = Field(gt=0, max_digits=26, decimal_places=2)
    currency: Literal["VND"]
    expires_at: datetime
    client_ip: str = Field(max_length=45)


class SessionRead(BaseModel):
    id: UUID
    order_id: UUID
    customer_id: UUID
    amount: Decimal
    currency: Literal["VND"]
    status: Literal["PENDING", "SUCCEEDED", "FAILED"]
    payment_url: str | None
    expires_at: datetime
    provider: Literal["vnpay_sandbox"] = "vnpay_sandbox"

    paid_at: datetime | None = None
    paid_at_estimated: bool = True
