from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class CommentModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comment: str | None = Field(default=None, max_length=2000)

    @field_validator("comment", mode="before")
    @classmethod
    def trim_comment(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip() or None
        return value


class ReviewCreate(CommentModel):
    product_id: int = Field(gt=0, le=2147483647, strict=True)
    rating: int = Field(ge=1, le=5, strict=True)


class ReviewUpdate(CommentModel):
    rating: int | None = Field(default=None, ge=1, le=5, strict=True)

    @model_validator(mode="after")
    def validate_patch(self) -> "ReviewUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be supplied")
        if "rating" in self.model_fields_set and self.rating is None:
            raise ValueError("rating cannot be null")
        return self


class ReviewRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    customer_id: UUID
    product_id: int
    rating: int
    comment: str | None
    verified_purchase: bool
    created_at: datetime
    updated_at: datetime


class ReviewSummary(BaseModel):
    product_id: int
    total_reviews: int
    average_rating: Decimal | None


class CatalogProduct(BaseModel):
    id: int = Field(gt=0, strict=True)


class PurchaseProof(BaseModel):
    customer_id: UUID
    product_id: int = Field(gt=0, strict=True)
    eligible: bool = Field(strict=True)
    order_id: UUID | None

    @model_validator(mode="after")
    def validate_proof(self) -> "PurchaseProof":
        if self.eligible != (self.order_id is not None):
            raise ValueError("Purchase eligibility and order reference disagree")
        return self
