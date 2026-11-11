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
