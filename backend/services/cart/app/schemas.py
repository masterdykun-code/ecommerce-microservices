from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CartItemSet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(gt=0, strict=True)


class CartItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    product_id: int
    quantity: int
    created_at: datetime
    updated_at: datetime


class CartRead(BaseModel):
    customer_id: UUID
    items: list[CartItemRead]


class CatalogProduct(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int = Field(gt=0)
    stock: int = Field(ge=0, strict=True)
