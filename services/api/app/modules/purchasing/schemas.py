"""Requests and responses of the purchasing module."""

import uuid
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
)

from app.core.fields import (
    DECIMAL_TEXT,
    LEFT_OUT,
    PRINTABLE,
    Code,
    Currency,
    Email,
    Factor,
    Line20,
    Line50,
    Line100,
    Line200,
    Line300,
    Name,
    Notes,
    Quantity,
)


def _blank_is_nothing(value: Any) -> Any:
    return None if isinstance(value, str) and not value.strip() else value


VendorName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=PRINTABLE)
]
OptionalEmail = Annotated[Email | None, BeforeValidator(_blank_is_nothing)]
Country = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]  # ISO 3166
Days = Annotated[int, Field(ge=0, le=999)]
PaymentDays = Annotated[int, Field(ge=0, le=365)]
PaymentFrom = Literal["invoice_date", "end_of_month"]
Priority = Annotated[int, Field(ge=0, le=999)]


# ---- vendors


class Contact(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: Name
    job_title: Line100 | None = None
    phone: Line50 | None = None
    email: OptionalEmail = None


Contacts = Annotated[list[Contact], Field(max_length=50)]


class VendorSummary(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    other_name: str | None
    phone: str | None
    email: str | None
    currency: Currency
    deleted: bool


class VendorDetails(VendorSummary):
    tax_id: str | None
    branch_code: str | None = Field(description="Thailand only; 00000 is the head office")
    website: str | None
    address_line1: str | None
    address_line2: str | None
    district: str | None
    province: str | None
    postcode: str | None
    country: str
    lead_time_days: int | None
    payment_days: int | None
    payment_from: PaymentFrom
    notes: str | None
    contacts: list[Contact]
    version: int = Field(description="Send it back as If-Match with a change")


class _MayBeEmpty(BaseModel):
    """For a new vendor and for a change alike."""

    other_name: Line200 | None = None
    tax_id: Line50 | None = None
    branch_code: Line20 | None = None
    phone: Line50 | None = None
    email: OptionalEmail = None
    website: Line300 | None = None
    address_line1: Line200 | None = None
    address_line2: Line200 | None = None
    district: Line100 | None = None
    province: Line100 | None = None
    postcode: Line20 | None = None
    lead_time_days: Days | None = None
    payment_days: PaymentDays | None = None
    notes: Notes | None = None


class NewVendor(_MayBeEmpty):
    code: Code | None = Field(default=None, description="Empty: the next number")
    name: VendorName
    country: Country = "TH"
    currency: Currency = "THB"
    payment_from: PaymentFrom = "invoice_date"
    contacts: Contacts = []


class VendorChange(_MayBeEmpty):
    """Only the fields that change; `contacts` are all of them."""

    code: Code = LEFT_OUT
    name: VendorName = LEFT_OUT
    country: Country = LEFT_OUT
    currency: Currency = LEFT_OUT
    payment_from: PaymentFrom = LEFT_OUT
    contacts: Contacts = LEFT_OUT


# ---- purchase terms


class Term(BaseModel):
    id: uuid.UUID
    item_id: uuid.UUID
    item_code: str
    item_name: str
    unit_name: str
    vendor_id: uuid.UUID
    vendor_code: str
    vendor_name: str
    currency: Currency
    priority: int = Field(description="The highest one is preferred")
    vendor_part_no: str | None
    lead_time_days: int | None = Field(description="Empty: that of the vendor counts")
    vendor_lead_time_days: int | None
    min_quantity: Quantity
    vendor_unit: str | None = Field(description="Price and minimum are for this unit")
    conversion: Factor = Field(description="So many stock units are one unit of the vendor")
    whole_units_only: bool
    is_best: bool
    version: int
    price: Quantity | None = Field(
        default=None, description="Left out for people who may not see costs"
    )
    price_per_unit: Annotated[Decimal, *DECIMAL_TEXT] | None = Field(
        default=None, description="Of one stock unit; left out like the price"
    )


class NewTerm(BaseModel):
    item_id: uuid.UUID
    vendor_id: uuid.UUID
    price: Quantity
    priority: Priority = 10
    vendor_part_no: Line100 | None = None
    lead_time_days: Days | None = None
    min_quantity: Quantity | None = Field(default=None, description="Empty: 0")
    vendor_unit: Line20 | None = None
    conversion: Factor | None = Field(default=None, description="Needed with a unit of the vendor")
    whole_units_only: bool = False


class TermChange(BaseModel):
    """Only the fields that change. For another item or vendor: a new term."""

    price: Quantity = LEFT_OUT
    priority: Priority = LEFT_OUT
    vendor_part_no: Line100 | None = None
    lead_time_days: Days | None = None
    min_quantity: Quantity | None = Field(default=None, description="Empty: 0")
    vendor_unit: Line20 | None = None
    conversion: Factor | None = None
    whole_units_only: bool = LEFT_OUT
