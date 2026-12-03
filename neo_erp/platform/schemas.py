"""Request and response shapes for the platform API."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _upper(v: str | None) -> str | None:
    return v.upper() if isinstance(v, str) else v


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    roles: list[str]
    is_active: bool
    last_login_at: datetime | None


class Me(UserRead):
    permissions: list[str]


class LoginOut(BaseModel):
    token: str
    expires_at: datetime
    user: Me


class UserCreate(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+$")
    name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=8, max_length=200)
    roles: list[str] = Field(default_factory=list)

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    password: str | None = Field(default=None, min_length=8, max_length=200)
    roles: list[str] | None = None
    is_active: bool | None = None


class RoleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    name: str
    description: str | None
    permissions: list[str]


class CompanyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    currency: str
    country: str | None


class PartnerBase(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    is_customer: bool = False
    is_supplier: bool = False
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = None
    country: str | None = Field(default=None, min_length=2, max_length=2)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    tax_id: str | None = Field(default=None, max_length=50)
    payment_terms_days: int = Field(default=30, ge=0, le=365)
    credit_limit: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)

    _norm = field_validator("country", "currency")(_upper)


class PartnerCreate(PartnerBase):
    code: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")

    _norm_code = field_validator("code")(_upper)

    @model_validator(mode="after")
    def _has_a_role(self):
        if not (self.is_customer or self.is_supplier):
            raise ValueError("a partner must be a customer, a supplier, or both")
        return self


class PartnerUpdate(BaseModel):
    """Only the fields that are sent are changed."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    is_customer: bool | None = None
    is_supplier: bool | None = None
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = None
    country: str | None = Field(default=None, min_length=2, max_length=2)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    tax_id: str | None = Field(default=None, max_length=50)
    payment_terms_days: int | None = Field(default=None, ge=0, le=365)
    credit_limit: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    is_active: bool | None = None

    _norm = field_validator("country", "currency")(_upper)


class PartnerRead(PartnerBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
