"""Requests and responses of the crm module."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from app.core.actor import ActorKind
from app.core.fields import (
    DECIMAL_TEXT,
    LEFT_OUT,
    Code,
    Currency,
    Line20,
    Line50,
    Line100,
    Line200,
    Line300,
    Notes,
)
from app.core.parties import (
    Contact,
    Contacts,
    Country,
    OptionalEmail,
    PartyName,
    PaymentDays,
    PaymentFrom,
)

Status = Literal["no_contact", "no_interest", "interested", "regular"]
DocumentLanguage = Literal["th", "en"]
Percent = Annotated[Decimal, Field(ge=0, le=100, decimal_places=2), *DECIMAL_TEXT]
AddressKind = Literal["billing", "shipping", "other"]
RequiredLine = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]


class Address(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    kind: AddressKind
    is_default: bool = Field(default=False, description="Of its kind; the only one always is")
    recipient: Line200 | None = None
    line1: RequiredLine
    line2: Line200 | None = None
    district: Line100 | None = None
    province: Line100 | None = None
    postcode: Line20 | None = None
    country: Country = "TH"
    phone: Line50 | None = None


Addresses = Annotated[list[Address], Field(max_length=50)]


class CustomerSummary(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    other_name: str | None
    status: Status
    manager_id: uuid.UUID | None
    manager_name: str | None
    phone: str | None
    email: str | None
    next_contact_on: date | None
    is_due: bool = Field(description="The next contact is today or was before")
    last_contact_at: AwareDatetime | None
    deleted: bool


class CustomerInList(CustomerSummary):
    last_note: str | None = Field(description="How the last interaction begins")


class CustomerDetails(CustomerSummary):
    country: str
    tax_id: str | None
    branch_code: str | None
    website: str | None
    currency: Currency
    language: DocumentLanguage = Field(description="Of the documents")
    discount: Percent | None
    payment_days: int | None
    payment_from: PaymentFrom
    notes: str | None
    addresses: list[Address]
    contacts: list[Contact]
    version: int = Field(description="Send it back as If-Match with a change")


class _MayBeEmpty(BaseModel):
    """For a new customer and for a change alike."""

    other_name: Line200 | None = None
    tax_id: Line50 | None = None
    branch_code: Line20 | None = None
    phone: Line50 | None = None
    email: OptionalEmail = None
    website: Line300 | None = None
    discount: Percent | None = None
    payment_days: PaymentDays | None = None
    next_contact_on: date | None = None
    notes: Notes | None = None


class NewCustomer(_MayBeEmpty):
    code: Code | None = Field(default=None, description="Empty: the next number")
    name: PartyName
    status: Status = "no_contact"
    manager_id: uuid.UUID | None = Field(
        default=None, description="Left out: the one who creates it"
    )
    country: Country = "TH"
    currency: Currency = "THB"
    language: DocumentLanguage = "th"
    payment_from: PaymentFrom = "invoice_date"
    addresses: Addresses = []
    contacts: Contacts = []


class CustomerChange(_MayBeEmpty):
    """Only the fields that change; `addresses` and `contacts` are all of them."""

    code: Code = LEFT_OUT
    name: PartyName = LEFT_OUT
    status: Status = LEFT_OUT
    manager_id: uuid.UUID | None = None
    country: Country = LEFT_OUT
    currency: Currency = LEFT_OUT
    language: DocumentLanguage = LEFT_OUT
    payment_from: PaymentFrom = LEFT_OUT
    addresses: Addresses = LEFT_OUT
    contacts: Contacts = LEFT_OUT


class Manager(BaseModel):
    id: uuid.UUID
    name: str


class ContactInList(Contact):
    id: uuid.UUID
    customer_id: uuid.UUID
    customer_code: str
    customer_name: str


# ---- interactions

InteractionKind = Literal["call", "visit", "email", "message", "other"]
Said = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=5000, pattern=r"^[^\x00]*$"),
]


class Interaction(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: InteractionKind
    happened_at: AwareDatetime
    contact_name: str | None
    author_kind: ActorKind
    author_name: str | None
    text: str
    version: int


class NewInteraction(BaseModel):
    kind: InteractionKind
    text: Said
    happened_at: AwareDatetime | None = Field(default=None, description="Empty: now")
    contact_name: Line100 | None = None
    next_contact_on: date | None = Field(
        default=None, description="Of the customer; left out it stays as it is"
    )
    status: Status = Field(default=LEFT_OUT, description="Of the customer")


class InteractionChange(BaseModel):
    """Only the fields that change."""

    kind: InteractionKind = LEFT_OUT
    text: Said = LEFT_OUT
    happened_at: AwareDatetime = LEFT_OUT
    contact_name: Line100 | None = None
