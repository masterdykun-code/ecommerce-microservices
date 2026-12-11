from datetime import datetime
from decimal import Decimal
from typing import Any
from typing import Literal
from uuid import UUID
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def validate_image_url(value: Any) -> Any:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("image_url must be a URL or a local image path")
    value = value.strip()
    parsed = urlsplit(value)
    if (
        value.startswith(("/images/", "/products/media/"))
        and "\\" not in value
        and ".." not in parsed.path.split("/")
    ):
        return value
    if (
        parsed.scheme in ("http", "https")
        and parsed.netloc
        and not parsed.username
        and not parsed.password
    ):
        return value
    raise ValueError("image_url must use http/https or start with /images/")


class ProductCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sku: str | None = Field(
        default=None, min_length=3, max_length=40, pattern=r"^[A-Z0-9][A-Z0-9_-]*$"
    )
    is_active: bool = Field(default=True, strict=True)
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    category: str = Field(default="Khác", min_length=1, max_length=80)
    image_url: str | None = Field(default=None, max_length=2000)
    price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    stock: int = Field(default=0, ge=0, le=2147483647, strict=True)

    @field_validator("sku", mode="before")
    @classmethod
    def normalize_sku(cls, value):
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("name", "category", mode="before")
    @classmethod
    def trim_name(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("image_url", mode="before")
    @classmethod
    def image_url_is_safe(cls, value: Any) -> Any:
        return validate_image_url(value)


class ProductReplace(ProductCreate):
    expected_stock_version: int = Field(ge=0, strict=True)


class ProductUpdate(BaseModel):
    """Partial update schema; omitted values stay unchanged."""

    model_config = ConfigDict(extra="forbid")

    sku: str | None = Field(
        default=None, min_length=3, max_length=40, pattern=r"^[A-Z0-9][A-Z0-9_-]*$"
    )
    is_active: bool | None = Field(default=None, strict=True)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    category: str | None = Field(default=None, min_length=1, max_length=80)
    image_url: str | None = Field(default=None, max_length=2000)
    price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    stock: int | None = Field(default=None, ge=0, le=2147483647, strict=True)
    expected_stock_version: int | None = Field(default=None, ge=0, strict=True)

    @field_validator("sku", mode="before")
    @classmethod
    def normalize_sku(cls, value):
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("name", "category", mode="before")
    @classmethod
    def trim_name(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("image_url", mode="before")
    @classmethod
    def image_url_is_safe(cls, value: Any) -> Any:
        return validate_image_url(value)

    @model_validator(mode="after")
    def validate_patch(self) -> "ProductUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be supplied")
        for field_name in ("name", "price", "stock", "category", "sku", "is_active"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        if "stock" in self.model_fields_set and self.expected_stock_version is None:
            raise ValueError("expected_stock_version is required when changing stock")
        if (
            "expected_stock_version" in self.model_fields_set
            and "stock" not in self.model_fields_set
        ):
            raise ValueError("expected_stock_version requires stock")
        return self


class StockReservationItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0, strict=True)


class StockReservationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: UUID
    items: list[StockReservationItem] = Field(min_length=1)


class StockReturn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[StockReservationItem] = Field(min_length=1, max_length=1000)


class StockReservationItemRead(BaseModel):
    product_id: int
    quantity: int


class StockReservationRead(BaseModel):
    order_id: UUID
    status: Literal["RESERVED", "COMMITTED", "RELEASED", "RETURNED"]
    items: list[StockReservationItemRead]
    restocked_items: list[StockReservationItemRead] | None = None
    created_at: datetime
    updated_at: datetime


class ProductRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sku: str
    is_active: bool
    name: str
    description: str | None
    category: str
    image_url: str | None
    price: Decimal
    stock: int
    stock_version: int
    created_at: datetime
    updated_at: datetime
