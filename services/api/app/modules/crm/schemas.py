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
    Positive,
)
from app.core.parties import (
    Contact,
    Contacts,
    Country,
    OptionalEmail,
    PartyName,
    PaymentDays,
    PaymentFrom,
    RequiredLine,
)

Status = Literal["no_contact", "no_interest", "interested", "regular"]
DocumentLanguage = Literal["th", "en"]
Percent = Annotated[Decimal, Field(ge=0, le=100, decimal_places=2), *DECIMAL_TEXT]
AddressKind = Literal["billing", "shipping", "other"]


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
    active: bool = Field(description="Only these can get more customers")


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
        default=None,
        description="Of the customer. Left out, a day to come stays; one that has come is over",
    )
    status: Status = Field(default=LEFT_OUT, description="Of the customer")


class InteractionChange(BaseModel):
    """Only the fields that change."""

    kind: InteractionKind = LEFT_OUT
    text: Said = LEFT_OUT
    happened_at: AwareDatetime = LEFT_OUT
    contact_name: Line100 | None = None


# ---- inquiries

InquiryStatus = Literal["new", "evaluating", "quoted", "won", "lost"]
Requirement = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=2000, pattern=r"^[^\x00]*$"),
]


class InquiryLineIn(BaseModel):
    id: uuid.UUID | None = Field(default=None, description="Of a line that is there already")
    requirement: Requirement
    item_id: uuid.UUID | None = None
    unit_id: uuid.UUID | None = Field(
        default=None, description="Needed without an item, which has its own"
    )
    quantities: Annotated[list[Positive], Field(min_length=1, max_length=5)]


class InquiryLine(BaseModel):
    id: uuid.UUID
    requirement: str
    item_id: uuid.UUID | None
    item_code: str | None
    item_name: str | None
    item_state: Literal["draft", "active"] | None
    item_source: Literal["made", "purchased"] | None
    unit_id: uuid.UUID
    unit_name: str
    quantities: list[Positive] = Field(description="From the smallest to the largest")


class InquirySummary(BaseModel):
    id: uuid.UUID
    code: str
    title: str
    customer_id: uuid.UUID
    customer_code: str
    customer_name: str
    status: InquiryStatus
    received_on: date
    wanted_on: date | None
    manager_id: uuid.UUID | None
    manager_name: str | None
    deleted: bool


class InquiryDetails(InquirySummary):
    lost_reason: str | None
    contact_name: str | None
    customer_reference: str | None
    notes: str | None
    lines: list[InquiryLine]
    version: int = Field(description="Send it back as If-Match with a change")


InquiryLines = Annotated[list[InquiryLineIn], Field(min_length=1, max_length=100)]


class _InquiryMayBeEmpty(BaseModel):
    lost_reason: Line200 | None = Field(default=None, description="Needed when it is lost")
    contact_name: Line100 | None = None
    customer_reference: Line100 | None = None
    wanted_on: date | None = None
    notes: Notes | None = None


class NewInquiry(_InquiryMayBeEmpty):
    code: Code | None = Field(default=None, description="Empty: the next number")
    customer_id: uuid.UUID
    title: RequiredLine
    status: InquiryStatus = "new"
    received_on: date | None = Field(default=None, description="Empty: today")
    manager_id: uuid.UUID | None = Field(
        default=None, description="Left out: the one who creates it"
    )
    lines: InquiryLines


class InquiryChange(_InquiryMayBeEmpty):
    """Only the fields that change; `lines` are all of them."""

    code: Code = LEFT_OUT
    title: RequiredLine = LEFT_OUT
    status: InquiryStatus = LEFT_OUT
    received_on: date = LEFT_OUT
    manager_id: uuid.UUID | None = None
    lines: InquiryLines = LEFT_OUT
