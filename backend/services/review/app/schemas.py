from datetime import datetime, timezone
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
    keep_image_ids: list[UUID] | None = Field(default=None, max_length=3)

    @model_validator(mode="after")
    def validate_patch(self) -> "ReviewUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be supplied")
        if "rating" in self.model_fields_set and self.rating is None:
            raise ValueError("rating cannot be null")
        if "keep_image_ids" in self.model_fields_set and self.keep_image_ids is None:
            raise ValueError("keep_image_ids cannot be null")
        return self


class ReviewRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    customer_id: UUID
    customer_name: str | None = None
    image_ids: list[UUID]
    product_id: int
    rating: int
    comment: str | None
    verified_purchase: bool
    reply_comment: str | None = None
    replied_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at", "replied_at")
    @classmethod
    def utc_dates(cls, value):
        return (
            value.replace(tzinfo=timezone.utc)
            if value is not None and value.tzinfo is None
            else value
        )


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


class ReviewReply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    comment: str = Field(min_length=1, max_length=2000)

    @field_validator("comment", mode="before")
    @classmethod
    def nonblank(cls, value):
        return value.strip() if isinstance(value, str) else value


class ReviewAdminPage(BaseModel):
    items: list[ReviewRead]
    total: int
    offset: int
    limit: int
