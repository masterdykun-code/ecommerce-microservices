from app.phone_numbers import normalize_phone
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StrictBool,
    field_validator,
    model_validator,
)


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr = Field(max_length=320)
    password: SecretStr = Field(min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return value.strip().lower() if isinstance(value, str) else value


class RegisterRequest(Credentials):
    password: SecretStr = Field(min_length=12, max_length=128)


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    role: Literal["customer", "admin"]
    is_active: bool
    is_email_verified: bool
    full_name: str | None = None
    phone: str | None = None
    date_of_birth: date | None = None
    address: str | None = None
    city: str | None = None
    created_at: datetime


class TokenRead(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class AdminCustomerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str | None
    phone: str | None
    is_active: bool
    is_email_verified: bool
    created_at: datetime


class AdminCustomerPage(BaseModel):
    items: list[AdminCustomerRead]
    has_more: bool


class CustomerStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    is_active: StrictBool
    reason: str = Field(min_length=5, max_length=300)


class EmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr = Field(max_length=320)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return value.strip().lower() if isinstance(value, str) else value


class CodeRequest(EmailRequest):
    code: str = Field(pattern=r"^\d{6}$")


class ResetPasswordRequest(EmailRequest):
    password: SecretStr = Field(min_length=12, max_length=128)
    # Existing valid email+code clients remain compatible; the UI uses a verified grant.
    code: str | None = Field(default=None, pattern=r"^[0-9]{6}$")
    reset_token: SecretStr | None = Field(default=None, min_length=32, max_length=128)

    @model_validator(mode="after")
    def one_proof(self):
        if (self.code is None) == (self.reset_token is None):
            raise ValueError("Supply exactly one reset proof")
        return self


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, pattern=r"^\+?[0-9]{9,15}$", max_length=16)
    date_of_birth: date | None = None
    address: str | None = Field(default=None, min_length=5, max_length=300)
    city: str | None = Field(default=None, min_length=2, max_length=100)

    @field_validator("full_name", "phone", "address", "city", mode="before")
    @classmethod
    def clean_text(cls, value, info):
        if isinstance(value, str):
            value = value.strip()
            if info.field_name == "phone":
                value = normalize_phone(value)
            return value or None
        return value

    @field_validator("date_of_birth")
    @classmethod
    def valid_birthday(cls, value):
        today = datetime.now(timezone(timedelta(hours=7))).date()
        if value is not None and not date(1900, 1, 1) <= value <= today:
            raise ValueError("Invalid date of birth")
        return value

    @model_validator(mode="after")
    def nonempty(self):
        if not self.model_fields_set:
            raise ValueError("Supply at least one profile field")
        return self


class GoogleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    credential: SecretStr = Field(min_length=1, max_length=10000)


class IntrospectionRequest(BaseModel):
    token: SecretStr = Field(min_length=1, max_length=10000)


class PhoneChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phone: str = Field(min_length=9, max_length=30)

    @field_validator("phone", mode="before")
    @classmethod
    def canonical_phone(cls, value):
        value = normalize_phone(value)
        if value is None:
            raise ValueError("Phone is required")
        return value


class PhoneChangeConfirm(PhoneChangeRequest):
    challenge_id: UUID
    code: str = Field(pattern=r"^[0-9]{6}$")
