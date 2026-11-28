from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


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
    is_active: bool = True
    model_config = ConfigDict(extra="ignore")

    id: int = Field(gt=0)
    stock: int = Field(ge=0, strict=True)


class InternalCartItemRead(CartItemRead):
    generation: UUID
    added_through: int


class InternalCartRead(BaseModel):
    customer_id: UUID
    items: list[InternalCartItemRead]


class CartCompletionLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: int = Field(gt=0, le=2147483647, strict=True)
    quantity: int = Field(gt=0, le=2147483647, strict=True)
    generation: UUID | None = None
    added_through: int | None = Field(default=None, ge=1, le=9223372036854775807, strict=True)

    @model_validator(mode="after")
    def paired_proof(self):
        if (self.generation is None) != (self.added_through is None):
            raise ValueError("Cart generation and unit boundary must be supplied together")
        return self


class CartCompletionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: UUID
    items: list[CartCompletionLine] = Field(min_length=1, max_length=1000)
    legacy_before: datetime | None = None

    @model_validator(mode="after")
    def valid_snapshot(self):
        if len({item.product_id for item in self.items}) != len(self.items):
            raise ValueError("Duplicate product")
        if any(item.generation is None for item in self.items) and self.legacy_before is None:
            raise ValueError("Legacy orders require a creation-time cutoff")
        return self


class CartCompletionRead(BaseModel):
    order_id: UUID
    customer_id: UUID
    status: str
    removed_items: list[dict[str, int]]
